"""双层证据分片上传会话与已接收分片。"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import TenantModelMixin, UserMixin


class BizEvidenceUploadSessionModel(TenantModelMixin, UserMixin):
    """客户端 2 MiB 分片的持久化会话；远端对象信息仅由服务端写入。"""

    __tablename__ = "biz_evidence_upload_session"
    __table_args__ = (
        Index("ix_biz_evidence_upload_session_tenant_expiry", "tenant_id", "status", "expires_at"),
        {"comment": "证据双层分片上传会话"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    storage_node_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("task_storage_node.id", ondelete="RESTRICT"),
        nullable=False,
        comment="服务端选定的S3存储节点ID",
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False, comment="原始文件名")
    normalized_ext: Mapped[str] = mapped_column(String(8), nullable=False, comment="规范化扩展名")
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, comment="完整文件字节数")
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, comment="完整文件SHA256")
    content_type: Mapped[str] = mapped_column(String(128), nullable=False, comment="证据ContentType")
    chunk_size: Mapped[int] = mapped_column(Integer, nullable=False, comment="客户端分片字节数")
    total_chunks: Mapped[int] = mapped_column(Integer, nullable=False, comment="客户端分片总数")
    temp_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="私有聚合临时文件路径")
    status: Mapped[str] = mapped_column(
        String(24),
        default="uploading",
        nullable=False,
        index=True,
        comment="uploading/remote_uploading/done/failed/expired/aborted",
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="会话过期时间(UTC)")
    remote_key: Mapped[str] = mapped_column(String(512), nullable=False, comment="确定性S3对象键")
    remote_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="本次远端最终化租约开始时间(UTC)"
    )
    finalization_token: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="本次远端最终化唯一令牌"
    )
    remote_version_id: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="S3对象版本ID")
    legal_hold_status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False, comment="证据LegalHold状态(pending/on)"
    )
    error_message: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="脱敏失败原因")
    lock_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="状态机乐观锁版本")


class BizEvidenceUploadChunkModel(TenantModelMixin, UserMixin):
    """已 fsync 并登记的客户端分片；唯一约束支撑同序号幂等。"""

    __tablename__ = "biz_evidence_upload_chunk"
    __table_args__ = (
        UniqueConstraint("session_id", "chunk_index", name="uq_biz_evidence_upload_chunk_session_index"),
        Index("ix_biz_evidence_upload_chunk_tenant_session", "tenant_id", "session_id"),
        {"comment": "证据上传已接收分片"},
    )

    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("biz_evidence_upload_session.id", ondelete="CASCADE"),
        nullable=False,
        comment="上传会话ID",
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, comment="0-based分片序号")
    chunk_size: Mapped[int] = mapped_column(Integer, nullable=False, comment="分片字节数")
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, comment="分片SHA256")
