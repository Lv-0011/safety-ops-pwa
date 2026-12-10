from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import current_user, require_manager
from ..database import get_db
from ..models import Sop, SopVersion
from ..schemas import ImageIn, SopIn, SopUpdateIn
from ..services.codes import audit
from ..services.coerce import to_date
from ..services.photos import save_photo
from ..services.serialize import row_to_dict, rows_to_list

router = APIRouter(prefix="/api/sops", tags=["sop"])


@router.get("")
def list_sops(
    q: Optional[str] = None,
    category: Optional[str] = None,
    limit: int = Query(default=200, le=500),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    stmt = select(Sop)
    if category:
        stmt = stmt.where(Sop.category == category)
    if q:
        kw = f"%{q}%"
        stmt = stmt.where(or_(Sop.title.like(kw), Sop.content.like(kw), Sop.code.like(kw)))
    rows = db.scalars(stmt.order_by(Sop.code).limit(limit)).all()
    return {"items": rows_to_list(rows), "total": len(rows)}


@router.get("/{sop_id}")
def get_sop(sop_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    sop = db.get(Sop, sop_id)
    if not sop:
        raise HTTPException(404, "SOP 不存在")
    return row_to_dict(sop)

@router.post("")
def create_sop(body: SopIn, db: Session = Depends(get_db), user=Depends(require_manager)):
    """新建规程。编号唯一，重复直接拒绝。"""
    if not body.title.strip() or not body.code.strip():
        raise HTTPException(400, "编号和名称不能为空")
    if db.scalar(select(Sop).where(Sop.code == body.code.strip())):
        raise HTTPException(400, "该编号已存在，换一个编号")
    sop = Sop(
        code=body.code.strip(),
        title=body.title.strip(),
        category=body.category.strip() or "通用",
        version=body.version or "v1.0",
        scope=body.scope,
        content=body.content or "",
        key_points=body.key_points or [],
        ppe=body.ppe or [],
        legal_basis=body.legal_basis,
        review_due=to_date(body.review_due),
        owner=body.owner,
    )
    db.add(sop)
    db.flush()
    audit(db, "sop", sop.id, "create", user.name, {"code": sop.code, "title": sop.title})
    db.commit()
    return row_to_dict(sop)


@router.patch("/{sop_id}")
def update_sop(sop_id: int, body: SopUpdateIn, db: Session = Depends(get_db),
               user=Depends(require_manager)):
    sop = db.get(Sop, sop_id)
    if not sop:
        raise HTTPException(404, "SOP 不存在")
    if body.code and body.code.strip() != sop.code:
        if db.scalar(select(Sop).where(Sop.code == body.code.strip())):
            raise HTTPException(400, "该编号已被占用")
        sop.code = body.code.strip()
    changed, pending = [], {}
    for field in ("title", "category", "version", "scope", "content",
                  "key_points", "ppe", "legal_basis", "owner"):
        value = getattr(body, field)
        if value is not None and value != getattr(sop, field):
            changed.append(field)
            pending[field] = value
    # 正文/标题要改：先按“改之前”的内容留个快照，再覆盖
    if {"title", "content"} & set(changed):
        last = db.scalar(select(func.max(SopVersion.revision)).where(SopVersion.sop_id == sop.id)) or 0
        db.add(SopVersion(sop_id=sop.id, revision=last + 1, title=sop.title,
                          version=sop.version, content=sop.content, editor=user.name))
    for field, value in pending.items():
        setattr(sop, field, value)
    if body.review_due is not None:
        sop.review_due = to_date(body.review_due) if body.review_due else None
    audit(db, "sop", sop.id, "update", user.name, {"code": sop.code, "fields": changed})
    db.commit()
    return row_to_dict(sop)


@router.get("/{sop_id}/versions")
def list_versions(sop_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    """历史版本，越新越靠前。只保留标题/正文快照，够追溯用。"""
    rows = db.scalars(
        select(SopVersion).where(SopVersion.sop_id == sop_id)
        .order_by(SopVersion.revision.desc()).limit(50)
    ).all()
    return rows_to_list(rows)


@router.post("/upload-image")
def upload_image(body: ImageIn, user=Depends(require_manager)):
    """正文配图，返回相对路径，前端存成 ![](/uploads/sops/xxx.jpg)。"""
    path = save_photo(body.image_base64)
    return {"path": path, "url": f"/uploads/{path}"}
