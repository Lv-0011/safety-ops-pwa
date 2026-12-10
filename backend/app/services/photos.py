"""图片落盘：SOP 配图、隐患现场照片共用一套校验，避免各写一份宽严不一的实现。"""
import base64
import binascii
import uuid

from fastapi import HTTPException

from ..config import UPLOAD_DIR

MAX_BYTES = 5 * 1024 * 1024


def _target_dir(subdir: str):
    folder = UPLOAD_DIR / subdir if subdir else UPLOAD_DIR
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_photo(data: str, subdir: str = "sops") -> str:
    """校验并落盘，返回相对路径，如 sops/ab12.jpg；前端拼 /uploads/ 即可访问。"""
    if not data or "," not in data[:80]:
        raise HTTPException(400, "图片数据格式不正确")
    header, payload = data.split(",", 1)
    if "image/" not in header:
        raise HTTPException(400, "仅支持 PNG / JPEG / WebP 图片")
    try:
        raw = base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "图片数据无法解码") from exc
    if len(raw) < 200:
        raise HTTPException(400, "图片内容为空")
    if not (raw.startswith(b"\x89PNG") or raw.startswith(b"\xff\xd8") or raw[:4] == b"RIFF"):
        raise HTTPException(400, "不是有效的图片文件")
    if len(raw) > MAX_BYTES:
        raise HTTPException(400, "图片过大，请压缩后再传")
    ext = "png" if raw.startswith(b"\x89PNG") else "jpg"
    name = f"{uuid.uuid4().hex}.{ext}"
    (_target_dir(subdir) / name).write_bytes(raw)
    return f"{subdir}/{name}" if subdir else name