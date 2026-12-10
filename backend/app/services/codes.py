from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AuditLog


def _max_serial(db: Session, column, prefix: str, day: str) -> int:
    """取当天已有编号的最大序号。用 max 而不是 count，删过记录也不会撞号。"""
    like = f"{prefix}-{day}-%"
    top = 0
    for value in db.scalars(select(column).where(column.like(like))).all():
        if not value:
            continue
        tail = str(value).rsplit("-", 1)[-1]
        if tail.isdigit():
            top = max(top, int(tail))
    return top


def next_code(db: Session, model, prefix: str) -> str:
    """生成 JSA-20261208-001 这类人可读编号；并发撞号由调用方的重试和唯一约束兜底。"""
    day = datetime.now().strftime("%Y%m%d")
    return f"{prefix}-{day}-{_max_serial(db, model.code, prefix, day) + 1:03d}"


def next_ptw_no(db: Session, prefix: str) -> str:
    from ..models import Permit

    day = datetime.now().strftime("%Y%m%d")
    return f"{prefix}-{day}-{_max_serial(db, Permit.ptw_no, prefix, day) + 1:03d}"


def audit(db: Session, entity: str, entity_id: int | None, action: str, actor: str | None, payload: dict | None = None):
    db.add(AuditLog(entity=entity, entity_id=entity_id, action=action, actor=actor, payload=payload or {}))