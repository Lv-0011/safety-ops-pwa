import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from .auth import user_from_token
from .config import CORS_ORIGINS, FRONTEND_DIR, SECRET_KEY, SEED_DEMO, UPLOAD_DIR
from .database import Base, SessionLocal, engine, get_db
from .routers import admin, audit, auth, dashboard, hazard, jsa, permit, sop, sync, training, users
from .seed import seed_all

log = logging.getLogger("safetyops")


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    if SECRET_KEY == "dev-only-change-me":
        log.warning("SAFETY_SECRET_KEY 仍是默认值，生产环境请务必改成随机串（否则 token 可被伪造）")
    if SEED_DEMO:
        with SessionLocal() as db:
            seed_all(db)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="安全作业通 SafetyOps",
    description="SOP 库 / JSA / 作业票 / 隐患随手拍 / 培训证书，离线优先 PWA",
    version="0.7.0",
)

# 默认同源部署，不需要跨域；确有独立前端时用 SAFETY_CORS_ORIGINS 明确列出
if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """基础安全响应头。CSP 允许内联 style（页面大量用 style 属性），脚本只允许本站。"""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(self), microphone=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'self'; base-uri 'self'",
    )
    return response


@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version}


for r in (auth.router, dashboard.router, sop.router, jsa.router, permit.router,
          hazard.router, training.router, users.router, audit.router, admin.router, sync.router):
    app.include_router(r)


@app.get("/uploads/{path:path}")
def uploads(path: str, t: str | None = None,
            authorization: str | None = Header(default=None),
            db: Session = Depends(get_db)):
    """上传的签名/照片不再公开：必须带有效 token（Header 或 ?t= 参数）。

    图片要放进 <img src>，没法带自定义头，所以允许 query 传 token。
    只读、只允许 UPLOAD_DIR 内的文件，防目录穿越。
    """
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    token = token or (t or "")
    if not token or not user_from_token(token, db):
        raise HTTPException(401, "需要登录后才能查看附件")

    target = (UPLOAD_DIR / path).resolve()
    try:
        target.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        raise HTTPException(404, "文件不存在")
    if not target.is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(target, headers={"Cache-Control": "private, max-age=600"})


@app.get("/favicon.ico")
def favicon():
    icon = FRONTEND_DIR / "icons" / "icon-192.png"
    if icon.exists():
        return FileResponse(icon)
    return Response(status_code=204)


# 前端是纯静态 PWA，直接由后端托管，单容器即可运行
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")