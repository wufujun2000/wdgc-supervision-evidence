"""双层证据分片上传会话与已接收分片。"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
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


class BizEvidenceMediaModel(TenantModelMixin, UserMixin):
    """媒体证据台账（24 契约字段 + 内部物理映射与生命周期状态）。

    两阶段生命周期：draft 为业务草稿（可软删/重拍），sealed 为业务固化点（不可改删）；
    普通上传服务只维护物理映射与 VersionId，不设置 Legal Hold，lock_status 保持 pending，
    由后续独立锁服务（T-0028）按 object_key + version_id + sha256 接缝接管。
    """

    __tablename__ = "biz_evidence_media"
    __table_args__ = (
        Index("ix_biz_evidence_media_tenant_project_node_status", "tenant_id", "project_id", "project_node_id", "status"),
        Index("ix_biz_evidence_media_tenant_project_created", "tenant_id", "project_id", "created_id"),
        UniqueConstraint("upload_session_id", name="uq_biz_evidence_media_upload_session_id"),
        UniqueConstraint("media_guid", name="uq_biz_evidence_media_media_guid"),
        UniqueConstraint("object_key", name="uq_biz_evidence_media_object_key"),
        {"comment": "证据媒体台账表"},
    )

    # ── 关联与内部映射（公开输出不得暴露 object_key/version_id）─────────────
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    project_node_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("biz_project_node.id", ondelete="RESTRICT"),
        index=True,
        default=None,
        nullable=True,
        comment="项目实际节点ID(00非清单影像为空)",
    )
    upload_session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "biz_evidence_upload_session.id",
            name="fk_biz_evidence_media_upload_session",
            ondelete="RESTRICT",
        ),
        nullable=False,
        comment="上传会话ID(唯一绑定)",
    )
    object_key: Mapped[str] = mapped_column(String(512), nullable=False, comment="云端物理对象键(纯ASCII不可变键)")
    version_id: Mapped[str] = mapped_column(String(128), nullable=False, comment="S3对象真实VersionId")
    client_clock_drift_ms: Mapped[int | None] = mapped_column(
        BigInteger, default=None, nullable=True, comment="客户端校准时钟减服务端时钟的有符号毫秒差"
    )
    chain_tx_hash: Mapped[str | None] = mapped_column(
        String(128), default=None, nullable=True, comment="上链交易哈希预留槽位(一期不上链)"
    )
    status: Mapped[str] = mapped_column(
        String(16), default="draft", nullable=False, comment="业务生命周期状态(draft:草稿 sealed:已固化)"
    )
    integrity_status: Mapped[str] = mapped_column(
        String(16), default="unchecked", nullable=False, comment="完整性校验态(unchecked/valid/tampered)"
    )
    lock_status: Mapped[str] = mapped_column(
        String(16), default="pending", nullable=False, comment="对象锁状态(pending，T-0028锁服务接缝)"
    )

    # ── B001~B011 必填核心字段 ─────────────────────────────────────────
    project_code: Mapped[str] = mapped_column(String(32), nullable=False, comment="B001 项目唯一编码")
    category_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="B002 危大类编码(01~11/00)")
    stage_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="B003 施工阶段编码(01/02/03)")
    node_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="B004 采集节点编号(A-册-序/A-册-E序/T-00)")
    capture_mode: Mapped[str] = mapped_column(String(1), nullable=False, comment="B005 采集形态(V/P)")
    media_kind: Mapped[str] = mapped_column(String(8), nullable=False, comment="B006 介质类型(photo/video/paper)")
    shot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, comment="B007 拍摄时间(UTC毫秒)")
    shooter_emp_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="B008 拍摄人员工号")
    related_doc_nos: Mapped[str] = mapped_column(String(512), default="", nullable=False, comment="B009 关联纸质单据编号")
    core_risk_brief: Mapped[str] = mapped_column(String(256), nullable=False, comment="B010 核心风险简述")
    media_guid: Mapped[str] = mapped_column(String(36), nullable=False, comment="B011 影像全局GUID")

    # ── B101~B106 业务选填字段 ─────────────────────────────────────────
    gps: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="B101 GPS坐标(lat,lon)")
    bim_component_code: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="B102 BIM构件编码")
    site_location_desc: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="B103 现场部位描述")
    supplement_note: Mapped[str | None] = mapped_column(String(50), default=None, nullable=True, comment="B104 影像补充说明")
    rectify_flag: Mapped[str | None] = mapped_column(String(8), default=None, nullable=True, comment="B105 整改闭环标识(QZ/GZ/HW)")
    supervision_inspect_no: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="B106 监管督查编号"
    )

    # ── B201~B203 AI 预留字段（一期可空不实现）────────────────────────────
    ai_risk_labels: Mapped[str | None] = mapped_column(String(255), default=None, nullable=True, comment="B201 AI风险识别标签(预留)")
    ai_confidence: Mapped[float | None] = mapped_column(Float, default=None, nullable=True, comment="B202 AI置信度(预留)")
    ai_snapshot_ref: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="B203 识别截图关联ID(预留)")

    # ── B301~B304 系统存证字段 ─────────────────────────────────────────
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, comment="B301 原始文件SHA256")
    attested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="B302 平台存证时间戳(UTC毫秒，seal时写入)"
    )
    uploader_emp_no: Mapped[str] = mapped_column(String(32), nullable=False, comment="B303 上传操作人工号")
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False, comment="B304 6段业务逻辑归档路径")

    # ── 运行态辅助字段（不计入 24 字段）────────────────────────────────────
    nonlist_scene: Mapped[str | None] = mapped_column(
        String(32), default=None, nullable=True, comment="00非清单场景(三类固定子目录之一)"
    )
    attach_tag: Mapped[str | None] = mapped_column(
        String(8), default=None, nullable=True, comment="文件名附加标识(QZ/GZ/HW/LZ/YJ/JC)"
    )
    is_accident: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否事故调查取证")
    min_duty_role: Mapped[str | None] = mapped_column(
        String(2), default=None, nullable=True, comment="节点最低履职角色快照(SA/SP/SZ，00为空)"
    )
