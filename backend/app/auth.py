"""极简鉴权：PBKDF2 口令 + HMAC 签名 token，不引入 JWT 依赖，单文件可审计。"""
import hashlib
import hmac
import time

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import SECRET_KEY, TOKEN_TTL
from .database import get_db
from .models import User

_ITER = 120_000


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or hashlib.sha256(str(time.time()).encode()).hexdigest()[:16]
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITER).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _ITER).hex()
    return hmac.compare_digest(calc, digest)


def create_token(user_id: int, ttl: int = TOKEN_TTL) -> str:
    exp = int(time.time()) + ttl
    raw = f"{user_id}.{exp}"
    sig = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{raw}.{sig}"


def parse_token(token: str) -> int | None:
    try:
        uid, exp, sig = token.split(".")
        raw = f"{uid}.{exp}"
        expect = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(expect, sig) or int(exp) < time.time():
            return None
        return int(uid)
    except Exception:
        return None


def current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "缺少 token")
    uid = parse_token(authorization.split(" ", 1)[1].strip())
    if not uid:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token 无效或已过期")
    user = db.scalar(select(User).where(User.id == uid, User.active.is_(True)))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户不存在")
    return user


MANAGER_ROLES = {"supervisor", "manager", "admin"}


ROLE_CN = {"supervisor": "班组长", "manager": "车间主任", "admin": "安全总监"}


def sign_role(owner_name: str | None, guardian_name: str | None, user: User) -> str | None:
    """现场签字身份判定：只有作业负责人本人、监护人、班组长及以上可签。

    返回该用户在这张票上的签字身份；无权签字返回 None。身份由后端判定，
    不接受前端自报，避免普通作业人员冒充"作业负责人"签字。
    """
    name = (user.name or "").strip()
    if name and owner_name and name == owner_name.strip():
        return "作业负责人"
    if name and guardian_name and name == guardian_name.strip():
        return "监护人"
    if user.role in MANAGER_ROLES:
        return ROLE_CN.get(user.role, user.role)
    return None


def require_manager(user: User = Depends(current_user)) -> User:
    if user.role not in MANAGER_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "需要主管及以上权限")
    return user