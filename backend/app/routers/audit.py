"""操作记录：把审计留痕开放给所有登录用户查看（只读）。

用于现场复盘「这张票谁批的、谁签的字、证书谁改的」。
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..database import get_db
from ..models import AuditLog
from ..services.serialize import row_to_dict

router = APIRouter(prefix="/api/audit", tags=["audit"])

ENTITY_CN = {"permit": "作业票", "jsa": "JSA", "hazard": "隐患", "sop": "SOP",
             "user": "人员", "certificate": "证书", "training": "培训"}


@router.get("")
def list_audit(entity: Optional[str] = Query(default=None, description="按对象过滤，如 permit"),
               keyword: Optional[str] = Query(default=None, description="按人或动作搜索"),
               limit: int = Query(default=100, ge=1, le=500),
               db: Session = Depends(get_db), user=Depends(current_user)):
    stmt = select(AuditLog).order_by(AuditLog.at.desc(), AuditLog.id.desc())
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where((AuditLog.actor.like(like)) | (AuditLog.action.like(like)))
    rows = db.scalars(stmt.limit(limit)).all()
    items = []
    for r in rows:
        item = row_to_dict(r)
        item["entity_cn"] = ENTITY_CN.get(r.entity, r.entity)
        items.append(item)
    return {"items": items, "total": len(items), "server_time": datetime.now().isoformat(timespec="seconds")}
