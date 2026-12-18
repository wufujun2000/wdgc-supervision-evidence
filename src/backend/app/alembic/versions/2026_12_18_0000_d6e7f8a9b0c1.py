"""T-0018 双层证据分片上传会话与分片台账

Revision ID: d6e7f8a9b0c1
Revises: c5d6e7f8a9b0
Create Date: 2026-12-18 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d6e7f8a9b0c1"
down_revision: str | None = "c5d6e7f8a9b0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _common_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("uuid", sa.String(length=64), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("created_id", sa.Integer(), nullable=True),
        sa.Column("updated_id", sa.Integer(), nullable=True),
        sa.Column("deleted_id", sa.Integer(), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "biz_evidence_upload_session",
        *_common_columns(),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("storage_node_id", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("normalized_ext", sa.String(length=8), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=128), nullable=False),
        sa.Column("chunk_size", sa.Integer(), nullable=False),
        sa.Column("total_chunks", sa.Integer(), nullable=False),
        sa.Column("temp_path", sa.String(length=1024), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("remote_key", sa.String(length=512), nullable=False),
        sa.Column("remote_version_id", sa.String(length=128), nullable=True),
        sa.Column("legal_hold_status", sa.String(length=16), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("lock_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["biz_project.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["storage_node_id"], ["task_storage_node.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["plat_enterprise.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        comment="证据双层分片上传会话",
    )
    op.create_index("ix_biz_evidence_upload_session_tenant_expiry", "biz_evidence_upload_session", ["tenant_id", "status", "expires_at"])
    op.create_index("ix_biz_evidence_upload_session_uuid", "biz_evidence_upload_session", ["uuid"], unique=True)
    op.create_index("ix_biz_evidence_upload_session_tenant_id", "biz_evidence_upload_session", ["tenant_id"])
    op.create_index("ix_biz_evidence_upload_session_project_id", "biz_evidence_upload_session", ["project_id"])
    op.create_index("ix_biz_evidence_upload_session_status", "biz_evidence_upload_session", ["status"])
    op.create_index("ix_biz_evidence_upload_session_created_id", "biz_evidence_upload_session", ["created_id"])
    op.create_index("ix_biz_evidence_upload_session_updated_id", "biz_evidence_upload_session", ["updated_id"])
    op.create_index("ix_biz_evidence_upload_session_deleted_id", "biz_evidence_upload_session", ["deleted_id"])
    op.create_index("ix_biz_evidence_upload_session_is_deleted", "biz_evidence_upload_session", ["is_deleted"])
    op.create_index("ix_biz_evidence_upload_session_created_time", "biz_evidence_upload_session", ["created_time"])
    op.create_index("ix_biz_evidence_upload_session_id", "biz_evidence_upload_session", ["id"])

    op.create_table(
        "biz_evidence_upload_chunk",
        *_common_columns(),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["biz_evidence_upload_session.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["plat_enterprise.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "chunk_index", name="uq_biz_evidence_upload_chunk_session_index"),
        comment="证据上传已接收分片",
    )
    op.create_index("ix_biz_evidence_upload_chunk_tenant_session", "biz_evidence_upload_chunk", ["tenant_id", "session_id"])
    op.create_index("ix_biz_evidence_upload_chunk_uuid", "biz_evidence_upload_chunk", ["uuid"], unique=True)
    op.create_index("ix_biz_evidence_upload_chunk_tenant_id", "biz_evidence_upload_chunk", ["tenant_id"])
    op.create_index("ix_biz_evidence_upload_chunk_created_id", "biz_evidence_upload_chunk", ["created_id"])
    op.create_index("ix_biz_evidence_upload_chunk_updated_id", "biz_evidence_upload_chunk", ["updated_id"])
    op.create_index("ix_biz_evidence_upload_chunk_deleted_id", "biz_evidence_upload_chunk", ["deleted_id"])
    op.create_index("ix_biz_evidence_upload_chunk_is_deleted", "biz_evidence_upload_chunk", ["is_deleted"])
    op.create_index("ix_biz_evidence_upload_chunk_created_time", "biz_evidence_upload_chunk", ["created_time"])
    op.create_index("ix_biz_evidence_upload_chunk_id", "biz_evidence_upload_chunk", ["id"])


def downgrade() -> None:
    op.drop_table("biz_evidence_upload_chunk")
    op.drop_table("biz_evidence_upload_session")
