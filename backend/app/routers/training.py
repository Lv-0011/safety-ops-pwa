from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..database import get_db
from ..models import Certificate, TrainingRecord, User
from ..services.serialize import row_to_dict, rows_to_list

router = APIRouter(prefix="/api/training", tags=["training"])


@router.get("/people")
def people(db: Session = Depends(get_db), user=Depends(current_user)):
    rows = db.scalars(select(User).where(User.active.is_(True)).order_by(User.id)).all()
    return {"items": [{k: v for k, v in row_to_dict(u).items() if k != "password_hash"} for u in rows]}


@router.get("/certificates")
def certificates(expiring: Optional[int] = Query(default=None, description="只看 N 天内到期的"),
                 db: Session = Depends(get_db), user=Depends(current_user)):
    stmt = select(Certificate).order_by(Certificate.expires_on)
    if expiring:
        stmt = stmt.where(Certificate.expires_on <= date.today() + timedelta(days=expiring))
    rows = db.scalars(stmt).all()
    people_map = {u.id: u.name for u in db.scalars(select(User)).all()}
    items = []
    for c in rows:
        item = row_to_dict(c)
        item["holder"] = people_map.get(c.user_id)
        item["days_left"] = (c.expires_on - date.today()).days
        items.append(item)
    return {"items": items}


@router.get("/records")
def records(db: Session = Depends(get_db), user=Depends(current_user)):
    rows = db.scalars(select(TrainingRecord).order_by(TrainingRecord.trained_on.desc())).all()
    return {"items": rows_to_list(rows)}