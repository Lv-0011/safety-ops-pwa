from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import FRONTEND_DIR, SEED_DEMO, UPLOAD_DIR
from .database import Base, SessionLocal, engine
from .routers import admin, audit, auth, dashboard, hazard, jsa, permit, sop, sync, training, users
from .seed import seed_all

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    if SEED_DEMO:
        with SessionLocal() as db:
            seed_all(db)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="安全作业通 SafetyOps",
    description="SOP 库 / JSA / 作业票 / 隐患随手拍 / 培训证书，离线优先 PWA",
    version="0.6.4",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version}


for r in (auth.router, dashboard.router, sop.router, jsa.router, permit.router,
          hazard.router, training.router, users.router, audit.router, admin.router, sync.router):
    app.include_router(r)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

# 前端是纯静态 PWA，直接由后端托管，单容器即可运行
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")