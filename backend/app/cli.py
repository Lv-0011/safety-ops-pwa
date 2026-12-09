"""服务器端命令行工具：忘密码 / 找回账号时用，不需要登录网页。

在 backend 目录下执行：

    python -m app.cli list-users                  # 看有哪些账号
    python -m app.cli reset-password admin        # 给 admin 生成一个随机临时密码
    python -m app.cli reset-password admin 密码   # 直接指定新密码
    python -m app.cli whoami                      # 看当前连的是哪个数据库

Jetson Nano 上（systemd 部署）就是：
    cd /opt/safetyops/backend && /opt/safetyops/venv/bin/python -m app.cli reset-password admin
"""
import argparse
import secrets
import sys

from sqlalchemy import select

from .auth import hash_password
from .config import DB_URL
from .database import Base, SessionLocal, engine
from .models import User
from .services.codes import audit


def list_users() -> int:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        users = list(db.scalars(select(User).order_by(User.id)))
        if not users:
            print("数据库里还没有账号。")
            return 0
        print(f"{'id':<4}{'账号':<14}{'姓名':<12}{'角色':<12}{'状态'}")
        for u in users:
            print(f"{u.id:<4}{u.username:<14}{u.name or '-':<12}{u.role:<12}{'启用' if u.active else '停用'}")
    return 0


def reset_password(username: str, password: str | None = None) -> int:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if not user:
            names = ", ".join(u.username for u in db.scalars(select(User)))
            print(f"找不到账号：{username}")
            if names:
                print(f"现有账号：{names}")
            return 1

        pwd = (password or "").strip()
        generated = not pwd
        if generated:
            pwd = secrets.token_urlsafe(9)[:12]

        user.password_hash = hash_password(pwd)
        if not user.active:          # 停用的账号顺手恢复，否则登不进去
            user.active = True
            print("该账号原为停用状态，已一并启用。")
        audit(db, "user", user.id, "cli_reset_password", "命令行")
        db.commit()

        print(f"已重置账号 {user.username}（{user.name or '未填姓名'}）的密码。")
        print(f"新密码：{pwd}")
        if generated:
            print("这是随机生成的临时密码，登录后请到「设置 → 修改密码」改掉。")
    return 0


def whoami() -> int:
    print(f"数据库：{DB_URL}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="安全作业通 SafetyOps 运维命令")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-users", help="列出所有账号")
    sub.add_parser("whoami", help="显示当前使用的数据库")

    p_reset = sub.add_parser("reset-password", help="重置某个账号的密码（忘了密码用这个）")
    p_reset.add_argument("username", help="账号名，例如 admin")
    p_reset.add_argument("password", nargs="?", default=None, help="新密码；不填则自动生成随机临时密码")

    args = parser.parse_args(argv)
    if args.cmd == "list-users":
        return list_users()
    if args.cmd == "whoami":
        return whoami()
    if args.cmd == "reset-password":
        if args.password is not None and len(args.password) < 6:
            print("密码至少 6 位。")
            return 2
        return reset_password(args.username, args.password)
    return 2


if __name__ == "__main__":
    sys.exit(main())