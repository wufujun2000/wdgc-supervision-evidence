"""合并并行迁移头：Track A 身份闭环（a7b8c9d0e1f2）＋ Track B1 节点契约（b7c8d9e0f1a2）

Revision ID: c9d0e1f2a3b4
Revises: a7b8c9d0e1f2, b7c8d9e0f1a2
Create Date: 2026-12-01 11:00:00

纯 merge 点（无 DDL）：两条并行迁移 down_revision 均指向 f6a7b8c9d0e1 形成多头，
本迁移将两个头合一，保证 `alembic upgrade head` / `stamp head` 单头可用。
若父 Agent 集成时另行创建 merge 迁移，请保留其一、删除另一个，避免再次出现多头。
"""

from collections.abc import Sequence

revision: str = "c9d0e1f2a3b4"
down_revision: str | Sequence[str] | None = ("a7b8c9d0e1f2", "b7c8d9e0f1a2")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
