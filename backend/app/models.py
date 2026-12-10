"""领域模型。

设计原则：
1. 所有业务表都有 updated_at，离线增量同步只靠它（pull?since=）。
2. 所有允许离线创建的实体都有 client_uuid 唯一键，保证重试幂等。
3. 流程性内容（JSA 步骤、作业票检查项、审批链）用 JSON 存，避免过早拆表。
"""
from datetime import datetime, date

from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def now() -> datetime:
    return datetime.now()


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now, index=True)


class ClientMixin:
    """离线创建的幂等键。服务端按 (entity, client_uuid) 判重。"""
    client_uuid: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), default="worker")  # worker/supervisor/manager/admin
    department: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    certificates: Mapped[list["Certificate"]] = relationship(back_populates="user")


class Sop(TimestampMixin, Base):
    """SOP 库：文本 + 结构化要点，前端直接缓存到 IndexedDB 供离线查看。"""
    __tablename__ = "sops"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64), index=True)  # 动火/受限空间/高处/用电/机械/通用
    version: Mapped[str] = mapped_column(String(16), default="v1.0")
    scope: Mapped[str | None] = mapped_column(String(255))       # 适用范围
    content: Mapped[str] = mapped_column(Text)                    # Markdown 正文
    key_points: Mapped[list] = mapped_column(JSON, default=list)  # ["必须先通风 15min", ...]
    ppe: Mapped[list] = mapped_column(JSON, default=list)         # 需求劳保用品
    legal_basis: Mapped[str | None] = mapped_column(String(255))  # GB 30871-2022 等
    review_due: Mapped[date | None] = mapped_column(Date)         # 复审日期
    owner: Mapped[str | None] = mapped_column(String(64))


class SopVersion(Base):
    """SOP 历史版本：正文或标题被改动前留档，避免覆盖式修改无法追溯。"""
    __tablename__ = "sop_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    sop_id: Mapped[int] = mapped_column(ForeignKey("sops.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(200))
    version: Mapped[str | None] = mapped_column(String(16))
    content: Mapped[str | None] = mapped_column(Text)
    editor: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class Jsa(TimestampMixin, ClientMixin, Base):
    """作业前风险分析：作业步骤 -> 危害 -> 控制措施 -> 剩余风险。"""
    __tablename__ = "jsas"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    task_name: Mapped[str] = mapped_column(String(200))
    area: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(64))
    work_date: Mapped[date | None] = mapped_column(Date)
    # [{seq, step, hazard, consequence, likelihood, severity, controls, residual, responsible}]
    steps: Mapped[list] = mapped_column(JSON, default=list)
    risk_level: Mapped[str] = mapped_column(String(16), default="medium")  # low/medium/high/critical
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)  # draft/submitted/approved
    created_by: Mapped[str | None] = mapped_column(String(64))
    approved_by: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # [{"role": "作业负责人", "name": "张伟", "at": "...", "path": "signatures/xxx.png"}]
    signatures: Mapped[list] = mapped_column(JSON, default=list)

    permits: Mapped[list["Permit"]] = relationship(back_populates="jsa")


class Permit(TimestampMixin, ClientMixin, Base):
    """作业票：动火 / 受限空间 / 高处 / 临时用电 / 吊装 / 动土 / 断路 / 盲板。"""
    __tablename__ = "permits"

    id: Mapped[int] = mapped_column(primary_key=True)
    ptw_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    ptype: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(200))
    area: Mapped[str | None] = mapped_column(String(120))
    jsa_id: Mapped[int | None] = mapped_column(ForeignKey("jsas.id"))
    valid_from: Mapped[datetime | None] = mapped_column(DateTime)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime)
    # [{"item": "已办理动火审批", "checked": true, "by": "张三", "at": "..."}]
    checklist: Mapped[list] = mapped_column(JSON, default=list)
    gas_test: Mapped[dict] = mapped_column(JSON, default=dict)  # {"o2": 20.9, "lel": 0, "h2s": 0, "co": 0, "at": "..."}
    # [{"role": "作业负责人", "name": "李四", "result": "approved", "at": "...", "comment": ""}]
    approvals: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    # draft/pending/approved/active/closed/rejected/expired
    applicant: Mapped[str | None] = mapped_column(String(64))  # 申请人
    guardian: Mapped[str | None] = mapped_column(String(64))   # 监护人
    # [{"role": "审批人", "name": "李海涛", "at": "...", "path": "signatures/xxx.png"}]
    signatures: Mapped[list] = mapped_column(JSON, default=list)

    jsa: Mapped["Jsa | None"] = relationship(back_populates="permits")


class Hazard(TimestampMixin, ClientMixin, Base):
    """隐患随手拍：拍照 + 定位 + 分级 + 整改闭环。"""
    __tablename__ = "hazards"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    location: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64))     # 设备/消防/用电/防护/行为/环境
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16), default="general")  # general/major/critical
    photo_path: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), default="reported", index=True)
    # reported/assigned/rectifying/pending_verify/closed
    reporter: Mapped[str | None] = mapped_column(String(64))
    assignee: Mapped[str | None] = mapped_column(String(64))
    due_date: Mapped[date | None] = mapped_column(Date)
    rectify_note: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    geo: Mapped[dict] = mapped_column(JSON, default=dict)  # {"lat":.., "lng":.., "accuracy":..}


class Certificate(TimestampMixin, Base):
    """证书台账：特种作业操作证、培训合格证，用于到期提醒。"""
    __tablename__ = "certificates"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))       # 低压电工证 / 焊工证 / 有限空间作业证
    cert_no: Mapped[str | None] = mapped_column(String(64))
    issuer: Mapped[str | None] = mapped_column(String(120))
    issued_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date] = mapped_column(Date, index=True)
    file_path: Mapped[str | None] = mapped_column(String(255))

    user: Mapped["User"] = relationship(back_populates="certificates")


class TrainingRecord(TimestampMixin, Base):
    """培训记录 + 培训矩阵（岗位必修课程）。"""
    __tablename__ = "training_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course: Mapped[str] = mapped_column(String(120))
    trained_on: Mapped[date] = mapped_column(Date)
    hours: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[str] = mapped_column(String(16), default="pass")
    note: Mapped[str | None] = mapped_column(String(255))


class AuditLog(Base):
    """审计留痕：审批、状态变更都要写，用于应对检查。"""
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class SyncOpLog(Base):
    """离线推送日志，用于排查“手机上有但服务器没有”的问题。"""
    __tablename__ = "sync_op_logs"
    __table_args__ = (UniqueConstraint("client_uuid", name="uq_sync_client_uuid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_uuid: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(32))
    server_id: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[str] = mapped_column(String(16))
    actor: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class DeletedRecord(Base):
    """删除墓碑：客户端靠它把本地已经缓存、服务端已删掉的记录一并删掉。

    没有这张表，增量同步只能新增和更新，删过的记录会永远留在手机上。
    """
    __tablename__ = "deleted_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(32), index=True)
    record_id: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class AppMeta(Base):
    """系统级键值：reset_token 用于通知客户端清空本地缓存后重新全量拉取。"""
    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), default="")
