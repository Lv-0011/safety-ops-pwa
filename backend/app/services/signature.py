"""手写签名：前端 Canvas 导出 PNG dataURL，服务端校验后落盘。"""
import base64
import binascii
import uuid
from datetime import datetime

from fastapi import HTTPException

from ..config import UPLOAD_DIR

SIGN_DIR = UPLOAD_DIR / "signatures"
SIGN_DIR.mkdir(parents=True, exist_ok=True)

MAX_BYTES = 2 * 1024 * 1024  # 签名图不应超过 2MB，超过基本是传了原图


def save_signature(data: str) -> str:
    """返回相对路径，如 signatures/ab12.png；前端拼 /uploads/ 即可访问。"""
    if not data or "," not in data[:80]:
        raise HTTPException(400, "签名数据格式不正确，应为 data:image/png;base64,...")
    header, payload = data.split(",", 1)
    if "image/png" not in header and "image/jpeg" not in header:
        raise HTTPException(400, "签名仅支持 PNG / JPEG")
    try:
        raw = base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "签名数据无法解码") from exc
    if len(raw) < 100:
        raise HTTPException(400, "签名内容为空，请重新签写")
    if not (raw.startswith(b"\x89PNG") or raw.startswith(b"\xff\xd8")):
        raise HTTPException(400, "签名不是有效的图片")
    if len(raw) > MAX_BYTES:
        raise HTTPException(400, "签名图过大")
    ext = "png" if "png" in header else "jpg"
    name = f"{uuid.uuid4().hex}.{ext}"
    (SIGN_DIR / name).write_bytes(raw)
    return f"signatures/{name}"


def signature_entry(role: str, name: str, path: str) -> dict:
    return {
        "role": role,
        "name": name,
        "path": path,
        "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def absolute(path: str | None):
    """给 PDF 用的文件系统路径。"""
    if not path:
        return None
    return str(UPLOAD_DIR / path)