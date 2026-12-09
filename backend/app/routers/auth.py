from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import create_token, current_user, hash_password, verify_password
from ..database import get_db
from ..models import User
from ..schemas import LoginIn, PasswordChangeIn
from ..services.codes import audit
from ..services.serialize import row_to_dict

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username))
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "用户名或密码错误")
    audit(db, "user", user.id, "login", user.name, {"username": user.username})
    db.commit()

    data = row_to_dict(user)
    data.pop("password_hash", None)
    return {"token": create_token(user.id), "user": data}


@router.post("/password")
def change_password(body: PasswordChangeIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """登录后自己改密码：校验原密码，改完立刻生效。"""
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "原密码不正确")
    if body.old_password == body.new_password:
        raise HTTPException(400, "新密码不能与原密码相同")
    user.password_hash = hash_password(body.new_password)
    audit(db, "user", user.id, "change_password", user.name)
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    data = row_to_dict(user)
    data.pop("password_hash", None)
    return data