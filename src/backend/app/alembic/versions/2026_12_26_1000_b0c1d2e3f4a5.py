"""T-0036 B3-B 合规归档任务表与到期销毁审批台账表

Revision ID: b0c1d2e3f4a5
Revises: a9b0c1d2e3f4
Create Date: 2026-12-26 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b0c1d2e3f4a5"
down_revision: str | None = "a9b0c1d2e3f4"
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
        "biz_evidence_archive_job",
        *_common_columns(),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column("job_no", sa.String(length=64), nullable=False, comment="归档任务编号"),
        sa.Column("category_scope", sa.String(length=8), nullable=False, comment="打包范围(ALL或01~11危大类编码)"),
        sa.Column("include_statutory_tables", sa.Boolean(), nullable=False, comment="是否附带5张法定履约台账Excel"),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            comment="任务状态(pending/processing/completed/blocked_tampered/failed)",
        ),
        sa.Column("total_objects", sa.Integer(), nullable=False, comment="待核验对象总数"),
        sa.Column("verified_objects", sa.Integer(), nullable=False, comment="已完成核验对象数"),
        sa.Column("tampered_count", sa.Integer(), nullable=False, comment="检出篡改异常对象数"),
        sa.Column("tampered_details_json", sa.Text(), nullable=True, comment="阻断异常明细JSON"),
        sa.Column("package_filename", sa.String(length=255), nullable=True, comment="归档包文件名"),
        sa.Column("package_path", sa.String(length=1024), nullable=True, comment="内部私有归档包路径(禁止对外暴露)"),
        sa.Column("package_size", sa.BigInteger(), nullable=True, comment="归档包字节数"),
        sa.Column("package_sha256", sa.String(length=64), nullable=True, comment="归档包SHA256"),
        sa.Column("header_overrides_json", sa.Text(), nullable=True, comment="法定台账表头补填JSON"),
        sa.Column("error_message", sa.Text(), nullable=True, comment="脱敏失败原因"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True, comment="开始打包时间(UTC)"),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True, comment="结束时间(UTC)"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["plat_enterprise.id"],
            name=op.f("fk_biz_evidence_archive_job_tenant_id_plat_enterprise"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["biz_project.id"],
            name=op.f("fk_biz_evidence_archive_job_project_id_biz_project"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_evidence_archive_job")),
        sa.UniqueConstraint("job_no", name="uq_biz_evidence_archive_job_job_no"),
        comment="合规证据包异步归档导出任务表",
    )
    op.create_index("ix_biz_evidence_archive_job_id", "biz_evidence_archive_job", ["id"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_uuid", "biz_evidence_archive_job", ["uuid"], unique=True)
    op.create_index("ix_biz_evidence_archive_job_tenant_id", "biz_evidence_archive_job", ["tenant_id"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_is_deleted", "biz_evidence_archive_job", ["is_deleted"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_created_time", "biz_evidence_archive_job", ["created_time"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_created_id", "biz_evidence_archive_job", ["created_id"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_updated_id", "biz_evidence_archive_job", ["updated_id"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_deleted_id", "biz_evidence_archive_job", ["deleted_id"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_project_id", "biz_evidence_archive_job", ["project_id"], unique=False)
    op.create_index("ix_biz_evidence_archive_job_status", "biz_evidence_archive_job", ["status"], unique=False)
    op.create_index(
        "ix_biz_evidence_archive_job_tenant_proj_status",
        "biz_evidence_archive_job",
        ["tenant_id", "project_id", "status"],
        unique=False,
    )

    op.create_table(
        "biz_evidence_disposal_record",
        *_common_columns(),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column("media_id", sa.Integer(), nullable=False, comment="原媒体证据ID"),
        sa.Column("media_guid", sa.String(length=36), nullable=False, comment="原影像全局GUID(B011)"),
        sa.Column("original_sha256", sa.String(length=64), nullable=False, comment="原文件SHA256(B301)"),
        sa.Column("original_storage_path", sa.String(length=512), nullable=False, comment="原6段逻辑归档路径(B304)"),
        sa.Column("retention_class", sa.String(length=32), nullable=False, comment="原留存档位"),
        sa.Column("actual_completion_date", sa.Date(), nullable=False, comment="实际竣工日期"),
        sa.Column("retention_expires_at", sa.Date(), nullable=False, comment="留存期满日期"),
        sa.Column("approval_no", sa.String(length=64), nullable=False, comment="销毁审批单号"),
        sa.Column("approver_name", sa.String(length=64), nullable=False, comment="线下签字企业技术负责人姓名"),
        sa.Column("signed_date", sa.Date(), nullable=True, comment="审批单签字日期"),
        sa.Column("disposal_reason", sa.Text(), nullable=False, comment="销毁原因说明"),
        sa.Column("attachment_filename", sa.String(length=255), nullable=False, comment="审批单附件原始文件名"),
        sa.Column("attachment_content_type", sa.String(length=128), nullable=False, comment="审批单附件ContentType"),
        sa.Column("attachment_size", sa.Integer(), nullable=False, comment="审批单附件字节数"),
        sa.Column("attachment_sha256", sa.String(length=64), nullable=False, comment="审批单附件SHA256"),
        sa.Column(
            "attachment_storage_path",
            sa.String(length=1024),
            nullable=False,
            comment="内部私有审批单附件路径(禁止对外暴露)",
        ),
        sa.Column("operator_user_id", sa.Integer(), nullable=False, comment="执行操作人用户ID"),
        sa.Column("operator_emp_no", sa.String(length=32), nullable=False, comment="执行操作人工号"),
        sa.Column("operator_name", sa.String(length=64), nullable=False, comment="执行操作人姓名"),
        sa.Column("disposed_at", sa.DateTime(timezone=True), nullable=False, comment="受控逻辑销毁时间(UTC)"),
        sa.Column(
            "cloud_lock_handoff_status",
            sa.String(length=24),
            nullable=False,
            comment="云端对象锁处置衔接态(pending_t0028)",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["plat_enterprise.id"],
            name=op.f("fk_biz_evidence_disposal_record_tenant_id_plat_enterprise"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["biz_project.id"],
            name=op.f("fk_biz_evidence_disposal_record_project_id_biz_project"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["media_id"],
            ["biz_evidence_media.id"],
            name=op.f("fk_biz_evidence_disposal_record_media_id_biz_evidence_media"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_evidence_disposal_record")),
        sa.UniqueConstraint("media_id", name="uq_biz_evidence_disposal_record_media_id"),
        comment="证据到期受控销毁审批台账表",
    )
    op.create_index("ix_biz_evidence_disposal_record_id", "biz_evidence_disposal_record", ["id"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_uuid", "biz_evidence_disposal_record", ["uuid"], unique=True)
    op.create_index("ix_biz_evidence_disposal_record_tenant_id", "biz_evidence_disposal_record", ["tenant_id"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_is_deleted", "biz_evidence_disposal_record", ["is_deleted"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_created_time", "biz_evidence_disposal_record", ["created_time"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_created_id", "biz_evidence_disposal_record", ["created_id"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_updated_id", "biz_evidence_disposal_record", ["updated_id"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_deleted_id", "biz_evidence_disposal_record", ["deleted_id"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_project_id", "biz_evidence_disposal_record", ["project_id"], unique=False)
    op.create_index("ix_biz_evidence_disposal_record_media_id", "biz_evidence_disposal_record", ["media_id"], unique=False)
    op.create_index(
        "ix_biz_evidence_disposal_record_tenant_proj",
        "biz_evidence_disposal_record",
        ["tenant_id", "project_id"],
        unique=False,
    )
    op.create_index(
        "ix_biz_evidence_disposal_record_approval_no",
        "biz_evidence_disposal_record",
        ["tenant_id", "approval_no"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("biz_evidence_disposal_record")
    op.drop_table("biz_evidence_archive_job")
