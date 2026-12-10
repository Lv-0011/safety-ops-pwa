from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import current_user, require_manager, sign_role
from ..database import get_db
from ..models import Permit
from ..schemas import PermitActionIn, PermitIn, SignIn
from ..services.codes import audit, next_ptw_no
from ..services.coerce import to_datetime
from ..services.pdf import permit_pdf as build_permit_pdf
from ..services.signature import absolute, save_signature, signature_entry
from ..services.serialize import row_to_dict, rows_to_list

router = APIRouter(prefix="/api/permits", tags=["permit"])

PTW_PREFIX = {
    "hot_work": "HWP", "confined_space": "CSP", "work_at_height": "WWP",
    "temporary_power": "EWP", "lifting": "LWP", "excavation": "EXP",
    "road_closure": "RWP", "blind": "BLP",
}

# 作业票生命周期：草稿 -> 待审 -> 已批准 -> 作业中 -> 关闭
ALLOWED = {
    "approve": ("pending", "approved"),
    "reject": ("pending", "rejected"),
    "activate": ("approved", "active"),
    "close": ("active", "closed"),
}


# 审批之后票面就锁死：改内容只能走"拒绝后重提"，不能偷偷覆盖已批准的记录
LOCKED_STATUSES = {"approved", "active", "closed", "rejected"}


def upsert_permit(db: Session, payload: dict, user) -> Permit:
    """创建或更新作业票。已进入审批的票一律拒绝修改，避免批准后被悄悄改内容。"""
    cuuid = payload.get("client_uuid")
    existing = db.scalar(select(Permit).where(Permit.client_uuid == cuuid)) if cuuid else None

    if existing:
        if existing.status in LOCKED_STATUSES:
            raise HTTPException(409, f"作业票已{existing.status}，不能修改；需变更请重新开票")
        if existing.applicant and user.name and existing.applicant != user.name and user.role == "worker":
            raise HTTPException(403, "只能修改自己申请的作业票")

        changed = []
        payload["valid_from"] = to_datetime(payload.get("valid_from"))
        payload["valid_to"] = to_datetime(payload.get("valid_to"))
        for field in ("title", "area", "checklist", "gas_test", "guardian", "valid_from", "valid_to"):
            if field in payload and getattr(existing, field) != payload[field]:
                setattr(existing, field, payload[field])
                changed.append(field)
        if changed:
            audit(db, "permit", existing.id, "update", user.name, {"fields": changed})
        db.commit()
        return existing

    permit = None
    for _ in range(5):
        permit = Permit(
            client_uuid=cuuid,
            ptw_no=next_ptw_no(db, PTW_PREFIX.get(payload.get("ptype"), "PTW")),
            ptype=payload["ptype"],
            title=payload["title"],
            area=payload.get("area"),
            jsa_id=payload.get("jsa_id"),
            valid_from=to_datetime(payload.get("valid_from")),
            valid_to=to_datetime(payload.get("valid_to")),
            checklist=payload.get("checklist") or [],
            gas_test=payload.get("gas_test") or {},
            approvals=[],
            status="pending",
            applicant=user.name,
            guardian=payload.get("guardian"),
        )
        db.add(permit)
        try:
            db.flush()
            break
        except IntegrityError:      # 并发开票撞号，换下一个序号重来
            db.rollback()
            permit = None
    if permit is None:
        raise HTTPException(503, "票号生成冲突，请重试")

    audit(db, "permit", permit.id, "create", user.name, {"ptype": permit.ptype})
    db.commit()
    return permit


@router.get("")
def list_permits(status: Optional[str] = None, ptype: Optional[str] = None,
                 db: Session = Depends(get_db), user=Depends(current_user)):
    stmt = select(Permit).order_by(Permit.created_at.desc()).limit(200)
    if status:
        stmt = stmt.where(Permit.status == status)
    if ptype:
        stmt = stmt.where(Permit.ptype == ptype)
    items = rows_to_list(db.scalars(stmt).all())
    # 到期未关闭的票，前端要红字提示
    return {"items": items}


@router.get("/{permit_id}")
def get_permit(permit_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    permit = db.get(Permit, permit_id)
    if not permit:
        raise HTTPException(404, "作业票不存在")
    return row_to_dict(permit)


@router.post("")
def create_permit(body: PermitIn, db: Session = Depends(get_db), user=Depends(current_user)):
    payload = body.model_dump(exclude_none=True)  # datetime 原样交给 SQLAlchemy
    return row_to_dict(upsert_permit(db, payload, user))


@router.post("/{permit_id}/action")
def permit_action(permit_id: int, body: PermitActionIn, db: Session = Depends(get_db),
                  user=Depends(require_manager)):
    permit = db.get(Permit, permit_id)
    if not permit:
        raise HTTPException(404, "作业票不存在")
    need, target = ALLOWED[body.action]
    if permit.status != need:
        raise HTTPException(400, f"当前状态 {permit.status} 不能执行 {body.action}")
    # 四眼原则：谁申请的谁不能批，班组长也一样
    if body.action in {"approve", "reject"} and permit.applicant and permit.applicant == user.name:
        raise HTTPException(403, "不能审批自己申请的作业票，请找其他主管")

    approvals = list(permit.approvals or [])
    approvals.append({
        "role": "安全审批" if user.role in {"manager", "admin"} else "主管确认",
        "name": user.name,
        "result": body.action,
        "at": datetime.now().isoformat(timespec="seconds"),
        "comment": body.comment or "",
    })
    permit.approvals = approvals
    permit.status = target
    if body.signature_base64:
        sig_path = save_signature(body.signature_base64)
        sigs = list(permit.signatures or [])
        sigs.append(signature_entry("审批人", user.name, sig_path))
        permit.signatures = sigs
    if body.action == "close":
        permit.valid_to = permit.valid_to or datetime.now()
    audit(db, "permit", permit.id, body.action, user.name, {"comment": body.comment})
    db.commit()
    return row_to_dict(permit)

@router.post("/{permit_id}/sign")
def sign_permit(permit_id: int, body: SignIn, db: Session = Depends(get_db), user=Depends(current_user)):
    """现场签字（不改变票面状态）。

    仅限：申请人（作业负责人）、票面监护人、班组长及以上。身份由后端判定。
    """
    permit = db.get(Permit, permit_id)
    if not permit:
        raise HTTPException(404, "作业票不存在")

    if user.role == "worker":
        raise HTTPException(403, "作业人员账号不具备现场签字权限")

    role = sign_role(permit.applicant, permit.guardian, user)
    if not role:
        raise HTTPException(403, "现场签字仅限作业负责人、监护人或班组长及以上")

    sigs = list(permit.signatures or [])
    if any(s.get("role") == role and s.get("name") == user.name for s in sigs):
        raise HTTPException(400, f"{role}已签字，无需重复签")

    path = save_signature(body.image_base64)
    sigs.append(signature_entry(role, user.name, path))
    permit.signatures = sigs
    audit(db, "permit", permit.id, "sign", user.name, {"role": role})
    db.commit()
    return row_to_dict(permit)


@router.get("/{permit_id}/pdf")
def permit_document(permit_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    permit = db.get(Permit, permit_id)
    if not permit:
        raise HTTPException(404, "作业票不存在")
    sigs = [{**s, "path": absolute(s.get("path"))} for s in (permit.signatures or [])]
    content = build_permit_pdf(permit, sigs)
    filename = f"{permit.ptw_no or 'PTW'}-{permit.id}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename}"},
    )
