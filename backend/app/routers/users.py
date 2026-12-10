"""人员管理：管理员/车间主任维护作业人员账号，并给人员录证书。"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user, hash_password, require_manager
from ..database import get_db
from ..models import Certificate, DeletedRecord, TrainingRecord, User
from ..schemas import (CertificateIn, CertificateUpdateIn, PasswordResetIn, TrainingRecordIn,
                       UserCreateIn, UserUpdateIn)
from ..services.codes import audit
from ..services.coerce import to_date
from ..services.serialize import row_to_dict

router = APIRouter(prefix="/api/users", tags=["users"])

ROLES = {"worker", "supervisor", "manager", "admin"}


def _public(user: User) -> dict:
    data = row_to_dict(user)
    data.pop("password_hash", None)
    return data


@router.get("")
def list_users(include_inactive: bool = True, db: Session = Depends(get_db),
               user=Depends(require_manager)):
    stmt = select(User).order_by(User.role, User.id)
    if not include_inactive:
        stmt = stmt.where(User.active.is_(True))
    users = db.scalars(stmt).all()

    # 顺带把每人证书数带出来，列表上一眼能看出谁缺证
    certs = db.scalars(select(Certificate)).all()
    cert_count: dict[int, int] = {}
    for c in certs:
        cert_count[c.user_id] = cert_count.get(c.user_id, 0) + 1

    items = []
    for u in users:
        item = _public(u)
        item["cert_count"] = cert_count.get(u.id, 0)
        items.append(item)
    return {"items": items, "total": len(items)}


@router.post("")
def create_user(body: UserCreateIn, db: Session = Depends(get_db), user=Depends(require_manager)):
    if body.role not in ROLES:
        raise HTTPException(400, "角色不合法")
    if body.role in {"manager", "admin"} and user.role != "admin":
        raise HTTPException(403, "只有管理员可以创建管理类账号")
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(400, "账号已存在")
    if len(body.password) < 6:
        raise HTTPException(400, "初始密码至少 6 位")

    new_user = User(
        username=body.username.strip(),
        name=body.name.strip(),
        role=body.role,
        department=body.department,
        phone=body.phone,
        password_hash=hash_password(body.password),
        active=True,
    )
    db.add(new_user)
    db.flush()
    audit(db, "user", new_user.id, "create", user.name, {"role": body.role})
    db.commit()
    return _public(new_user)


@router.patch("/{user_id}")
def update_user(user_id: int, body: UserUpdateIn, db: Session = Depends(get_db),
                user=Depends(require_manager)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "用户不存在")
    if body.role and body.role not in ROLES:
        raise HTTPException(400, "角色不合法")
    if body.role in {"manager", "admin"} and user.role != "admin":
        raise HTTPException(403, "只有管理员可以授予管理类角色")
    if target.id == user.id and body.active is False:
        raise HTTPException(400, "不能停用自己的账号")

    for field in ("name", "role", "department", "phone"):
        value = getattr(body, field)
        if value is not None:
            setattr(target, field, value)
    if body.active is not None:
        target.active = body.active
    audit(db, "user", target.id, "update", user.name, body.model_dump(exclude_none=True))
    db.commit()
    return _public(target)


@router.post("/{user_id}/reset-password")
def reset_password(user_id: int, body: PasswordResetIn, db: Session = Depends(get_db),
                   user=Depends(require_manager)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "用户不存在")
    if target.role in {"manager", "admin"} and user.role != "admin":
        raise HTTPException(403, "只有管理员可以重置管理类账号密码")
    if len(body.password) < 6:
        raise HTTPException(400, "密码至少 6 位")
    target.password_hash = hash_password(body.password)
    audit(db, "user", target.id, "reset_password", user.name)
    db.commit()
    return {"ok": True}


@router.post("/{user_id}/certificates")
def add_certificate(user_id: int, body: CertificateIn, db: Session = Depends(get_db),
                    user=Depends(require_manager)):
    """给某个人录证书，到期提醒自动开始工作。"""
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "用户不存在")
    expires = to_date(body.expires_on)
    if not expires or expires < date(1990, 1, 1):
        raise HTTPException(400, "到期日期不合法")

    cert = Certificate(
        user_id=target.id,
        name=body.name,
        cert_no=body.cert_no,
        issuer=body.issuer,
        issued_on=to_date(body.issued_on),
        expires_on=expires,
    )
    db.add(cert)
    db.flush()
    audit(db, "certificate", cert.id, "create", user.name, {"user_id": target.id})
    db.commit()
    data = row_to_dict(cert)
    data["holder"] = target.name
    data["days_left"] = (expires - date.today()).days
    return data


@router.post("/{user_id}/training")
def add_training(user_id: int, body: TrainingRecordIn, db: Session = Depends(get_db),
                 user=Depends(require_manager)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "用户不存在")
    trained = to_date(body.trained_on) or date.today()
    record = TrainingRecord(user_id=target.id, course=body.course, trained_on=trained,
                            hours=body.hours or 0, result=body.result or "pass", note=body.note)
    db.add(record)
    db.flush()
    audit(db, "training", record.id, "create", user.name, {"user_id": target.id})
    db.commit()
    return row_to_dict(record)

@router.patch("/{user_id}/certificates/{cert_id}")
def update_certificate(user_id: int, cert_id: int, body: CertificateUpdateIn,
                       db: Session = Depends(get_db), user=Depends(require_manager)):
    """改证书信息或续期。续期按原到期日加年，不改历史。"""
    cert = db.get(Certificate, cert_id)
    if not cert or cert.user_id != user_id:
        raise HTTPException(404, "证书不存在")

    if body.name is not None:
        if not body.name.strip():
            raise HTTPException(400, "证书名称不能为空")
        cert.name = body.name.strip()
    for field in ("cert_no", "issuer"):
        value = getattr(body, field)
        if value is not None:
            setattr(cert, field, value)
    if body.issued_on is not None:
        cert.issued_on = to_date(body.issued_on)
    if body.expires_on is not None:
        expires = to_date(body.expires_on)
        if not expires or expires < date(1990, 1, 1):
            raise HTTPException(400, "到期日期不合法")
        cert.expires_on = expires
    if body.renew_years:
        if body.renew_years < 1 or body.renew_years > 20:
            raise HTTPException(400, "续期年限需在 1–20 年之间")
        base = cert.expires_on
        if body.renew_from:
            base = to_date(body.renew_from)
            if not base or base < date(1990, 1, 1):
                raise HTTPException(400, "续期起始日期不合法")
        elif body.expires_on is not None:
            base = cert.expires_on
        try:
            cert.expires_on = base.replace(year=base.year + body.renew_years)
        except ValueError:  # 2 月 29 日
            cert.expires_on = base.replace(year=base.year + body.renew_years, day=28)

    audit(db, "certificate", cert.id, "update", user.name,
          body.model_dump(exclude_none=True))
    db.commit()
    data = row_to_dict(cert)
    data["days_left"] = (cert.expires_on - date.today()).days
    return data


@router.delete("/{user_id}/certificates/{cert_id}")
def delete_certificate(user_id: int, cert_id: int, db: Session = Depends(get_db),
                       user=Depends(require_manager)):
    cert = db.get(Certificate, cert_id)
    if not cert or cert.user_id != user_id:
        raise HTTPException(404, "证书不存在")
    audit(db, "certificate", cert.id, "delete", user.name, {"name": cert.name})
    db.add(DeletedRecord(entity="certificate", record_id=cert.id, actor=user.name))
    db.delete(cert)
    db.commit()
    return {"ok": True}
