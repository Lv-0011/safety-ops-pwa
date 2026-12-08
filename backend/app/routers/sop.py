from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import current_user, require_manager
from ..database import get_db
from ..models import Sop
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
    for field in ("title", "category", "version", "scope", "content",
                  "key_points", "ppe", "legal_basis", "owner"):
        value = getattr(body, field)
        if value is not None:
            setattr(sop, field, value)
    if body.review_due is not None:
        sop.review_due = to_date(body.review_due) if body.review_due else None
    audit(db, "sop", sop.id, "update", user.name, {"code": sop.code})
    db.commit()
    return row_to_dict(sop)


@router.post("/upload-image")
def upload_image(body: ImageIn, user=Depends(require_manager)):
    """正文配图，返回相对路径，前端存成 ![](/uploads/sops/xxx.jpg)。"""
    path = save_photo(body.image_base64)
    return {"path": path, "url": f"/uploads/{path}"}
