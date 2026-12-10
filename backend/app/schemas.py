from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordChangeIn(BaseModel):
    """本人改密码：必须提供原密码，避免 token 泄露后被人直接改掉。"""
    old_password: str
    new_password: str = Field(min_length=6, max_length=64)


class UserOut(BaseModel):
    id: int
    username: str
    name: str
    role: str
    department: Optional[str] = None
    phone: Optional[str] = None


class JsaIn(BaseModel):
    client_uuid: Optional[str] = None
    task_name: str
    area: Optional[str] = None
    department: Optional[str] = None
    work_date: Optional[date] = None
    steps: list[dict[str, Any]] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high", "critical"] = "medium"
    status: Literal["draft", "submitted", "approved"] = "submitted"


class JsaApproveIn(BaseModel):
    approved: bool = True
    comment: Optional[str] = None


class PermitIn(BaseModel):
    client_uuid: Optional[str] = None
    ptype: str
    title: str = Field(min_length=1, max_length=120)
    area: str = Field(min_length=1, max_length=80)
    jsa_id: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None
    checklist: list[dict[str, Any]] = Field(default_factory=list)
    gas_test: dict[str, Any] = Field(default_factory=dict)
    guardian: str = Field(min_length=1, max_length=40)


class PermitActionIn(BaseModel):
    action: Literal["approve", "reject", "activate", "close"]
    comment: Optional[str] = None
    signature_base64: Optional[str] = None   # 审批时现场签字


class SignIn(BaseModel):
    """通用签字：role 用于票面落款，name 默认取当前用户。"""
    role: str = "作业负责人"
    name: Optional[str] = None
    image_base64: str


class HazardIn(BaseModel):
    client_uuid: Optional[str] = None
    location: str
    category: str
    description: str
    severity: Literal["general", "major", "critical"] = "general"
    photo_base64: Optional[str] = None      # 允许离线先存 base64，联网再落盘
    geo: dict[str, Any] = Field(default_factory=dict)
    due_date: Optional[date] = None


class HazardCloseIn(BaseModel):
    rectify_note: str
    status: Literal["rectifying", "pending_verify", "closed"] = "closed"


class SyncOp(BaseModel):
    entity: Literal["jsa", "permit", "hazard"]
    client_uuid: str
    op: Literal["create", "update"] = "create"
    payload: dict[str, Any]


class SyncPushIn(BaseModel):
    ops: list[SyncOp] = Field(default_factory=list)


class ResetDemoIn(BaseModel):
    """清库必须手打 RESET，防止误点。"""
    confirm: str = ""

class UserCreateIn(BaseModel):
    username: str
    name: str
    password: str
    role: Literal["worker", "supervisor", "manager", "admin"] = "worker"
    department: Optional[str] = None
    phone: Optional[str] = None


class UserUpdateIn(BaseModel):
    name: Optional[str] = None
    role: Optional[Literal["worker", "supervisor", "manager", "admin"]] = None
    department: Optional[str] = None
    phone: Optional[str] = None
    active: Optional[bool] = None


class PasswordResetIn(BaseModel):
    password: str


class SopIn(BaseModel):
    code: str
    title: str
    category: str
    version: str = "v1.0"
    scope: Optional[str] = None
    content: str = ""
    key_points: list = []
    ppe: list = []
    legal_basis: Optional[str] = None
    review_due: Optional[str] = None  # YYYY-MM-DD
    owner: Optional[str] = None


class SopUpdateIn(BaseModel):
    code: Optional[str] = None
    title: Optional[str] = None
    category: Optional[str] = None
    version: Optional[str] = None
    scope: Optional[str] = None
    content: Optional[str] = None
    key_points: Optional[list] = None
    ppe: Optional[list] = None
    legal_basis: Optional[str] = None
    review_due: Optional[str] = None
    owner: Optional[str] = None


class ImageIn(BaseModel):
    image_base64: str


class CertificateIn(BaseModel):
    name: str
    cert_no: Optional[str] = None
    issuer: Optional[str] = None
    issued_on: Optional[str] = None   # YYYY-MM-DD
    expires_on: str                    # YYYY-MM-DD


class CertificateUpdateIn(BaseModel):
    name: Optional[str] = None
    cert_no: Optional[str] = None
    issuer: Optional[str] = None
    issued_on: Optional[str] = None   # YYYY-MM-DD
    expires_on: Optional[str] = None  # YYYY-MM-DD
    renew_years: Optional[int] = None  # 续期：基数日期上加 N 年
    renew_from: Optional[str] = None   # 续期基数日（YYYY-MM-DD），不填用当前到期日


class TrainingRecordIn(BaseModel):
    course: str
    trained_on: Optional[str] = None
    hours: int = 0
    result: str = "pass"
    note: Optional[str] = None
