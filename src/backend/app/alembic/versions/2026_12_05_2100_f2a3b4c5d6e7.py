"""平台标准节点库菜单数据迁移（DEC-005 §五）

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-05 21:00:00

与 sql/sys_menu.json 种子一致（双轨）：在「平台管理」下追加「标准节点库」菜单与 3 个按钮权限。
仅同 permission/route_name＋确定性 UUID 的本迁移行允许幂等跳过/精确回滚；同键其他 UUID 显式冲突。
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "f2a3b4c5d6e7"
down_revision: str | None = "e1f2a3b4c5d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MENU = sa.table(
    "sys_menu",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
    sa.column("type", sa.Integer),
    sa.column("order", sa.Integer),
    sa.column("permission", sa.String),
    sa.column("icon", sa.String),
    sa.column("route_name", sa.String),
    sa.column("route_path", sa.String),
    sa.column("component_path", sa.String),
    sa.column("redirect", sa.String),
    sa.column("title", sa.String),
    sa.column("description", sa.Text),
    sa.column("parent_id", sa.Integer),
    sa.column("hidden", sa.Boolean),
    sa.column("keep_alive", sa.Boolean),
    sa.column("always_show", sa.Boolean),
    sa.column("affix", sa.Boolean),
    sa.column("is_iframe", sa.Boolean),
    sa.column("is_hide_tab", sa.Boolean),
    sa.column("show_badge", sa.Boolean),
    sa.column("status", sa.Integer),
    sa.column("scope", sa.String),
    sa.column("uuid", sa.String),
    sa.column("is_deleted", sa.Boolean),
    sa.column("created_time", sa.DateTime),
    sa.column("updated_time", sa.DateTime),
)

_MENU_ROUTE_NAME = "PlatformNodeLibrary"
_MENU_PERMISSION = "module_platform:node_library:query"
_BUTTONS: list[tuple[str, str, str]] = [
    ("新增/复制基线", "module_platform:node_library:create", "新增或复制标准节点基线草稿权限"),
    ("标注节点角色", "module_platform:node_library:update", "单条或批量标注 min_duty_role 权限"),
    ("发布基线", "module_platform:node_library:publish", "发布标准节点基线版本权限"),
]
_NOW = datetime(2026, 12, 5, tzinfo=UTC)


def _uuid(key: str) -> str:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"wdgc:sys_menu:{key}").hex


def _base_values() -> dict:
    return {
        "hidden": False,
        "keep_alive": True,
        "always_show": False,
        "affix": False,
        "is_iframe": False,
        "is_hide_tab": False,
        "show_badge": False,
        "status": 0,
        "scope": "web",
        "is_deleted": False,
        "created_time": _NOW,
        "updated_time": _NOW,
    }


def upgrade() -> None:
    bind = op.get_bind()
    platform_dir_id = bind.execute(sa.select(_MENU.c.id).where(_MENU.c.route_name == "Platform")).scalar_one()

    menu_uuid = _uuid(_MENU_ROUTE_NAME)
    existing_menus = (
        bind.execute(sa.select(_MENU.c.id, _MENU.c.uuid).where(_MENU.c.route_name == _MENU_ROUTE_NAME))
        .mappings()
        .all()
    )
    menu_conflicts = [row for row in existing_menus if row["uuid"] != menu_uuid]
    if menu_conflicts:
        conflict_ids = ", ".join(str(row["id"]) for row in menu_conflicts)
        raise RuntimeError(
            f"菜单 {_MENU_ROUTE_NAME} 已被其他 UUID 占用（sys_menu.id={conflict_ids}），本迁移要求 UUID={menu_uuid}。"
        )
    if not existing_menus:
        bind.execute(
            _MENU.insert().values(
                **_base_values(),
                name="标准节点库",
                type=2,
                order=2,
                icon="ri:node-tree",
                permission=_MENU_PERMISSION,
                route_name=_MENU_ROUTE_NAME,
                route_path="node-library",
                component_path="module_platform/node_library/index",
                redirect=None,
                title="标准节点库",
                description="平台标准节点库基线管理（DEC-005 §五）",
                parent_id=platform_dir_id,
                uuid=menu_uuid,
            )
        )

    menu_id = bind.execute(sa.select(_MENU.c.id).where(_MENU.c.route_name == _MENU_ROUTE_NAME)).scalar_one()

    for order, (name, permission, description) in enumerate(_BUTTONS, start=1):
        expected_uuid = _uuid(permission)
        existing_rows = (
            bind.execute(sa.select(_MENU.c.id, _MENU.c.uuid).where(_MENU.c.permission == permission))
            .mappings()
            .all()
        )
        conflicts = [row for row in existing_rows if row["uuid"] != expected_uuid]
        if conflicts:
            conflict_ids = ", ".join(str(row["id"]) for row in conflicts)
            raise RuntimeError(
                f"菜单权限 {permission} 已被其他 UUID 占用（sys_menu.id={conflict_ids}），"
                f"本迁移要求 UUID={expected_uuid}。请人工协调权限标识后重试。"
            )
        if existing_rows:
            continue
        bind.execute(
            _MENU.insert().values(
                **_base_values(),
                name=name,
                type=3,
                order=order,
                icon=None,
                permission=permission,
                route_name=None,
                route_path=None,
                component_path=None,
                redirect=None,
                title=name,
                description=description,
                parent_id=menu_id,
                uuid=expected_uuid,
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    for _, permission, _ in _BUTTONS:
        bind.execute(
            _MENU.delete().where(
                sa.and_(_MENU.c.permission == permission, _MENU.c.uuid == _uuid(permission))
            )
        )
    bind.execute(
        _MENU.delete().where(
            sa.and_(_MENU.c.route_name == _MENU_ROUTE_NAME, _MENU.c.uuid == _uuid(_MENU_ROUTE_NAME))
        )
    )
