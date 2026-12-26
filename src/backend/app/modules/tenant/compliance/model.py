"""T-0036 B3-B 合规出证归档导出与到期受控销毁台账模型。"""

from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import TenantModelMixin, UserMixin


class BizEvidenceArchiveJobModel(TenantModelMixin, UserMixin):
    """合规证据包异步归档导出任务表（T-0036 DoD #3）。"""

    __tablename__ = "biz_evidence_archive_job"
    __table_args__ = (
        UniqueConstraint("job_no", name="uq_biz_evidence_archive_job_job_no"),
        Index("ix_biz_evidence_archive_job_tenant_proj_status", "tenant_id", "project_id", "status"),
        {"comment": "合规证据包异步归档导出任务表"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    job_no: Mapped[str] = mapped_column(String(64), nullable=False, comment="归档任务编号")
    category_scope: Mapped[str] = mapped_column(
        String(8), nullable=False, comment="打包范围(ALL或01~11危大类编码)"
    )
    include_statutory_tables: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False, comment="是否附带5张法定履约台账Excel"
    )
    status: Mapped[str] = mapped_column(
        String(24),
        default="pending",
        nullable=False,
        index=True,
        comment="任务状态(pending/processing/completed/blocked_tampered/failed)",
    )
    total_objects: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="待核验对象总数")
    verified_objects: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="已完成核验对象数")
    tampered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="检出篡改异常对象数")
    tampered_details_json: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="阻断异常明细JSON"
    )
    package_filename: Mapped[str | None] = mapped_column(
        String(255), default=None, nullable=True, comment="归档包文件名"
    )
    package_path: Mapped[str | None] = mapped_column(
        String(1024), default=None, nullable=True, comment="内部私有归档包路径(禁止对外暴露)"
    )
    package_size: Mapped[int | None] = mapped_column(
        BigInteger, default=None, nullable=True, comment="归档包字节数"
    )
    package_sha256: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="归档包SHA256"
    )
    header_overrides_json: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="法定台账表头补填JSON"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, default=None, nullable=True, comment="脱敏失败原因"
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="开始打包时间(UTC)"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="结束时间(UTC)"
    )


class BizEvidenceDisposalRecordModel(TenantModelMixin, UserMixin):
    """证据到期受控销毁审批台账表（T-0036 DoD #4）。

    永久留存线下签字盖章《影像资料到期销毁审批单》附件元数据、操作人与原 SHA256；
    云端物理对象锁解除与物理删对象严格由 T-0028 独立锁服务承接。
    """

    __tablename__ = "biz_evidence_disposal_record"
    __table_args__ = (
        UniqueConstraint("media_id", name="uq_biz_evidence_disposal_record_media_id"),
        Index("ix_biz_evidence_disposal_record_tenant_proj", "tenant_id", "project_id"),
        Index("ix_biz_evidence_disposal_record_approval_no", "tenant_id", "approval_no"),
        {"comment": "证据到期受控销毁审批台账表"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    media_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_evidence_media.id", ondelete="RESTRICT"), index=True, nullable=False, comment="原媒体证据ID"
    )
    media_guid: Mapped[str] = mapped_column(String(36), nullable=False, comment="原影像全局GUID(B011)")
    original_sha256: Mapped[str] = mapped_column(String(64), nullable=False, comment="原文件SHA256(B301)")
    original_storage_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="原6段逻辑归档路径(B304)")
    retention_class: Mapped[str] = mapped_column(String(32), nullable=False, comment="原留存档位")
    actual_completion_date: Mapped[date] = mapped_column(Date, nullable=False, comment="实际竣工日期")
    retention_expires_at: Mapped[date] = mapped_column(Date, nullable=False, comment="留存期满日期")
    approval_no: Mapped[str] = mapped_column(String(64), nullable=False, comment="销毁审批单号")
    approver_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="线下签字企业技术负责人姓名")
    signed_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="审批单签字日期")
    disposal_reason: Mapped[str] = mapped_column(Text, nullable=False, comment="销毁原因说明")
    attachment_filename: Mapped[str] = mapped_column(String(255), nullable=False, comment="审批单附件原始文件名")
    attachment_content_type: Mapped[str] = mapped_column(String(128), nullable=False, comment="审批单附件ContentType")
    attachment_size: Mapped[int] = mapped_column(Integer, nullable=False, comment="审批单附件字节数")
    attachment_sha256: Mapped[str] = mapped_column(String(64), nullable=False, comment="审批单附件SHA256")
    attachment_storage_path: Mapped[str] = mapped_column(
        String(1024), nullable=False, comment="内部私有审批单附件路径(禁止对外暴露)"
    )
    operator_user_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="执行操作人用户ID")
    operator_emp_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="执行操作人工号")
    operator_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="执行操作人姓名")
    disposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="受控逻辑销毁时间(UTC)")
    cloud_lock_handoff_status: Mapped[str] = mapped_column(
        String(24), default="pending_t0028", nullable=False, comment="云端对象锁处置衔接态(pending_t0028)"
    )
