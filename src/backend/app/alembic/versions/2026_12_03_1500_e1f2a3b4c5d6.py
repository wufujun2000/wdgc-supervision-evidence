"""阶段二基线对齐迁移（D-01 工号/项目四态 + D-02 最低履职角色/项目实际节点台账，DEC-005）

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
Create Date: 2026-12-03 15:00:00

- biz_tenant_member：user_id 外键改 ON DELETE RESTRICT；emp_no 回填 EMP-{HEX8} 并收紧为
  NOT NULL + (tenant_id, emp_no) 唯一约束（SQLite 重建时先拆再重建 active_user_guard）。
- biz_project：新增 project_record_no、actual_start_date、actual_completion_date。
- plat_standard_node / biz_tenant_node_ext：新增 min_duty_role(SA/SP/SZ，可空手标)。
- 新增 biz_project_node 与 biz_project_node_review。
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1f2a3b4c5d6"
down_revision: str | None = "d0e1f2a3b4c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GUARD_EXPR = "CASE WHEN status = 0 AND is_deleted = FALSE THEN user_id ELSE NULL END"


def _mixin_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False, comment="主键ID"),
        sa.Column("uuid", sa.String(length=64), nullable=False, comment="UUID全局唯一标识"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, comment="是否已删除(0:未删除 1:已删除)"),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=False, comment="创建时间"),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=False, comment="更新时间"),
        sa.Column("deleted_time", sa.DateTime(timezone=True), nullable=True, comment="删除时间"),
    ]


def _user_audit_columns() -> list[sa.Column]:
    return [
        sa.Column("created_id", sa.Integer(), nullable=True, comment="创建人ID"),
        sa.Column("updated_id", sa.Integer(), nullable=True, comment="更新人ID"),
        sa.Column("deleted_id", sa.Integer(), nullable=True, comment="删除人ID"),
    ]


def _base_indexes(table: str) -> None:
    with op.batch_alter_table(table, schema=None) as batch_op:
        batch_op.create_index(batch_op.f(f"ix_{table}_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_uuid"), ["uuid"], unique=True)
        batch_op.create_index(batch_op.f(f"ix_{table}_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_created_time"), ["created_time"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_tenant_id"), ["tenant_id"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_created_id"), ["created_id"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_updated_id"), ["updated_id"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_deleted_id"), ["deleted_id"], unique=False)


def _backfill_emp_no(bind: sa.Connection) -> None:
    """回填历史空工号为 EMP-XXXXXXXX，并检测同租户下显式工号重号。"""
    rows = bind.execute(
        sa.text("SELECT id, tenant_id, emp_no FROM biz_tenant_member ORDER BY id")
    ).mappings().all()

    seen_by_tenant: dict[int, set[str]] = {}
    duplicates: list[tuple[int, str]] = []
    missing_rows: list[tuple[int, int]] = []

    for row in rows:
        tid = int(row["tenant_id"])
        seen = seen_by_tenant.setdefault(tid, set())
        raw = row["emp_no"]
        trimmed = raw.strip() if isinstance(raw, str) else ""
        if not trimmed:
            missing_rows.append((int(row["id"]), tid))
            continue
        if trimmed != raw:
            bind.execute(
                sa.text("UPDATE biz_tenant_member SET emp_no = :emp_no WHERE id = :id"),
                {"emp_no": trimmed, "id": row["id"]},
            )
        if trimmed in seen:
            duplicates.append((tid, trimmed))
        else:
            seen.add(trimmed)

    if duplicates:
        sample = ", ".join(f"(tenant_id={t}, emp_no={e})" for t, e in duplicates[:10])
        raise RuntimeError(f"biz_tenant_member 存在同企业重复工号，拒绝加唯一约束: {sample}")

    for member_id, tid in missing_rows:
        seen = seen_by_tenant.setdefault(tid, set())
        while True:
            candidate = f"EMP-{uuid.uuid4().hex[:8].upper()}"
            if candidate not in seen:
                seen.add(candidate)
                break
        bind.execute(
            sa.text("UPDATE biz_tenant_member SET emp_no = :emp_no WHERE id = :id"),
            {"emp_no": candidate, "id": member_id},
        )


def _create_project_node_tables() -> None:
    op.create_table(
        "biz_project_node",
        sa.Column(
            "tenant_id",
            sa.Integer(),
            nullable=False,
            comment="所属监理企业租户ID",
        ),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column(
            "node_source",
            sa.String(length=16),
            nullable=False,
            comment="节点来源(baseline:平台基线 ext:租户扩展)",
        ),
        sa.Column("standard_node_id", sa.Integer(), nullable=True, comment="来源标准节点ID"),
        sa.Column("tenant_node_ext_id", sa.Integer(), nullable=True, comment="来源租户扩展节点ID"),
        sa.Column("baseline_version_id", sa.Integer(), nullable=True, comment="创建时项目锁定基线版本ID"),
        sa.Column("node_code", sa.String(length=16), nullable=False, comment="节点编号快照(A-册-序或A-册-E序)"),
        sa.Column("category_code", sa.String(length=2), nullable=False, comment="危大类编码(01~11)"),
        sa.Column("stage_code", sa.String(length=2), nullable=False, comment="施工阶段编码(01/02/03)"),
        sa.Column("capture_mode", sa.String(length=1), nullable=False, comment="采集形态快照(V/P)"),
        sa.Column("min_duty_role", sa.String(length=2), nullable=False, comment="最低履职角色快照(SA/SP/SZ)"),
        sa.Column("process_name", sa.String(length=255), nullable=False, comment="工序/节点名称快照"),
        sa.Column("site_part", sa.String(length=128), nullable=False, comment="工点/部位(同一节点按工点部位可多次添加)"),
        sa.Column(
            "node_status",
            sa.String(length=24),
            nullable=False,
            comment="节点四态(pending/closed_normal/pending_rectify/closed_rectified)",
        ),
        sa.Column("has_defect", sa.Boolean(), nullable=False, comment="是否存在问题需整改"),
        sa.Column("rectify_deadline", sa.DateTime(timezone=True), nullable=True, comment="整改期限"),
        sa.Column("submitted_by_user_id", sa.Integer(), nullable=True, comment="首次提交人用户ID"),
        sa.Column("submitted_role", sa.String(length=2), nullable=True, comment="提交时项目角色(SA/SP/SZ)"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True, comment="首次提交时间"),
        sa.Column("submit_note", sa.Text(), nullable=True, comment="采集提交说明"),
        sa.Column("rectified_by_user_id", sa.Integer(), nullable=True, comment="整改闭合人用户ID"),
        sa.Column("rectified_role", sa.String(length=2), nullable=True, comment="整改闭合时项目角色"),
        sa.Column("rectified_at", sa.DateTime(timezone=True), nullable=True, comment="整改闭合时间"),
        sa.Column("rectify_note", sa.Text(), nullable=True, comment="整改闭合说明"),
        sa.Column("description", sa.Text(), nullable=True, comment="备注"),
        sa.Column("lock_version", sa.Integer(), nullable=False, comment="乐观锁版本号"),
        *_mixin_columns(),
        *_user_audit_columns(),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["plat_enterprise.id"],
            name="fk_biz_project_node_tenant_id_plat_enterprise",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["biz_project.id"],
            name="fk_biz_project_node_project_id_biz_project",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["standard_node_id"],
            ["plat_standard_node.id"],
            name="fk_biz_project_node_standard_node_id_plat_standard_node",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_node_ext_id"],
            ["biz_tenant_node_ext.id"],
            name="fk_biz_project_node_tenant_node_ext_id_biz_tenant_node_ext",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["baseline_version_id"],
            ["plat_node_baseline_version.id"],
            name=op.f("fk_biz_project_node_baseline_version_id_plat_node_baseline_version"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_biz_project_node"),
        comment="项目实际节点台账表",
    )
    _base_indexes("biz_project_node")
    with op.batch_alter_table("biz_project_node", schema=None) as batch_op:
        batch_op.create_index("ix_biz_project_node_project_id", ["project_id"], unique=False)
        batch_op.create_index("ix_biz_project_node_project_status", ["project_id", "node_status"], unique=False)
        batch_op.create_index("ix_biz_project_node_project_hazard", ["project_id", "category_code"], unique=False)
        batch_op.create_index("ix_biz_project_node_tenant_deleted", ["tenant_id", "is_deleted"], unique=False)

    op.create_table(
        "biz_project_node_review",
        sa.Column(
            "tenant_id",
            sa.Integer(),
            nullable=False,
            comment="所属监理企业租户ID",
        ),
        sa.Column("project_id", sa.Integer(), nullable=False, comment="项目ID"),
        sa.Column("project_node_id", sa.Integer(), nullable=False, comment="项目实际节点ID"),
        sa.Column("reviewer_user_id", sa.Integer(), nullable=False, comment="批注人用户ID(须为项目总监SZ)"),
        sa.Column("reviewer_role", sa.String(length=2), nullable=False, comment="批注时项目角色(SZ)"),
        sa.Column("review_type", sa.String(length=24), nullable=False, comment="批注类型(annotation:审查批注)"),
        sa.Column("content", sa.Text(), nullable=False, comment="总监审查批注正文"),
        sa.Column(
            "project_status_at_review",
            sa.Integer(),
            nullable=False,
            comment="批注时项目状态快照(0:在监 1:已停工 2:筹备中 3:已竣工)",
        ),
        *_mixin_columns(),
        *_user_audit_columns(),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["plat_enterprise.id"],
            name="fk_biz_project_node_review_tenant_id_plat_enterprise",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["biz_project.id"],
            name="fk_biz_project_node_review_project_id_biz_project",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_node_id"],
            ["biz_project_node.id"],
            name="fk_biz_project_node_review_project_node_id_biz_project_node",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_biz_project_node_review"),
        comment="项目节点总监审查批注表",
    )
    _base_indexes("biz_project_node_review")
    with op.batch_alter_table("biz_project_node_review", schema=None) as batch_op:
        batch_op.create_index("ix_biz_project_node_review_project_id", ["project_id"], unique=False)
        batch_op.create_index("ix_biz_project_node_review_project_node_id", ["project_node_id"], unique=False)
        batch_op.create_index("ix_biz_project_node_review_node_created", ["project_node_id", "created_time"], unique=False)
        batch_op.create_index("ix_biz_project_node_review_project", ["project_id", "created_time"], unique=False)


def upgrade() -> None:
    bind = op.get_bind()

    # 1. biz_tenant_member：回填工号并收紧 FK + NOT NULL + (tenant_id, emp_no) 唯一约束
    _backfill_emp_no(bind)
    if bind.dialect.name == "sqlite":
        # SQLite batch 表重建遇到 Computed 生成列会失败，须先拆后建 active_user_guard
        with op.batch_alter_table("biz_tenant_member", schema=None) as batch_op:
            batch_op.drop_constraint("uq_biz_tenant_member_active_user_guard", type_="unique")
            batch_op.drop_column("active_user_guard")

        with op.batch_alter_table("biz_tenant_member", schema=None) as batch_op:
            batch_op.drop_constraint("fk_biz_tenant_member_user_id_sys_user", type_="foreignkey")
            batch_op.create_foreign_key(
                "fk_biz_tenant_member_user_id_sys_user",
                "sys_user",
                ["user_id"],
                ["id"],
                ondelete="RESTRICT",
            )
            batch_op.alter_column(
                "emp_no",
                existing_type=sa.String(length=32),
                nullable=False,
                comment="企业内工号(系统自动生成，唯一不可手改)",
            )
            batch_op.create_unique_constraint("uq_biz_tenant_member_tenant_emp_no", ["tenant_id", "emp_no"])
            batch_op.add_column(
                sa.Column(
                    "active_user_guard",
                    sa.Integer(),
                    sa.Computed(_GUARD_EXPR),
                    nullable=True,
                    comment="在职单企业唯一守卫(生成列，禁止手写)",
                )
            )
            batch_op.create_unique_constraint("uq_biz_tenant_member_active_user_guard", ["active_user_guard"])
    else:
        op.drop_constraint("fk_biz_tenant_member_user_id_sys_user", "biz_tenant_member", type_="foreignkey")
        op.create_foreign_key(
            "fk_biz_tenant_member_user_id_sys_user",
            "biz_tenant_member",
            "sys_user",
            ["user_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.alter_column(
            "biz_tenant_member",
            "emp_no",
            existing_type=sa.String(length=32),
            nullable=False,
            comment="企业内工号(系统自动生成，唯一不可手改)",
        )
        op.create_unique_constraint("uq_biz_tenant_member_tenant_emp_no", "biz_tenant_member", ["tenant_id", "emp_no"])

    # 2. biz_project：备案号与实开/实竣日期（四态状态沿用整数 status 列）
    with op.batch_alter_table("biz_project", schema=None) as batch_op:
        batch_op.add_column(sa.Column("project_record_no", sa.String(length=64), nullable=True, comment="施工/工程备案号"))
        batch_op.add_column(sa.Column("actual_start_date", sa.Date(), nullable=True, comment="实际开工日期"))
        batch_op.add_column(sa.Column("actual_completion_date", sa.Date(), nullable=True, comment="实际竣工日期"))

    # 3. 节点库与租户扩展节点：新增 min_duty_role（后台/租户手标，系统不推导）
    with op.batch_alter_table("plat_standard_node", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "min_duty_role",
                sa.String(length=2),
                nullable=True,
                comment="最低履职角色(SA/SP/SZ，后台手标，系统不推导)",
            )
        )

    with op.batch_alter_table("biz_tenant_node_ext", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "min_duty_role",
                sa.String(length=2),
                nullable=True,
                comment="最低履职角色(SA/SP/SZ，租户手标，系统不推导)",
            )
        )

    # 4. 新表：项目实际节点台账与总监审查批注
    _create_project_node_tables()


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_table("biz_project_node_review")
    op.drop_table("biz_project_node")

    with op.batch_alter_table("biz_tenant_node_ext", schema=None) as batch_op:
        batch_op.drop_column("min_duty_role")

    with op.batch_alter_table("plat_standard_node", schema=None) as batch_op:
        batch_op.drop_column("min_duty_role")

    with op.batch_alter_table("biz_project", schema=None) as batch_op:
        batch_op.drop_column("actual_completion_date")
        batch_op.drop_column("actual_start_date")
        batch_op.drop_column("project_record_no")

    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("biz_tenant_member", schema=None) as batch_op:
            batch_op.drop_constraint("uq_biz_tenant_member_active_user_guard", type_="unique")
            batch_op.drop_column("active_user_guard")

        with op.batch_alter_table("biz_tenant_member", schema=None) as batch_op:
            batch_op.drop_constraint("uq_biz_tenant_member_tenant_emp_no", type_="unique")
            batch_op.drop_constraint("fk_biz_tenant_member_user_id_sys_user", type_="foreignkey")
            batch_op.create_foreign_key(
                "fk_biz_tenant_member_user_id_sys_user",
                "sys_user",
                ["user_id"],
                ["id"],
                ondelete="CASCADE",
            )
            batch_op.alter_column(
                "emp_no",
                existing_type=sa.String(length=32),
                nullable=True,
                comment="企业内工号",
            )
            batch_op.add_column(
                sa.Column(
                    "active_user_guard",
                    sa.Integer(),
                    sa.Computed(_GUARD_EXPR),
                    nullable=True,
                    comment="在职单企业唯一守卫(生成列，禁止手写)",
                )
            )
            batch_op.create_unique_constraint("uq_biz_tenant_member_active_user_guard", ["active_user_guard"])
    else:
        op.drop_constraint("uq_biz_tenant_member_tenant_emp_no", "biz_tenant_member", type_="unique")
        op.drop_constraint("fk_biz_tenant_member_user_id_sys_user", "biz_tenant_member", type_="foreignkey")
        op.create_foreign_key(
            "fk_biz_tenant_member_user_id_sys_user",
            "biz_tenant_member",
            "sys_user",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.alter_column(
            "biz_tenant_member",
            "emp_no",
            existing_type=sa.String(length=32),
            nullable=True,
            comment="企业内工号",
        )
