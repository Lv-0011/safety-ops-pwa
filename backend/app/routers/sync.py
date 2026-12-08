"""离线同步入口。

pull: 客户端首次全量拉取（since 为空），之后按 updated_at 增量。
push: 客户端把 IndexedDB 队列里的操作按序提交，服务端按 client_uuid 幂等。
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..database import get_db
from ..models import AppMeta, Certificate, Hazard, Jsa, Permit, Sop, SyncOpLog, TrainingRecord, User
from ..schemas import SyncPushIn
from ..services.serialize import row_to_dict, rows_to_list
from .hazard import upsert_hazard
from .jsa import upsert_jsa
from .permit import upsert_permit

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _since(value: Optional[str]) -> datetime:
    if not value:
        return datetime(1970, 1, 1)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return datetime(1970, 1, 1)


@router.get("/pull")
def pull(since: Optional[str] = None, db: Session = Depends(get_db), user=Depends(current_user)):
    after = _since(since)

    def changed(model, *extra):
        stmt = select(model).where(model.updated_at >= after).limit(2000)
        return rows_to_list(db.scalars(stmt).all())

    token = db.get(AppMeta, "reset_token")
    return {
        "server_time": datetime.now().isoformat(timespec="seconds"),
        "full": since is None,
        "reset_token": token.value if token else "",
        "data": {
            "sops": rows_to_list(db.scalars(select(Sop)).all()),  # SOP 库体量小，始终全量，保证离线可查
            "jsas": changed(Jsa),
            "permits": changed(Permit),
            "hazards": changed(Hazard),
            "certificates": changed(Certificate),
            "training": changed(TrainingRecord),
            "people": [{k: v for k, v in row_to_dict(u).items() if k != "password_hash"}
                       for u in db.scalars(select(User).where(User.active.is_(True))).all()],
        },
    }


@router.post("/push")
def push(body: SyncPushIn, db: Session = Depends(get_db), user=Depends(current_user)):
    results = []
    for op in body.ops:
        payload = dict(op.payload)
        payload["client_uuid"] = op.client_uuid
        try:
            if op.entity == "jsa":
                row = upsert_jsa(db, payload, user)
                code = row.code
            elif op.entity == "permit":
                row = upsert_permit(db, payload, user)
                code = row.ptw_no
            else:
                row = upsert_hazard(db, payload, user)
                code = row.code
            # 同一 client_uuid 重推（网络抖动重试）只更新日志，不重复建单
            log = db.scalar(select(SyncOpLog).where(SyncOpLog.client_uuid == op.client_uuid))
            if log:
                log.server_id, log.result, log.actor, log.at = row.id, "ok", user.name, datetime.now()
            else:
                db.add(SyncOpLog(client_uuid=op.client_uuid, entity=op.entity, server_id=row.id,
                                 result="ok", actor=user.name))
            db.commit()
            results.append({"client_uuid": op.client_uuid, "entity": op.entity,
                            "server_id": row.id, "code": code, "result": "ok"})
        except Exception as exc:  # 单条失败不影响整批，客户端会重试
            db.rollback()
            results.append({"client_uuid": op.client_uuid, "entity": op.entity,
                            "result": "error", "message": str(exc)[:200]})
    return {"results": results, "server_time": datetime.now().isoformat(timespec="seconds")}


@router.get("/status")
def status(db: Session = Depends(get_db), user=Depends(current_user)):
    return {
        "user": {"id": user.id, "name": user.name, "role": user.role},
        "counts": {
            "sop": db.query(Sop).count(),
            "jsa": db.query(Jsa).count(),
            "permit": db.query(Permit).count(),
            "hazard": db.query(Hazard).count(),
        },
    }