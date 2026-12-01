"""第一段身份闭环（DEC-002 / 评审 T-01~T-04、T-08）

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-01 10:00:00

- sys_user：+pwd_must_change（初始密码/受控重置后首次强改密）；规范化手机号全平台唯一
  （先 TRIM/空串归一，再对存量冲突显式报错拒绝盲目加约束）
- biz_tenant_member：+active_user_guard 生成列＋唯一约束（在职单企业数据库兜底；
  存量「同账号多企业同时在职」显式报错，须先人工停用）
- biz_project_member：解除 (project_id, member_id) 唯一约束（卸任历史行保留快照、
  复职再任命需多行），改普通复合索引；存量「同项目多人在任 SZ」显式报错
- 新增 sys_user_wx_binding（user_id ↔ openid 双向唯一）与 plat_identity_audit（身份事件审计）

全部 DDL 与模型 metadata 严格一致（test_migrations 零漂移守卫）；SQLite 经 batch 重建、
MySQL/PG 经原生 ALTER，生成列表达式三方言兼容（FALSE 字面量均可用）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: str | None = "f6a7b8c9d0e1"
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


def _std_indexes(table: str) -> None:
    with op.batch_alter_table(table, schema=None) as batch_op:
        batch_op.create_index(batch_op.f(f"ix_{table}_id"), ["id"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_uuid"), ["uuid"], unique=True)
        batch_op.create_index(batch_op.f(f"ix_{table}_is_deleted"), ["is_deleted"], unique=False)
        batch_op.create_index(batch_op.f(f"ix_{table}_created_time"), ["created_time"], unique=False)


def _normalize_and_check_mobiles(bind: sa.Connection) -> None:
    """规范化存量手机号（TRIM、空串归 NULL），再对冲突显式报错（拒绝盲目加约束）。"""
    bind.execute(sa.text("UPDATE sys_user SET mobile = TRIM(mobile) WHERE mobile IS NOT NULL"))
    bind.execute(sa.text("UPDATE sys_user SET mobile = NULL WHERE mobile IS NOT NULL AND mobile = ''"))
    duplicates = bind.execute(
        sa.text(
            "SELECT mobile, COUNT(*) AS cnt FROM sys_user"
            " WHERE mobile IS NOT NULL"
            " GROUP BY mobile HAVING COUNT(*) > 1 ORDER BY mobile"
        )
    ).mappings().all()
    if duplicates:
        detail = ", ".join(f"{row['mobile']}×{row['cnt']}" for row in duplicates)
        raise RuntimeError(
            f"sys_user 存在重复手机号（{detail}），无法满足全平台唯一约束。"
            "请先人工核对并将多余账号手机号清空或改号后重跑迁移；迁移不会擅自改写账号归属。"
        )


def _check_multi_active_members(bind: sa.Connection) -> None:
    conflicts = bind.execute(
        sa.text(
            "SELECT user_id, COUNT(*) AS cnt FROM biz_tenant_member"
            " WHERE status = 0 AND is_deleted = FALSE"
            " GROUP BY user_id HAVING COUNT(*) > 1 ORDER BY user_id"
        )
    ).mappings().all()
    if conflicts:
        detail = ", ".join(f"user_id={row['user_id']}×{row['cnt']}" for row in conflicts)
        raise RuntimeError(
            f"biz_tenant_member 存在同一账号在多家企业在职（{detail}），违反 DEC-002 在职单企业唯一。"
            "请先由原企业停用多余成员关系（或按冻结释放流程处理）后重跑迁移。"
        )


def _check_duplicate_active_sz(bind: sa.Connection) -> None:
    conflicts = bind.execute(
        sa.text(
            "SELECT project_id, COUNT(*) AS cnt FROM biz_project_member"
            " WHERE role_code = 'SZ' AND status = 0 AND is_deleted = FALSE"
            " GROUP BY project_id HAVING COUNT(*) > 1 ORDER BY project_id"
        )
    ).mappings().all()
    if conflicts:
        detail = ", ".join(f"project_id={row['project_id']}×{row['cnt']}" for row in conflicts)
        raise RuntimeError(
            f"biz_project_member 存在同项目多名在任总监（{detail}），违反 T-08 总监唯一责任制。"
            "请先人工卸任多余总监任命后重跑迁移。"
        )


def _create_wx_binding() -> None:
    op.create_table(
        "sys_user_wx_binding",
        sa.Column("user_id", sa.Integer(), nullable=False, comment="登录账号ID"),
        sa.Column("openid", sa.String(length=64), nullable=False, comment="微信小程序 openid"),
        sa.Column("unionid", sa.String(length=64), nullable=True, comment="微信 unionid(可空)"),
        *_mixin_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sys_user_wx_binding")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["sys_user.id"], name=op.f("fk_sys_user_wx_binding_user_id_sys_user"), ondelete="CASCADE"
        ),
        sa.UniqueConstraint("user_id", name="uq_sys_user_wx_binding_user"),
        sa.UniqueConstraint("openid", name="uq_sys_user_wx_binding_openid"),
        comment="微信openid账号绑定表",
    )
    _std_indexes("sys_user_wx_binding")


def _create_identity_audit() -> None:
    op.create_table(
        "plat_identity_audit",
        sa.Column("event_type", sa.String(length=32), nullable=False, comment="事件类型"),
        sa.Column("source", sa.String(length=16), nullable=False, comment="发起来源(platform:平台 tenant:租户)"),
        sa.Column("operator_user_id", sa.Integer(), nullable=True, comment="操作人账号ID"),
        sa.Column("tenant_id", sa.Integer(), nullable=True, comment="目标租户ID(账号级事件为空)"),
        sa.Column("member_id", sa.Integer(), nullable=True, comment="目标租户成员ID"),
        sa.Column("user_id", sa.Integer(), nullable=True, comment="目标登录账号ID"),
        sa.Column("reason", sa.Text(), nullable=True, comment="操作原因(平台高危操作必填)"),
        sa.Column("result", sa.String(length=16), nullable=False, comment="结果(success/failed)"),
        sa.Column("detail", sa.Text(), nullable=True, comment="结构化上下文(JSON，禁止秘密)"),
        *_mixin_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plat_identity_audit")),
        comment="身份事件审计表",
    )
    _std_indexes("plat_identity_audit")
    with op.batch_alter_table("plat_identity_audit", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_plat_identity_audit_event_type"), ["event_type"], unique=False)
        batch_op.create_index(batch_op.f("ix_plat_identity_audit_operator_user_id"), ["operator_user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_plat_identity_audit_tenant_id"), ["tenant_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_plat_identity_audit_user_id"), ["user_id"], unique=False)


def upgrade() -> None:
    bind = op.get_bind()

    # 1. 数据守卫：先规范化/校验，冲突显式报错而非盲目加约束
    _normalize_and_check_mobiles(bind)
    _check_multi_active_members(bind)
    _check_duplicate_active_sz(bind)

    # 2. sys_user：首次强改密标记＋手机号全平台唯一
    with op.batch_alter_table("sys_user", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "pwd_must_change",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
                comment="下次登录必须修改密码(初始密码/受控重置后置位)",
            )
        )
        batch_op.create_unique_constraint("uq_sys_user_mobile", ["mobile"])

    # 3. biz_tenant_member：在职单企业唯一守卫（生成列＋唯一约束）
    with op.batch_alter_table("biz_tenant_member", schema=None) as batch_op:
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

    # 4. biz_project_member：解除 (project_id, member_id) 唯一（历史卸任行保留），改复合索引
    with op.batch_alter_table("biz_project_member", schema=None) as batch_op:
        batch_op.drop_constraint("uq_biz_project_member_project_member", type_="unique")
        batch_op.create_index("ix_biz_project_member_project_member", ["project_id", "member_id"], unique=False)

    # 5. 新表：微信绑定（双向唯一）＋身份事件审计
    _create_wx_binding()
    _create_identity_audit()


def downgrade() -> None:
    bind = op.get_bind()

    op.drop_table("plat_identity_audit")
    op.drop_table("sys_user_wx_binding")

    # 恢复 (project_id, member_id) 唯一：同一对多行时保留在任优先、其余按 id 最大者，
    # 多余历史行物理清除（downgrade 有损，已在文档注明）。
    duplicates = bind.execute(
        sa.text(
            "SELECT project_id, member_id FROM biz_project_member"
            " WHERE is_deleted = FALSE GROUP BY project_id, member_id HAVING COUNT(*) > 1"
        )
    ).mappings().all()
    for row in duplicates:
        keep = bind.execute(
            sa.text(
                "SELECT id FROM biz_project_member WHERE project_id = :pid AND member_id = :mid AND is_deleted = FALSE"
                " ORDER BY status ASC, id DESC LIMIT 1"
            ),
            {"pid": row["project_id"], "mid": row["member_id"]},
        ).scalar_one()
        bind.execute(
            sa.text("DELETE FROM biz_project_member WHERE project_id = :pid AND member_id = :mid AND id != :keep"),
            {"pid": row["project_id"], "mid": row["member_id"], "keep": keep},
        )
    with op.batch_alter_table("biz_project_member", schema=None) as batch_op:
        batch_op.drop_index("ix_biz_project_member_project_member")
        batch_op.create_unique_constraint("uq_biz_project_member_project_member", ["project_id", "member_id"])

    with op.batch_alter_table("biz_tenant_member", schema=None) as batch_op:
        batch_op.drop_constraint("uq_biz_tenant_member_active_user_guard", type_="unique")
        batch_op.drop_column("active_user_guard")

    with op.batch_alter_table("sys_user", schema=None) as batch_op:
        batch_op.drop_constraint("uq_sys_user_mobile", type_="unique")
        batch_op.drop_column("pwd_must_change")
