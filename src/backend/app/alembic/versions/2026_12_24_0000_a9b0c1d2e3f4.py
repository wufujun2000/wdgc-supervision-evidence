"""T-0032 B3-A 图片/视频/纸质媒体证据元数据台账

Revision ID: a9b0c1d2e3f4
Revises: f8a9b0c1d2e3
Create Date: 2026-12-24 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9b0c1d2e3f4"
down_revision: str | None = "f8a9b0c1d2e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _common_columns() -> list[sa.Column]:
    return [
        sa.Column("tenant_id", sa.Integer(), nullable=False, comment="所属监理企业租户ID"),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
    ]


def upgrade() -> None:
    op.create_table(
        "biz_evidence_media",
        *_common_columns(),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column("project_node_id", sa.Integer(), nullable=True, comment="项目实际节点ID(00非清单影像为空)"),
        sa.Column("upload_session_id", sa.Integer(), nullable=False, comment="上传会话ID(唯一绑定)"),
        sa.Column("object_key", sa.String(length=512), nullable=False, comment="云端物理对象键(纯ASCII不可变键)"),
        sa.Column("version_id", sa.String(length=128), nullable=False, comment="S3对象真实VersionId"),
        sa.Column(
            "client_clock_drift_ms",
            sa.BigInteger(),
            nullable=True,
            comment="客户端校准时钟减服务端时钟的有符号毫秒差",
        ),
        sa.Column("chain_tx_hash", sa.String(length=128), nullable=True, comment="上链交易哈希预留槽位(一期不上链)"),
        sa.Column("status", sa.String(length=16), nullable=False, comment="业务生命周期状态(draft:草稿 sealed:已固化)"),
        sa.Column(
            "integrity_status",
            sa.String(length=16),
            nullable=False,
            comment="完整性校验态(unchecked/valid/tampered)",
        ),
        sa.Column("lock_status", sa.String(length=16), nullable=False, comment="对象锁状态(pending，T-0028锁服务接缝)"),
        sa.Column("project_code", sa.String(length=32), nullable=False, comment="B001 项目唯一编码"),
        sa.Column("category_code", sa.String(length=2), nullable=False, comment="B002 危大类编码(01~11/00)"),
        sa.Column("stage_code", sa.String(length=2), nullable=False, comment="B003 施工阶段编码(01/02/03)"),
        sa.Column("node_code", sa.String(length=16), nullable=False, comment="B004 采集节点编号(A-册-序/A-册-E序/T-00)"),
        sa.Column("capture_mode", sa.String(length=1), nullable=False, comment="B005 采集形态(V/P)"),
        sa.Column("media_kind", sa.String(length=8), nullable=False, comment="B006 介质类型(photo/video/paper)"),
        sa.Column("shot_at", sa.DateTime(timezone=True), nullable=False, comment="B007 拍摄时间(UTC毫秒)"),
        sa.Column("shooter_emp_no", sa.String(length=32), nullable=False, comment="B008 拍摄人员工号"),
        sa.Column("related_doc_nos", sa.String(length=512), nullable=False, comment="B009 关联纸质单据编号"),
        sa.Column("core_risk_brief", sa.String(length=256), nullable=False, comment="B010 核心风险简述"),
        sa.Column("media_guid", sa.String(length=36), nullable=False, comment="B011 影像全局GUID"),
        sa.Column("gps", sa.String(length=64), nullable=True, comment="B101 GPS坐标(lat,lon)"),
        sa.Column("bim_component_code", sa.String(length=64), nullable=True, comment="B102 BIM构件编码"),
        sa.Column("site_location_desc", sa.String(length=128), nullable=True, comment="B103 现场部位描述"),
        sa.Column("supplement_note", sa.String(length=50), nullable=True, comment="B104 影像补充说明"),
        sa.Column("rectify_flag", sa.String(length=8), nullable=True, comment="B105 整改闭环标识(QZ/GZ/HW)"),
        sa.Column("supervision_inspect_no", sa.String(length=64), nullable=True, comment="B106 监管督查编号"),
        sa.Column("ai_risk_labels", sa.String(length=255), nullable=True, comment="B201 AI风险识别标签(预留)"),
        sa.Column("ai_confidence", sa.Float(), nullable=True, comment="B202 AI置信度(预留)"),
        sa.Column("ai_snapshot_ref", sa.String(length=64), nullable=True, comment="B203 识别截图关联ID(预留)"),
        sa.Column("sha256", sa.String(length=64), nullable=False, comment="B301 原始文件SHA256"),
        sa.Column(
            "attested_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="B302 平台存证时间戳(UTC毫秒，seal时写入)",
        ),
        sa.Column("uploader_emp_no", sa.String(length=32), nullable=False, comment="B303 上传操作人工号"),
        sa.Column("storage_path", sa.String(length=512), nullable=False, comment="B304 6段业务逻辑归档路径"),
        sa.Column("nonlist_scene", sa.String(length=32), nullable=True, comment="00非清单场景(三类固定子目录之一)"),
        sa.Column("attach_tag", sa.String(length=8), nullable=True, comment="文件名附加标识(QZ/GZ/HW/LZ/YJ/JC)"),
        sa.Column("is_accident", sa.Boolean(), nullable=False, comment="是否事故调查取证"),
        sa.Column("min_duty_role", sa.String(length=2), nullable=True, comment="节点最低履职角色快照(SA/SP/SZ，00为空)"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["plat_enterprise.id"],
            name="fk_biz_evidence_media_tenant_id_plat_enterprise",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["biz_project.id"],
            name="fk_biz_evidence_media_project_id_biz_project",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_node_id"],
            ["biz_project_node.id"],
            name="fk_biz_evidence_media_project_node_id_biz_project_node",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["upload_session_id"],
            ["biz_evidence_upload_session.id"],
            name="fk_biz_evidence_media_upload_session",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_biz_evidence_media"),
        sa.UniqueConstraint("upload_session_id", name="uq_biz_evidence_media_upload_session_id"),
        sa.UniqueConstraint("media_guid", name="uq_biz_evidence_media_media_guid"),
        sa.UniqueConstraint("object_key", name="uq_biz_evidence_media_object_key"),
        comment="证据媒体台账表",
    )
    op.create_index("ix_biz_evidence_media_id", "biz_evidence_media", ["id"], unique=False)
    op.create_index("ix_biz_evidence_media_uuid", "biz_evidence_media", ["uuid"], unique=True)
    op.create_index("ix_biz_evidence_media_tenant_id", "biz_evidence_media", ["tenant_id"], unique=False)
    op.create_index("ix_biz_evidence_media_is_deleted", "biz_evidence_media", ["is_deleted"], unique=False)
    op.create_index("ix_biz_evidence_media_created_time", "biz_evidence_media", ["created_time"], unique=False)
    op.create_index("ix_biz_evidence_media_created_id", "biz_evidence_media", ["created_id"], unique=False)
    op.create_index("ix_biz_evidence_media_updated_id", "biz_evidence_media", ["updated_id"], unique=False)
    op.create_index("ix_biz_evidence_media_deleted_id", "biz_evidence_media", ["deleted_id"], unique=False)
    op.create_index("ix_biz_evidence_media_project_id", "biz_evidence_media", ["project_id"], unique=False)
    op.create_index("ix_biz_evidence_media_project_node_id", "biz_evidence_media", ["project_node_id"], unique=False)
    op.create_index(
        "ix_biz_evidence_media_tenant_project_node_status",
        "biz_evidence_media",
        ["tenant_id", "project_id", "project_node_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_biz_evidence_media_tenant_project_created",
        "biz_evidence_media",
        ["tenant_id", "project_id", "created_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("biz_evidence_media")
