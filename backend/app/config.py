"""全局配置：全部通过环境变量覆盖，方便单容器部署。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DB_URL = os.getenv("SAFETY_DB_URL", f"sqlite:///{BASE_DIR / 'data' / 'safety.db'}")
SECRET_KEY = os.getenv("SAFETY_SECRET_KEY", "dev-only-change-me")
UPLOAD_DIR = Path(os.getenv("SAFETY_UPLOAD_DIR", str(BASE_DIR / "data" / "uploads")))
FRONTEND_DIR = Path(os.getenv("SAFETY_FRONTEND_DIR", str(BASE_DIR.parent / "frontend")))
TOKEN_TTL = int(os.getenv("SAFETY_TOKEN_TTL", str(12 * 3600)))
SEED_DEMO = os.getenv("SAFETY_SEED_DEMO", "1") == "1"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)