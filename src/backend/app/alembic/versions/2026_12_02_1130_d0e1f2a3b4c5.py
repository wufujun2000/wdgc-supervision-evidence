"""M2：biz_project_baseline_lock 增加显式乐观锁版本号 lock_version

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
Create Date: 2026-12-02 11:30:00

消除项目换锁并发检测对 MySQL DATETIME 秒级壁钟精度（locked_time >= started_at）的依赖，
改用单调递增整数 lock_version + (project_id, lock_version) 唯一约束。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d0e1f2a3b4c5"
down_revision: str | None = "c9d0e1f2a3b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("biz_project_baseline_lock", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "lock_version",
                sa.Integer(),
                nullable=False,
                server_default="1",
                comment="项目换锁乐观锁版本号(从1递增)",
            )
        )
        batch_op.create_unique_constraint(
            "uq_biz_project_baseline_lock_project_version",
            ["project_id", "lock_version"],
        )
    with op.batch_alter_table("biz_project_baseline_lock", schema=None) as batch_op:
        batch_op.alter_column(
            "lock_version",
            existing_type=sa.Integer(),
            existing_nullable=False,
            existing_comment="项目换锁乐观锁版本号(从1递增)",
            server_default=None,
        )


def downgrade() -> None:
    with op.batch_alter_table("biz_project_baseline_lock", schema=None) as batch_op:
        batch_op.drop_constraint("uq_biz_project_baseline_lock_project_version", type_="unique")
        batch_op.drop_column("lock_version")
