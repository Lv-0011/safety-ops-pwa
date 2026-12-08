from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import create_token, current_user, verify_password
from ..database import get_db
from ..models import User
from ..schemas import LoginIn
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


@router.get("/me")
def me(user: User = Depends(current_user)):
    data = row_to_dict(user)
    data.pop("password_hash", None)
    return data