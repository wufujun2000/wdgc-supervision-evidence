"""Align evidence upload column comments with ORM metadata

Revision ID: f8a9b0c1d2e3
Revises: e7f8a9b0c1d2
Create Date: 2026-12-21 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f8a9b0c1d2e3"
down_revision: str | None = "e7f8a9b0c1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _common_columns() -> list[tuple[str, sa.types.TypeEngine, bool, str]]:
    """Frozen common column definitions; never import mutable runtime models here."""
    return [
        ("id", sa.Integer(), False, "主键ID"),
        ("uuid", sa.String(length=64), False, "UUID全局唯一标识"),
        ("is_deleted", sa.Boolean(), False, "是否已删除(0:未删除 1:已删除)"),
        ("created_time", sa.DateTime(timezone=True), False, "创建时间"),
        ("updated_time", sa.DateTime(timezone=True), False, "更新时间"),
        ("deleted_time", sa.DateTime(timezone=True), True, "删除时间"),
        ("tenant_id", sa.Integer(), False, "所属监理企业租户ID"),
        ("created_id", sa.Integer(), True, "创建人ID"),
        ("updated_id", sa.Integer(), True, "更新人ID"),
        ("deleted_id", sa.Integer(), True, "删除人ID"),
    ]


def _session_columns() -> list[tuple[str, sa.types.TypeEngine, bool, str]]:
    return _common_columns() + [
        ("project_id", sa.Integer(), False, "项目ID"),
        ("storage_node_id", sa.Integer(), False, "服务端选定的S3存储节点ID"),
        ("filename", sa.String(length=255), False, "原始文件名"),
        ("normalized_ext", sa.String(length=8), False, "规范化扩展名"),
        ("file_size", sa.Integer(), False, "完整文件字节数"),
        ("sha256", sa.String(length=64), False, "完整文件SHA256"),
        ("content_type", sa.String(length=128), False, "证据ContentType"),
        ("chunk_size", sa.Integer(), False, "客户端分片字节数"),
        ("total_chunks", sa.Integer(), False, "客户端分片总数"),
        ("temp_path", sa.String(length=1024), False, "私有聚合临时文件路径"),
        ("status", sa.String(length=24), False, "uploading/remote_uploading/done/failed/expired/aborted"),
        ("expires_at", sa.DateTime(timezone=True), False, "会话过期时间(UTC)"),
        ("remote_key", sa.String(length=512), False, "确定性S3对象键"),
        ("remote_started_at", sa.DateTime(timezone=True), True, "本次远端最终化租约开始时间(UTC)"),
        ("finalization_token", sa.String(length=64), True, "本次远端最终化唯一令牌"),
        ("remote_version_id", sa.String(length=128), True, "S3对象版本ID"),
        ("legal_hold_status", sa.String(length=16), False, "证据LegalHold状态(pending/on)"),
        ("error_message", sa.Text(), True, "脱敏失败原因"),
        ("lock_version", sa.Integer(), False, "状态机乐观锁版本"),
    ]


def _chunk_columns() -> list[tuple[str, sa.types.TypeEngine, bool, str]]:
    return _common_columns() + [
        ("session_id", sa.Integer(), False, "上传会话ID"),
        ("chunk_index", sa.Integer(), False, "0-based分片序号"),
        ("chunk_size", sa.Integer(), False, "分片字节数"),
        ("sha256", sa.String(length=64), False, "分片SHA256"),
    ]


def _alter_comments(table_name: str, columns: list[tuple[str, sa.types.TypeEngine, bool, str]], *, remove: bool) -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    for column_name, existing_type, nullable, comment in columns:
        options = {"autoincrement": True} if column_name == "id" else {}
        op.alter_column(
            table_name,
            column_name,
            existing_type=existing_type,
            existing_nullable=nullable,
            existing_comment=comment if remove else None,
            comment=None if remove else comment,
            **options,
        )


def upgrade() -> None:
    _alter_comments("biz_evidence_upload_session", _session_columns(), remove=False)
    _alter_comments("biz_evidence_upload_chunk", _chunk_columns(), remove=False)


def downgrade() -> None:
    _alter_comments("biz_evidence_upload_chunk", _chunk_columns(), remove=True)
    _alter_comments("biz_evidence_upload_session", _session_columns(), remove=True)
