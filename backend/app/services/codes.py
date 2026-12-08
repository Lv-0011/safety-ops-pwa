from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AuditLog


def next_code(db: Session, model, prefix: str) -> str:
    """生成 JSA-20261208-001 这类人可读编号，并发下靠唯一约束兜底。"""
    today = datetime.now().strftime("%Y%m%d")
    like = f"{prefix}-{today}-%"
    count = db.scalar(select(func.count()).select_from(model).where(model.code.like(like))) or 0
    return f"{prefix}-{today}-{count + 1:03d}"


def next_ptw_no(db: Session, prefix: str) -> str:
    today = datetime.now().strftime("%Y%m%d")
    like = f"{prefix}-{today}-%"
    from ..models import Permit

    count = db.scalar(select(func.count()).select_from(Permit).where(Permit.ptw_no.like(like))) or 0
    return f"{prefix}-{today}-{count + 1:03d}"


def audit(db: Session, entity: str, entity_id: int | None, action: str, actor: str | None, payload: dict | None = None):
    db.add(AuditLog(entity=entity, entity_id=entity_id, action=action, actor=actor, payload=payload or {}))