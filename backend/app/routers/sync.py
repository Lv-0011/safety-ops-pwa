"""离线同步入口。

pull: 客户端首次全量拉取（since 为空），之后按 updated_at 增量；单页有上限，
      返回 truncated=true 时客户端带 next_since 继续拉，避免超过 2000 条被静默截断。
push: 客户端把 IndexedDB 队列里的操作按序提交，服务端按 client_uuid 幂等，
      并且和普通接口一样先过一遍 schema 校验——离线不等于免检。
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import MANAGER_ROLES, current_user
from ..config import SYNC_PAGE_SIZE
from ..database import get_db
from ..models import (AppMeta, Certificate, DeletedRecord, Hazard, Jsa, Permit, Sop, SyncOpLog,
                      TrainingRecord, User)
from ..schemas import HazardIn, JsaIn, PermitIn, SyncPushIn
from ..services.serialize import row_to_dict, rows_to_list
from .hazard import upsert_hazard
from .jsa import upsert_jsa
from .permit import upsert_permit

router = APIRouter(prefix="/api/sync", tags=["sync"])

PLAYLOAD_MODELS = {"jsa": JsaIn, "permit": PermitIn, "hazard": HazardIn}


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
    page = max(1, SYNC_PAGE_SIZE)

    truncated = False
    marks: list[datetime] = []

    def fetch(model):
        nonlocal truncated
        rows = db.scalars(
            select(model).where(model.updated_at >= after).order_by(model.updated_at).limit(page)
        ).all()
        if len(rows) >= page:
            truncated = True
        if rows:
            marks.append(max(r.updated_at for r in rows))
        return rows_to_list(rows)

    data = {
        "jsas": fetch(Jsa),
        "permits": fetch(Permit),
        "hazards": fetch(Hazard),
        "certificates": fetch(Certificate),
        "training": fetch(TrainingRecord),
    }
    # SOP 库体量小且要保证离线可查，始终全量
    data["sops"] = rows_to_list(db.scalars(select(Sop)).all())

    # 人员：全员可见姓名角色，手机号只给本人和主管及以上
    is_manager = user.role in MANAGER_ROLES
    people = []
    for u in db.scalars(select(User).where(User.active.is_(True))).all():
        item = {k: v for k, v in row_to_dict(u).items() if k != "password_hash"}
        if not (is_manager or u.id == user.id):
            item["phone"] = None
        people.append(item)
    data["people"] = people

    deleted = db.scalars(
        select(DeletedRecord).where(DeletedRecord.at >= after).order_by(DeletedRecord.at).limit(page)
    ).all()
    if len(deleted) >= page:
        truncated = True
    if deleted:
        marks.append(max(d.at for d in deleted))

    token = db.get(AppMeta, "reset_token")
    return {
        "server_time": datetime.now().isoformat(timespec="seconds"),
        "full": since is None,
        "truncated": truncated,
        "next_since": max(marks).isoformat(timespec="microseconds") if truncated and marks else None,
        "reset_token": token.value if token else "",
        "deleted": [{"entity": d.entity, "id": d.record_id} for d in deleted],
        "data": data,
    }


@router.post("/push")
def push(body: SyncPushIn, db: Session = Depends(get_db), user=Depends(current_user)):
    results = []
    for op in body.ops:
        raw = dict(op.payload)
        raw["client_uuid"] = op.client_uuid
        try:
            model = PLAYLOAD_MODELS.get(op.entity)
            if not model:
                raise HTTPException(400, "不支持的数据类型")
            try:
                # 和在线接口同一套校验：必填项、长度、枚举都在这里挡住
                validated = model(**raw).model_dump(exclude_none=True)
            except ValidationError as exc:
                first = exc.errors()[0] if exc.errors() else {}
                field = ".".join(str(p) for p in first.get("loc", [])) or "内容"
                raise HTTPException(400, f"{field} 不合法：{first.get('msg', '格式错误')}")

            if op.entity == "jsa":
                row = upsert_jsa(db, validated, user)
                code = row.code
            elif op.entity == "permit":
                row = upsert_permit(db, validated, user)
                code = row.ptw_no
            else:
                row = upsert_hazard(db, validated, user)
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
        except HTTPException as exc:
            db.rollback()
            results.append({"client_uuid": op.client_uuid, "entity": op.entity,
                            "result": "error", "status": exc.status_code,
                            "message": str(exc.detail)[:200]})
        except Exception as exc:  # 单条失败不影响整批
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