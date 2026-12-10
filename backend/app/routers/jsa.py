from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, require_manager, sign_role
from ..database import get_db
from ..models import Jsa
from fastapi import Response
from ..schemas import JsaApproveIn, JsaIn, SignIn
from ..services.codes import audit, next_code
from ..services.pdf import jsa_pdf as build_jsa_pdf
from ..services.signature import absolute, save_signature, signature_entry
from ..services.coerce import to_date
from ..services.serialize import row_to_dict, rows_to_list

router = APIRouter(prefix="/api/jsa", tags=["jsa"])

LEVELS = [(15, "critical"), (9, "high"), (4, "medium"), (0, "low")]


def compute_risk(steps: list[dict]) -> str:
    """L×S 矩阵取最大值，与现场 JSA 习惯一致。"""
    top = 0
    for s in steps:
        try:
            top = max(top, int(s.get("likelihood", 1)) * int(s.get("severity", 1)))
        except (TypeError, ValueError):
            continue
    for threshold, level in LEVELS:
        if top >= threshold:
            return level
    return "low"


def upsert_jsa(db: Session, payload: dict, user) -> Jsa:
    """创建或更新 JSA。

    风险等级一律由服务端按步骤 L×S 计算，不采信前端传的值；
    状态只允许 draft / submitted，approved 只能走 /approve 接口并留下审批人。
    """
    cuuid = payload.get("client_uuid")
    existing = db.scalar(select(Jsa).where(Jsa.client_uuid == cuuid)) if cuuid else None
    steps = payload.get("steps") or []
    risk = compute_risk(steps)

    if existing:
        if existing.status == "approved":
            raise HTTPException(409, "JSA 已审批，不能再修改；需变更请重新编制")
        if existing.created_by and user.name and existing.created_by != user.name and user.role == "worker":
            raise HTTPException(403, "只能修改自己编制的 JSA")
        existing.task_name = payload.get("task_name", existing.task_name)
        existing.area = payload.get("area", existing.area)
        existing.department = payload.get("department", existing.department)
        existing.steps = steps
        existing.work_date = to_date(payload.get("work_date")) or existing.work_date
        if existing.risk_level != risk:
            audit(db, "jsa", existing.id, "risk_changed", user.name,
                  {"from": existing.risk_level, "to": risk})
        existing.risk_level = risk
        db.commit()
        return existing

    status = payload.get("status") or "submitted"
    if status not in {"draft", "submitted"}:
        status = "submitted"

    jsa = Jsa(
        client_uuid=cuuid,
        code=next_code(db, Jsa, "JSA"),
        task_name=payload["task_name"],
        area=payload.get("area"),
        department=payload.get("department"),
        work_date=to_date(payload.get("work_date")),
        steps=steps,
        risk_level=risk,
        status=status,
        created_by=user.name if hasattr(user, "name") else payload.get("created_by"),
    )
    db.add(jsa)
    db.flush()
    audit(db, "jsa", jsa.id, "create", jsa.created_by, {"risk_level": risk})
    db.commit()
    return jsa


@router.get("")
def list_jsa(status: Optional[str] = None, db: Session = Depends(get_db), user=Depends(current_user)):
    stmt = select(Jsa).order_by(Jsa.created_at.desc()).limit(200)
    if status:
        stmt = stmt.where(Jsa.status == status)
    return {"items": rows_to_list(db.scalars(stmt).all())}


@router.get("/{jsa_id}")
def get_jsa(jsa_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    jsa = db.get(Jsa, jsa_id)
    if not jsa:
        raise HTTPException(404, "JSA 不存在")
    return row_to_dict(jsa)


@router.post("")
def create_jsa(body: JsaIn, db: Session = Depends(get_db), user=Depends(current_user)):
    payload = body.model_dump(exclude_none=True)
    payload["work_date"] = body.work_date.isoformat() if body.work_date else None
    jsa = upsert_jsa(db, payload, user)
    return row_to_dict(jsa)


@router.post("/{jsa_id}/approve")
def approve_jsa(jsa_id: int, body: JsaApproveIn, db: Session = Depends(get_db), user=Depends(require_manager)):
    jsa = db.get(Jsa, jsa_id)
    if not jsa:
        raise HTTPException(404, "JSA 不存在")
    jsa.status = "approved" if body.approved else "draft"
    if body.approved:
        jsa.approved_by = user.name
        jsa.approved_at = datetime.now()
    audit(db, "jsa", jsa.id, "approve" if body.approved else "reject", user.name, {"comment": body.comment})
    db.commit()
    return row_to_dict(jsa)

@router.post("/{jsa_id}/sign")
def sign_jsa(jsa_id: int, body: SignIn, db: Session = Depends(get_db), user=Depends(current_user)):
    """现场签字：JSA 编制人（作业负责人）或班组长及以上。身份由后端判定。"""
    jsa = db.get(Jsa, jsa_id)
    if not jsa:
        raise HTTPException(404, "JSA 不存在")

    if user.role == "worker":
        raise HTTPException(403, "作业人员账号不具备现场签字权限")

    role = sign_role(jsa.created_by, None, user)
    if not role:
        raise HTTPException(403, "JSA 现场签字仅限编制人或班组长及以上")

    entries = list(jsa.signatures or [])
    if any(s.get("role") == role and s.get("name") == user.name for s in entries):
        raise HTTPException(400, f"{role}已签字，无需重复签")

    path = save_signature(body.image_base64)
    entries.append(signature_entry(role, user.name, path))
    jsa.signatures = entries
    audit(db, "jsa", jsa.id, "sign", user.name, {"role": role})
    db.commit()
    return row_to_dict(jsa)


@router.get("/{jsa_id}/pdf")
def jsa_report(jsa_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    jsa = db.get(Jsa, jsa_id)
    if not jsa:
        raise HTTPException(404, "JSA 不存在")
    sigs = [{**s, "path": absolute(s.get("path"))} for s in (jsa.signatures or [])]
    content = build_jsa_pdf(jsa, sigs)
    filename = f"JSA-{jsa.code or jsa.id}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename}"},
    )
