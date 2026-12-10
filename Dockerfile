FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    SAFETY_DB_URL=sqlite:////data/safety.db \
    SAFETY_UPLOAD_DIR=/data/uploads \
    SAFETY_SEED_DEMO=0

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend backend
COPY frontend frontend

# 以非 root 运行：容器被拿下时也拿不到宿主机之外的权限
RUN useradd -r -u 10001 -g root safetyops \
    && mkdir -p /data/uploads \
    && chown -R safetyops:root /data /app
USER safetyops

VOLUME ["/data"]
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend"]
