"""补齐 biz_project 第一段已定稿工程基础档案字段（T-0017-B2-02）

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-13 23:50:00

为 biz_project 补齐第一段 §5.3.1 已定稿、第二段 P-TEN-09 法定履约表头预填所需的 9 个可空列：
- short_name (String(32), 项目简称)
- region_province / region_city / region_district (String(32), 工程所在省/市/区县)
- address (String(128), 工程详细地址)
- owner_org_name (String(64), 建设单位名称)
- general_contractor_name (String(64), 施工总包单位名称)
- planned_start_date / planned_completion_date (Date, 计划开工/竣工日期)

按 L-02 口径，不包含“专业分包单位”与“注册监理工程师注册号”（导出弹窗补填/留白）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5d6e7f8a9b0"
down_revision: str | None = "b4c5d6e7f8a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_COLUMNS: tuple[tuple[str, sa.types.TypeEngine, str], ...] = (
    ("short_name", sa.String(length=32), "项目简称"),
    ("region_province", sa.String(length=32), "工程所在省"),
    ("region_city", sa.String(length=32), "工程所在市"),
    ("region_district", sa.String(length=32), "工程所在区县"),
    ("address", sa.String(length=128), "工程详细地址"),
    ("owner_org_name", sa.String(length=64), "建设单位名称"),
    ("general_contractor_name", sa.String(length=64), "施工总包单位名称"),
    ("planned_start_date", sa.Date(), "计划开工日期"),
    ("planned_completion_date", sa.Date(), "计划竣工日期"),
)


def upgrade() -> None:
    for col_name, col_type, col_comment in _NEW_COLUMNS:
        op.add_column(
            "biz_project",
            sa.Column(col_name, col_type, nullable=True, comment=col_comment),
        )


def downgrade() -> None:
    with op.batch_alter_table("biz_project", schema=None) as batch_op:
        for col_name, _col_type, _col_comment in reversed(_NEW_COLUMNS):
            batch_op.drop_column(col_name)
