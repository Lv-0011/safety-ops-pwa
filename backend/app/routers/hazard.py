import base64
import binascii
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, require_manager
from ..config import UPLOAD_DIR
from ..database import get_db
from ..models import Hazard
from ..schemas import HazardCloseIn, HazardIn
from ..services.codes import audit, next_code
from ..services.coerce import to_date
from ..services.serialize import row_to_dict, rows_to_list

router = APIRouter(prefix="/api/hazards", tags=["hazard"])


def save_photo(data: str) -> str:
    """接受 dataURL 或裸 base64，落盘后返回可访问路径。"""
    if "," in data[:64]:
        data = data.split(",", 1)[1]
    try:
        raw = base64.b64decode(data, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "图片数据无法解析") from exc
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(400, "图片超过 8MB，请压缩后再传")
    name = f"{uuid.uuid4().hex}.jpg"
    (UPLOAD_DIR / name).write_bytes(raw)
    return f"/uploads/{name}"


def upsert_hazard(db: Session, payload: dict, user) -> Hazard:
    cuuid = payload.get("client_uuid")
    existing = db.scalar(select(Hazard).where(Hazard.client_uuid == cuuid)) if cuuid else None
    photo_b64 = payload.pop("photo_base64", None)

    if existing:
        if photo_b64 and not existing.photo_path:
            existing.photo_path = save_photo(photo_b64)
        if payload.get("assignee"):
            existing.assignee = payload["assignee"]
            existing.status = "assigned"
        db.commit()
        return existing

    photo_path = save_photo(photo_b64) if photo_b64 else None
    hazard = Hazard(
        client_uuid=cuuid,
        code=next_code(db, Hazard, "HZ"),
        location=payload["location"],
        category=payload["category"],
        description=payload["description"],
        severity=payload.get("severity", "general"),
        photo_path=photo_path,
        status="reported",
        reporter=user.name,
        geo=payload.get("geo") or {},
        due_date=to_date(payload.get("due_date")),
    )
    db.add(hazard)
    db.flush()
    audit(db, "hazard", hazard.id, "create", user.name, {"severity": hazard.severity})
    db.commit()
    return hazard


@router.get("")
def list_hazards(status: Optional[str] = None, db: Session = Depends(get_db), user=Depends(current_user)):
    stmt = select(Hazard).order_by(Hazard.created_at.desc()).limit(200)
    if status:
        stmt = stmt.where(Hazard.status == status)
    return {"items": rows_to_list(db.scalars(stmt).all())}


@router.get("/{hazard_id}")
def get_hazard(hazard_id: int, db: Session = Depends(get_db), user=Depends(current_user)):
    hz = db.get(Hazard, hazard_id)
    if not hz:
        raise HTTPException(404, "隐患不存在")
    return row_to_dict(hz)


@router.post("")
def create_hazard(body: HazardIn, db: Session = Depends(get_db), user=Depends(current_user)):
    payload = body.model_dump(exclude_none=True)
    if body.due_date:
        payload["due_date"] = body.due_date
    return row_to_dict(upsert_hazard(db, payload, user))


@router.post("/{hazard_id}/close")
def close_hazard(hazard_id: int, body: HazardCloseIn, db: Session = Depends(get_db),
                 user=Depends(require_manager)):
    hz = db.get(Hazard, hazard_id)
    if not hz:
        raise HTTPException(404, "隐患不存在")
    hz.rectify_note = body.rectify_note
    hz.status = body.status
    if body.status == "closed":
        hz.closed_at = datetime.now()
    audit(db, "hazard", hz.id, body.status, user.name, {"note": body.rectify_note})
    db.commit()
    return row_to_dict(hz)