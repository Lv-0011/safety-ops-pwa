from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import (clear_login_failures, create_token, current_user, hash_password,
                    login_locked, record_login_failure, verify_password)
from ..database import get_db
from ..models import User
from ..schemas import LoginIn, PasswordChangeIn
from ..services.codes import audit
from ..services.serialize import row_to_dict

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    """口令登录。同一账号连续输错 5 次锁 10 分钟，防在线暴力猜解。"""
    client_ip = (request.client.host if request.client else "unknown") or "unknown"
    key = f"{body.username.strip().lower()}|{client_ip}"

    wait = login_locked(key)
    if wait:
        raise HTTPException(429, f"密码错误次数过多，请 {max(1, wait // 60)} 分钟后再试")

    user = db.scalar(select(User).where(User.username == body.username))
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        locked = record_login_failure(key)
        if locked:
            raise HTTPException(429, f"密码错误次数过多，请 {max(1, locked // 60)} 分钟后再试")
        raise HTTPException(401, "用户名或密码错误")

    clear_login_failures(key)
    audit(db, "user", user.id, "login", user.name, {"username": user.username})
    db.commit()

    data = row_to_dict(user)
    data.pop("password_hash", None)
    return {"token": create_token(user), "user": data}


@router.post("/password")
def change_password(body: PasswordChangeIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """登录后自己改密码：校验原密码，改完立刻生效。

    token 里带口令指纹，因此改完密码后其他设备上的旧 token 自动失效。
    """
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "原密码不正确")
    if body.old_password == body.new_password:
        raise HTTPException(400, "新密码不能与原密码相同")
    user.password_hash = hash_password(body.new_password)
    audit(db, "user", user.id, "change_password", user.name)
    db.commit()
    return {"ok": True, "token": create_token(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    data = row_to_dict(user)
    data.pop("password_hash", None)
    return data