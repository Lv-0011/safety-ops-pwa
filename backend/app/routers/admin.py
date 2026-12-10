"""管理员维护接口：清空演示/测试数据，只保留一个管理员账号。

生产环境默认关闭（SAFETY_ALLOW_RESET_DEMO 不为 1 时直接 403），并且必须带 confirm=RESET。
"""
import os
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..database import get_db
from ..models import (AppMeta, AuditLog, Certificate, DeletedRecord, Hazard, Jsa, Permit,
                      SyncOpLog, TrainingRecord, User)
from ..schemas import ResetDemoIn
from ..services.codes import audit

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/reset-demo")
def reset_demo(body: ResetDemoIn, db: Session = Depends(get_db), user=Depends(current_user)):
    """清空作业票、JSA、隐患、证书、培训、操作记录，人员只留一个管理员（账号 admin）。

    SOP 库不动。执行后写 reset_token，客户端会清空本地缓存重新全量拉取。
    """
    if os.getenv("SAFETY_ALLOW_RESET_DEMO", "0") != "1":
        raise HTTPException(403, "清库接口已关闭；确需清空请设置环境变量 SAFETY_ALLOW_RESET_DEMO=1 并重启")
    if body.confirm != "RESET":
        raise HTTPException(400, "请在确认框输入 RESET（全大写）再执行")
    if user.role != "admin":
        raise HTTPException(403, "只有管理员可以执行数据清理")

    counts = {}
    for model, label in ((Permit, "permits"), (Jsa, "jsas"), (Hazard, "hazards"),
                         (Certificate, "certificates"), (TrainingRecord, "training"),
                         (SyncOpLog, "sync_ops"), (DeletedRecord, "deleted")):
        counts[label] = db.execute(delete(model)).rowcount or 0

    # 保留最早创建的管理员，其余人员全部删除
    admins = db.scalars(select(User).where(User.role == "admin").order_by(User.id)).all()
    keep = next((u for u in admins if u.username == "admin"), admins[0] if admins else None)
    if keep is None:
        raise HTTPException(400, "系统里没有管理员账号，无法清理")
    removed = 0
    for u in db.scalars(select(User)).all():
        if u.id != keep.id:
            db.delete(u)
            removed += 1
    keep.name = "admin"
    keep.role = "admin"
    keep.active = True
    keep.department = None
    keep.phone = None
    db.flush()

    db.execute(delete(AuditLog))
    audit(db, "system", None, "reset_demo", user.name,
          {"removed_users": removed, "kept_user": keep.username})

    token = db.get(AppMeta, "reset_token") or AppMeta(key="reset_token", value="")
    token.value = uuid.uuid4().hex
    db.add(token)
    db.commit()

    counts["users"] = removed
    return {"ok": True, "removed": counts, "admin": {"id": keep.id, "username": keep.username},
            "reset_token": token.value, "at": datetime.now().isoformat(timespec="seconds")}
