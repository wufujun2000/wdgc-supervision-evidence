"""收紧 biz_project_node/review 外键为 RESTRICT 并对齐 hazard_code 列注释

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-12-09 16:00:00

清零 4ef4d93 §5.1 #4 与 §5.2 #7：
1. biz_project_node.project_id、biz_project_node_review.project_id、
   biz_project_node_review.project_node_id 外键 ondelete CASCADE → RESTRICT；
2. biz_project_member_hazard.hazard_code 列注释 (01~12) → (01~11)。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4c5d6e7f8a9"
down_revision: str | None = "a3b4c5d6e7f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _recreate_fk(table: str, fk_name: str, local_col: str, ref_table: str, *, ondelete: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table(table, schema=None, recreate="always") as batch_op:
            batch_op.drop_constraint(fk_name, type_="foreignkey")
            batch_op.create_foreign_key(fk_name, ref_table, [local_col], ["id"], ondelete=ondelete)
        return
    op.drop_constraint(fk_name, table, type_="foreignkey")
    op.create_foreign_key(fk_name, table, ref_table, [local_col], ["id"], ondelete=ondelete)


def upgrade() -> None:
    _recreate_fk(
        "biz_project_node_review",
        "fk_biz_project_node_review_project_node_id_biz_project_node",
        "project_node_id",
        "biz_project_node",
        ondelete="RESTRICT",
    )
    _recreate_fk(
        "biz_project_node_review",
        "fk_biz_project_node_review_project_id_biz_project",
        "project_id",
        "biz_project",
        ondelete="RESTRICT",
    )
    _recreate_fk(
        "biz_project_node",
        "fk_biz_project_node_project_id_biz_project",
        "project_id",
        "biz_project",
        ondelete="RESTRICT",
    )

    if op.get_bind().dialect.name != "sqlite":
        op.alter_column(
            "biz_project_member_hazard",
            "hazard_code",
            existing_type=sa.String(length=2),
            existing_nullable=False,
            existing_comment="危大类别编码(01~12)",
            comment="危大类别编码(01~11)",
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column(
            "biz_project_member_hazard",
            "hazard_code",
            existing_type=sa.String(length=2),
            existing_nullable=False,
            existing_comment="危大类别编码(01~11)",
            comment="危大类别编码(01~12)",
        )

    _recreate_fk(
        "biz_project_node",
        "fk_biz_project_node_project_id_biz_project",
        "project_id",
        "biz_project",
        ondelete="CASCADE",
    )
    _recreate_fk(
        "biz_project_node_review",
        "fk_biz_project_node_review_project_id_biz_project",
        "project_id",
        "biz_project",
        ondelete="CASCADE",
    )
    _recreate_fk(
        "biz_project_node_review",
        "fk_biz_project_node_review_project_node_id_biz_project_node",
        "project_node_id",
        "biz_project_node",
        ondelete="CASCADE",
    )
