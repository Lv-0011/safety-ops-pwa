from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..database import get_db
from ..models import Certificate, Hazard, Jsa, Permit, Sop
from ..services.serialize import row_to_dict

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(db: Session = Depends(get_db), user=Depends(current_user)):
    open_hazards = db.scalars(select(Hazard).where(Hazard.status != "closed")).all()
    pending_permits = db.scalars(select(Permit).where(Permit.status.in_(["pending", "approved", "active"]))).all()
    expiring = db.scalars(
        select(Certificate).where(Certificate.expires_on <= date.today() + timedelta(days=60))
    ).all()
    return {
        "my_jsa_today": db.scalar(
            select(func.count()).select_from(Jsa).where(Jsa.work_date == date.today())
        ) or 0,
        "open_hazards": len(open_hazards),
        "major_hazards": len([h for h in open_hazards if h.severity in ("major", "critical")]),
        "pending_permits": len(pending_permits),
        "expiring_certificates": len(expiring),
        "permits": [
            {k: row_to_dict(p)[k] for k in ("id", "ptw_no", "ptype", "title", "status", "valid_to", "area")}
            for p in pending_permits[:5]
        ],
        "certificates": [
            {"id": c.id, "name": c.name, "expires_on": c.expires_on.isoformat(),
             "days_left": (c.expires_on - date.today()).days}
            for c in sorted(expiring, key=lambda c: c.expires_on)[:5]
        ],
        "sop_total": db.scalar(select(func.count()).select_from(Sop)) or 0,
    }