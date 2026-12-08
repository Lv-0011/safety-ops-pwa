FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    SAFETY_DB_URL=sqlite:////data/safety.db \
    SAFETY_UPLOAD_DIR=/data/uploads

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend backend
COPY frontend frontend

RUN mkdir -p /data/uploads
VOLUME ["/data"]
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "backend"]
