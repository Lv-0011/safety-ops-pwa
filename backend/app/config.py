"""全局配置：全部通过环境变量覆盖，方便单容器部署。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DB_URL = os.getenv("SAFETY_DB_URL", f"sqlite:///{BASE_DIR / 'data' / 'safety.db'}")
SECRET_KEY = os.getenv("SAFETY_SECRET_KEY", "dev-only-change-me")
UPLOAD_DIR = Path(os.getenv("SAFETY_UPLOAD_DIR", str(BASE_DIR / "data" / "uploads")))
FRONTEND_DIR = Path(os.getenv("SAFETY_FRONTEND_DIR", str(BASE_DIR.parent / "frontend")))
TOKEN_TTL = int(os.getenv("SAFETY_TOKEN_TTL", str(12 * 3600)))

# 演示数据默认关闭：空库启动不再自动写入 admin/admin123 这套账号。
SEED_DEMO = os.getenv("SAFETY_SEED_DEMO", "0") == "1"

# 清库接口默认关闭，必须显式打开并带确认口令，避免误删生产数据。
ALLOW_RESET_DEMO = os.getenv("SAFETY_ALLOW_RESET_DEMO", "0") == "1"
RESET_DEMO_CONFIRM = "RESET"

# 登录失败锁定：同一账号连续失败 N 次锁 M 分钟（内存计数，单进程 uvicorn 有效）。
LOGIN_MAX_FAILS = int(os.getenv("SAFETY_LOGIN_MAX_FAILS", "5"))
LOGIN_LOCK_SECONDS = int(os.getenv("SAFETY_LOGIN_LOCK_SECONDS", str(10 * 60)))

# 允许跨域的前端地址，逗号分隔；默认留空 = 只允许同源（前后端本来同服务）。
CORS_ORIGINS = [o.strip() for o in os.getenv("SAFETY_CORS_ORIGINS", "").split(",") if o.strip()]

# 同步接口每页条数，满了客户端继续翻页。
SYNC_PAGE_SIZE = int(os.getenv("SAFETY_SYNC_PAGE_SIZE", "500"))

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)