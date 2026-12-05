"""同步模型与数据库 4 处列元信息差异（补齐 3 处列注释）

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-05 23:58:00

对齐以下 3 处 ORM 模型已更新但存量建表迁移未同步的列注释（配合 UserModel.pwd_must_change
改用 SqlalchemyUtil.get_boolean_server_default，彻底消除 MySQL dev 启动自动迁移误报）：
1. biz_project.status
2. plat_identity_audit.event_type
3. sys_user.mobile
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3b4c5d6e7f8"
down_revision: str | None = "f2a3b4c5d6e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EVENT_TYPE_COMMENT_NEW = (
    "事件类型(member_bind/member_disable/member_release/member_reinstate/"
    "owner_release/owner_reinstate_unfreeze/password_reset/wx_bind/appointment_replace)"
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return

    op.alter_column(
        "biz_project",
        "status",
        existing_type=sa.Integer(),
        existing_nullable=False,
        existing_comment="项目状态(0:正常 1:停用)",
        comment="项目状态(0:在监 1:已停工 2:筹备中 3:已竣工[不可逆])",
    )
    op.alter_column(
        "plat_identity_audit",
        "event_type",
        existing_type=sa.String(length=32),
        existing_nullable=False,
        existing_comment="事件类型",
        comment=_EVENT_TYPE_COMMENT_NEW,
    )
    op.alter_column(
        "sys_user",
        "mobile",
        existing_type=sa.String(length=11),
        existing_nullable=True,
        existing_comment="手机号",
        comment="手机号(全平台唯一)",
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return

    op.alter_column(
        "sys_user",
        "mobile",
        existing_type=sa.String(length=11),
        existing_nullable=True,
        existing_comment="手机号(全平台唯一)",
        comment="手机号",
    )
    op.alter_column(
        "plat_identity_audit",
        "event_type",
        existing_type=sa.String(length=32),
        existing_nullable=False,
        existing_comment=_EVENT_TYPE_COMMENT_NEW,
        comment="事件类型",
    )
    op.alter_column(
        "biz_project",
        "status",
        existing_type=sa.Integer(),
        existing_nullable=False,
        existing_comment="项目状态(0:在监 1:已停工 2:筹备中 3:已竣工[不可逆])",
        comment="项目状态(0:正常 1:停用)",
    )
