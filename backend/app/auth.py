"""极简鉴权：PBKDF2 口令 + HMAC 签名 token，不引入 JWT 依赖，单文件可审计。

口令散列格式：pbkdf2_sha256$<迭代次数>$<随机盐>$<摘要>
token 里带口令指纹（pwv），改密码后旧 token 立刻失效。
"""
import hashlib
import hmac
import secrets
import threading
import time

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import LOGIN_LOCK_SECONDS, LOGIN_MAX_FAILS, SECRET_KEY, TOKEN_TTL
from .database import get_db
from .models import User

_ITER = 210_000
_LEGACY_ITER = 120_000          # v0.6.x 的旧散列，仍可校验，登录后建议改密码
_PREFIX = "pbkdf2_sha256"


def hash_password(password: str, salt: str | None = None, iterations: int = _ITER) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"{_PREFIX}${iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        if stored.startswith(_PREFIX + "$"):
            _, iterations, salt, digest = stored.split("$", 3)
            calc = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        else:                                    # 兼容旧的 salt$digest
            salt, digest = stored.split("$", 1)
            calc = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _LEGACY_ITER).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc, digest)


def password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode()).hexdigest()[:10]


def create_token(user: User, ttl: int = TOKEN_TTL) -> str:
    exp = int(time.time()) + ttl
    raw = f"{user.id}.{exp}.{password_fingerprint(user.password_hash)}"
    sig = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{raw}.{sig}"


def parse_token(token: str) -> tuple[int, str] | None:
    """返回 (user_id, 口令指纹)；签名不对 / 过期 / 旧格式一律 None。"""
    try:
        uid, exp, pwv, sig = token.split(".")
        raw = f"{uid}.{exp}.{pwv}"
        expect = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(expect, sig) or int(exp) < time.time():
            return None
        return int(uid), pwv
    except Exception:
        return None


def user_from_token(token: str, db: Session) -> User | None:
    parsed = parse_token(token)
    if not parsed:
        return None
    uid, pwv = parsed
    user = db.scalar(select(User).where(User.id == uid, User.active.is_(True)))
    if not user or password_fingerprint(user.password_hash) != pwv:
        return None
    return user


def current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "缺少 token")
    user = user_from_token(authorization.split(" ", 1)[1].strip(), db)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token 无效或已过期")
    return user


# ---------------- 登录失败锁定 ----------------
# 单进程 uvicorn 下用内存计数即可；多进程部署时每个 worker 各算各的，仍能挡住暴力尝试。

_fail_lock = threading.Lock()
_failures: dict[str, tuple[int, float]] = {}   # key -> (失败次数, 锁定到哪个时间戳)


def login_locked(key: str) -> int:
    """返回剩余锁定秒数，0 表示可以尝试。"""
    now = time.time()
    with _fail_lock:
        count, until = _failures.get(key, (0, 0.0))
        if until and until > now:
            return int(until - now)
        if until and until <= now:
            _failures.pop(key, None)
        return 0


def record_login_failure(key: str) -> int:
    """记一次失败；达到阈值则锁定并返回锁定时长（秒）。"""
    now = time.time()
    with _fail_lock:
        if len(_failures) > 5000:                       # 防止被灌爆内存
            for k, (_, u) in list(_failures.items()):
                if u and u < now:
                    _failures.pop(k, None)
        count, until = _failures.get(key, (0, 0.0))
        if until and until > now:
            return int(until - now)
        count += 1
        if count >= LOGIN_MAX_FAILS:
            _failures[key] = (0, now + LOGIN_LOCK_SECONDS)
            return LOGIN_LOCK_SECONDS
        _failures[key] = (count, 0.0)
        return 0


def clear_login_failures(key: str) -> None:
    with _fail_lock:
        _failures.pop(key, None)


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