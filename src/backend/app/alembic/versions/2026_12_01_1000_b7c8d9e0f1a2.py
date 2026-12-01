"""B1 新契约：平台标准节点基线版本/标准节点＋租户扩展节点/项目基线锁定（ADR-002 D-1/D-6）

Revision ID: b7c8d9e0f1a2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-01 10:00:00

方案甲（平台全局基线＋租户继承扩展）首批四表：
- plat_node_baseline_version：平台标准节点基线版本头（草稿→发布→归档，发布后冻结）；
- plat_standard_node：版本内标准节点行，业务身份 A-册-序，废弃 node_uid/legacy/subcategory；
- biz_tenant_node_ext：租户扩展节点 A-册-E序（E 命名空间与平台序号隔离，升级不撞号）；
- biz_project_baseline_lock：项目锁定基线版本（每项目一条生效，换版留痕可回溯）。

注意：本迁移与 Track A（身份/认证）可能并行新增迁移，down_revision 均指向
f6a7b8c9d0e1 时会形成多头，由父 Agent 集成时统一 merge，本迁移不擅自改他人迁移。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7c8d9e0f1a2"
down_revision: str | None = "f6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BASE_COLUMNS = (
    sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
    sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
    sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
    sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
    sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
    sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
)
_USER_AUDIT_COLUMNS = (
    sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
    sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
    sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
)


def _base_indexes(table: str, *, user_audit: bool = False) -> None:
    """ModelMixin/UserMixin 派生的固定索引（与 metadata 零漂移）。"""
    with op.batch_alter_table(table, schema=None) as batch_op:
        batch_op.create_index(batch_op.f(f"ix_{table}_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_uuid"), ["uuid"], unique=True)
        if user_audit:
            batch_op.create_index(batch_op.f(f"ix_{table}_created_id"), ["created_id"], unique=False)
            batch_op.create_index(batch_op.f(f"ix_{table}_deleted_id"), ["deleted_id"], unique=False)
            batch_op.create_index(batch_op.f(f"ix_{table}_updated_id"), ["updated_id"], unique=False)


def upgrade() -> None:
    op.create_table(
        "plat_node_baseline_version",
        sa.Column("version_code", sa.String(length=32), nullable=False, comment="版本编码(如 2026-11-30-v1)"),
        sa.Column("name", sa.String(length=128), nullable=False, comment="版本名称"),
        sa.Column("status", sa.Integer(), nullable=False, comment="版本状态(0:草稿 1:已发布 2:已归档)"),
        sa.Column("source_basis", sa.String(length=255), nullable=True, comment="来源依据(源文/决议)"),
        sa.Column("node_count", sa.Integer(), nullable=False, comment="发布时节点总数快照"),
        sa.Column("v_count", sa.Integer(), nullable=False, comment="发布时 V 类节点数快照"),
        sa.Column("p_count", sa.Integer(), nullable=False, comment="发布时 P 类节点数快照"),
        sa.Column("published_time", sa.DateTime(timezone=True), nullable=True, comment="发布时间(UTC)"),
        sa.Column("remark", sa.Text(), nullable=True, comment="备注"),
        *_BASE_COLUMNS,
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plat_node_baseline_version")),
        comment="平台标准节点基线版本表",
    )
    _base_indexes("plat_node_baseline_version")
    with op.batch_alter_table("plat_node_baseline_version", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_plat_node_baseline_version_version_code"), ["version_code"], unique=True)

    op.create_table(
        "plat_standard_node",
        sa.Column("version_id", sa.Integer(), nullable=False, comment="所属基线版本ID"),
        sa.Column("node_code", sa.String(length=16), nullable=False, comment="节点编号(A-册-序，如 A-4-11)"),
        sa.Column("volume", sa.Integer(), nullable=False, comment="册号(1~11，与危大类一一对应)"),
        sa.Column("seq", sa.Integer(), nullable=False, comment="全册连续序号(1~999，不补零)"),
        sa.Column("category_code", sa.String(length=2), nullable=False, comment="危大类编码(01~11)"),
        sa.Column("stage_code", sa.String(length=2), nullable=False, comment="施工阶段编码(01/02/03，仅属性标注)"),
        sa.Column("capture_mode", sa.String(length=1), nullable=False, comment="采集形态(V:视频+照片 P:仅照片，后台手标)"),
        sa.Column("process_name", sa.String(length=255), nullable=False, comment="工序/节点名称"),
        sa.Column("risk_desc", sa.Text(), nullable=True, comment="风险描述"),
        sa.Column("supervision_duty", sa.Text(), nullable=True, comment="监理履职要点"),
        sa.Column("capture_timing", sa.String(length=512), nullable=True, comment="采集时机"),
        sa.Column("capture_content", sa.Text(), nullable=True, comment="采集内容"),
        sa.Column("related_documents", sa.String(length=512), nullable=True, comment="关联纸质单据"),
        sa.Column("sub_table_group", sa.String(length=64), nullable=True, comment="子表分组(源文预留，可空)"),
        sa.Column("sub_table", sa.String(length=64), nullable=True, comment="子表名(源文预留，可空)"),
        sa.Column("status", sa.Integer(), nullable=False, comment="节点状态(0:启用 1:停用)"),
        *_BASE_COLUMNS,
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["plat_node_baseline_version.id"],
            name=op.f("fk_plat_standard_node_version_id_plat_node_baseline_version"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plat_standard_node")),
        sa.UniqueConstraint("version_id", "node_code", name="uq_plat_standard_node_version_code"),
        comment="平台标准节点表",
    )
    _base_indexes("plat_standard_node")
    with op.batch_alter_table("plat_standard_node", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_plat_standard_node_category_code"), ["category_code"], unique=False)
        batch_op.create_index(batch_op.f("ix_plat_standard_node_version_id"), ["version_id"], unique=False)

    op.create_table(
        "biz_tenant_node_ext",
        sa.Column("node_code", sa.String(length=16), nullable=False, comment="扩展节点编号(A-册-E序，如 A-4-E1)"),
        sa.Column("volume", sa.Integer(), nullable=False, comment="册号(1~11，扩展挂入的危大类别分册)"),
        sa.Column("category_code", sa.String(length=2), nullable=False, comment="危大类编码(01~11，随册号)"),
        sa.Column("stage_code", sa.String(length=2), nullable=False, comment="施工阶段编码(01/02/03，仅属性标注)"),
        sa.Column("capture_mode", sa.String(length=1), nullable=False, comment="采集形态(V:视频+照片 P:仅照片，租户手标)"),
        sa.Column("process_name", sa.String(length=255), nullable=False, comment="工序/节点名称"),
        sa.Column("risk_desc", sa.Text(), nullable=True, comment="风险描述"),
        sa.Column("supervision_duty", sa.Text(), nullable=True, comment="监理履职要点"),
        sa.Column("capture_timing", sa.String(length=512), nullable=True, comment="采集时机"),
        sa.Column("capture_content", sa.Text(), nullable=True, comment="采集内容"),
        sa.Column("related_documents", sa.String(length=512), nullable=True, comment="关联纸质单据"),
        sa.Column("base_version_id", sa.Integer(), nullable=False, comment="创建时对照的平台基线版本ID(升级追溯)"),
        sa.Column("status", sa.Integer(), nullable=False, comment="节点状态(0:启用 1:停用)"),
        sa.Column("tenant_id", sa.Integer(), nullable=False, comment="所属监理企业租户ID"),
        *_BASE_COLUMNS,
        *_USER_AUDIT_COLUMNS,
        sa.ForeignKeyConstraint(
            ["base_version_id"],
            ["plat_node_baseline_version.id"],
            name=op.f("fk_biz_tenant_node_ext_base_version_id_plat_node_baseline_version"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["plat_enterprise.id"], name=op.f("fk_biz_tenant_node_ext_tenant_id_plat_enterprise"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_tenant_node_ext")),
        sa.UniqueConstraint("tenant_id", "node_code", name="uq_biz_tenant_node_ext_tenant_code"),
        comment="租户扩展节点表",
    )
    _base_indexes("biz_tenant_node_ext", user_audit=True)
    with op.batch_alter_table("biz_tenant_node_ext", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_biz_tenant_node_ext_base_version_id"), ["base_version_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_tenant_node_ext_category_code"), ["category_code"], unique=False)
        batch_op.create_index(batch_op.f("ix_biz_tenant_node_ext_tenant_id"), ["tenant_id"], unique=False)

    op.create_table(
        "biz_project_baseline_lock",
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column("baseline_version_id", sa.Integer(), nullable=False, comment="锁定的平台基线版本ID"),
        sa.Column("status", sa.Integer(), nullable=False, comment="锁定状态(0:生效 1:被替换)"),
        sa.Column("locked_time", sa.DateTime(timezone=True), nullable=False, comment="锁定时间(UTC)"),
        sa.Column("replaced_time", sa.DateTime(timezone=True), nullable=True, comment="被替换时间(UTC)"),
        sa.Column("tenant_id", sa.Integer(), nullable=False, comment="所属监理企业租户ID"),
        *_BASE_COLUMNS,
        *_USER_AUDIT_COLUMNS,
        sa.ForeignKeyConstraint(
            ["baseline_version_id"],
            ["plat_node_baseline_version.id"],
            name=op.f("fk_biz_project_baseline_lock_baseline_version_id_plat_node_baseline_version"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["biz_project.id"], name=op.f("fk_biz_project_baseline_lock_project_id_biz_project"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["plat_enterprise.id"],
            name=op.f("fk_biz_project_baseline_lock_tenant_id_plat_enterprise"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_biz_project_baseline_lock")),
        comment="项目基线版本锁定表",
    )
    _base_indexes("biz_project_baseline_lock", user_audit=True)
    with op.batch_alter_table("biz_project_baseline_lock", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_biz_project_baseline_lock_baseline_version_id"), ["baseline_version_id"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_biz_project_baseline_lock_project_id"), ["project_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_biz_project_baseline_lock_project_status"), ["project_id", "status"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_biz_project_baseline_lock_tenant_id"), ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_table("biz_project_baseline_lock")
    op.drop_table("biz_tenant_node_ext")
    op.drop_table("plat_standard_node")
    op.drop_table("plat_node_baseline_version")
