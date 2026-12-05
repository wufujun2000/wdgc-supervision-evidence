"""平台标准节点库 API、权限、菜单双轨及批量定标回归测试（DEC-005 §五）。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import uuid
from pathlib import Path

import sqlalchemy as sa
from fastapi.testclient import TestClient
from test_tenant_platform_api import _login, _mk_user

from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.modules.platform.node_library.schema import StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService

pytest_plugins = ["test_tenant_platform_api"]

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_MENU_SEED_PATH = _BACKEND_DIR / "sql" / "sys_menu.json"
_MENU_MIGRATIONS = [
    _BACKEND_DIR / "app/alembic/versions/2026_11_22_1000_d4e5f6a7b8c9.py",
    _BACKEND_DIR / "app/alembic/versions/2026_12_05_2100_f2a3b4c5d6e7.py",
]


def _find_menu_ids(tree: list[dict], perms: set[str]) -> list[int]:
    ids: list[int] = []
    for node in tree:
        if node.get("permission") in perms:
            ids.append(int(node["id"]))
        ids.extend(_find_menu_ids(node.get("children") or [], perms))
    return ids


def _sample_rows() -> list[StandardNodeRowSchema]:
    return [
        StandardNodeRowSchema(
            node_code="A-1-1",
            volume=1,
            seq=1,
            category_code="01",
            stage_code="01",
            capture_mode="P",
            min_duty_role="SA",
            process_name="基坑开挖前核验",
        ),
        StandardNodeRowSchema(
            node_code="A-1-2",
            volume=1,
            seq=2,
            category_code="01",
            stage_code="02",
            capture_mode="V",
            min_duty_role="SP",
            process_name="基坑支护施工巡检",
        ),
        StandardNodeRowSchema(
            node_code="A-3-1",
            volume=3,
            seq=1,
            category_code="03",
            stage_code="03",
            capture_mode="V",
            min_duty_role=None,  # 刻意保留未标注，验证复制后仍保持 None
            process_name="起重机械验收复核",
        ),
    ]


class TestNodeLibraryAPI:
    def test_permissions_superadmin_sysadmin_and_forbidden_user(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        # 1. 未授权普通用户被 403 拒绝
        uid_plain, u_plain, p_plain = _mk_user(test_client, auth_headers)
        hdr_plain = _login(test_client, u_plain, p_plain)
        assert test_client.get("/platform/node-library/versions", headers=hdr_plain).status_code == 403

        # 2. 获授权 SYSADMIN（分配标准节点库菜单权限）可查询并创建草稿
        uid_sys, u_sys, p_sys = _mk_user(test_client, auth_headers)
        tree = test_client.get("/system/menu/tree", headers=auth_headers).json()["data"]
        needed_perms = {
            "module_platform:node_library:query",
            "module_platform:node_library:create",
            "module_platform:node_library:update",
            "module_platform:node_library:publish",
        }
        menu_ids = _find_menu_ids(tree, needed_perms)
        assert len(menu_ids) == 4
        role_resp = test_client.post(
            "/system/role/create",
            json={"name": f"节点库管理员-{uuid.uuid4().hex[:6]}", "code": f"NL_ADMIN_{uuid.uuid4().hex[:6]}"},
            headers=auth_headers,
        )
        assert role_resp.json()["success"] is True, role_resp.text
        role_id = role_resp.json()["data"]["id"]
        assert (
            test_client.put(
                "/system/role/permission",
                json={"role_ids": [role_id], "menu_ids": menu_ids, "data_scope": 3},
                headers=auth_headers,
            ).json()["success"]
            is True
        )
        assert (
            test_client.put(
                f"/system/user/update/{uid_sys}",
                json={"role_ids": [role_id]},
                headers=auth_headers,
            ).json()["success"]
            is True
        )
        hdr_sys = _login(test_client, u_sys, p_sys)
        assert test_client.get("/platform/node-library/versions", headers=hdr_sys).status_code == 200
        created = test_client.post(
            "/platform/node-library/versions",
            json={"version_code": f"sys-{uuid.uuid4().hex[:6]}", "name": "SYSADMIN建草稿"},
            headers=hdr_sys,
        )
        assert created.status_code == 201, created.text

    def test_clone_published_and_batch_update_duty_role_flow(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        v1_code = f"v09-test-{uuid.uuid4().hex[:6]}"
        r_v1 = test_client.post(
            "/platform/node-library/versions",
            json={"version_code": v1_code, "name": "一期基线v1", "source_basis": "DEC-005"},
            headers=auth_headers,
        )
        assert r_v1.status_code == 201, r_v1.text
        v1_id = r_v1.json()["data"]["id"]

        # 导入节点（含 SA / SP / None），发布前复制应被 409 拒绝
        async def _import_v1() -> None:
            async with async_db_session() as db:
                await BaselineService(db).import_nodes(v1_id, _sample_rows())

        asyncio.run(_import_v1())

        clone_draft_err = test_client.post(
            f"/platform/node-library/versions/{v1_id}/clone",
            json={"version_code": f"fail-{uuid.uuid4().hex[:6]}", "name": "不应成功"},
            headers=auth_headers,
        )
        assert clone_draft_err.status_code == 409

        # 发布 v1
        pub_v1 = test_client.post(f"/platform/node-library/versions/{v1_id}/publish", headers=auth_headers)
        assert pub_v1.status_code == 200, pub_v1.text
        v1_data = pub_v1.json()["data"]
        assert v1_data["status"] == 1
        assert v1_data["current_node_count"] == 3
        assert v1_data["labeled_count"] == 2
        assert v1_data["unlabeled_count"] == 1

        # 已发布版本禁止批量修改 min_duty_role -> 409
        pub_batch_err = test_client.post(
            f"/platform/node-library/versions/{v1_id}/nodes/batch-duty-role",
            json={"node_codes": ["A-1-1"], "min_duty_role": "SZ"},
            headers=auth_headers,
        )
        assert pub_batch_err.status_code == 409

        # 复制已发布版本 v1 为新草稿 v2
        v2_code = f"v10-draft-{uuid.uuid4().hex[:6]}"
        r_v2 = test_client.post(
            f"/platform/node-library/versions/{v1_id}/clone",
            json={"version_code": v2_code, "name": "正式定标草稿"},
            headers=auth_headers,
        )
        assert r_v2.status_code == 201, r_v2.text
        v2_data = r_v2.json()["data"]
        v2_id = v2_data["id"]
        assert v2_data["status"] == 0
        assert v2_data["source_basis"] == "DEC-005"
        assert (v2_data["current_node_count"], v2_data["labeled_count"], v2_data["unlabeled_count"]) == (3, 2, 1)

        # 重复 version_code 复制 -> 409
        dup_clone = test_client.post(
            f"/platform/node-library/versions/{v1_id}/clone",
            json={"version_code": v2_code, "name": "重复编码"},
            headers=auth_headers,
        )
        assert dup_clone.status_code == 409

        # 按 UNLABELED 筛选新草稿节点，验证 None 原样保留（绝不兜底 SA）
        unlabeled_nodes = test_client.get(
            f"/platform/node-library/versions/{v2_id}/nodes",
            params={"min_duty_role": "UNLABELED"},
            headers=auth_headers,
        ).json()["data"]
        assert [n["node_code"] for n in unlabeled_nodes] == ["A-3-1"]
        assert unlabeled_nodes[0]["min_duty_role"] is None

        # 含不存在 node_code 的批量请求 -> 404 且原子不改写有效节点
        missing_batch = test_client.post(
            f"/platform/node-library/versions/{v2_id}/nodes/batch-duty-role",
            json={"node_codes": ["A-1-1", "A-9-999"], "min_duty_role": "SZ"},
            headers=auth_headers,
        )
        assert missing_batch.status_code == 404
        a11_after_fail = test_client.get(
            f"/platform/node-library/versions/{v2_id}/nodes",
            params={"keyword": "A-1-1"},
            headers=auth_headers,
        ).json()["data"]
        assert a11_after_fail[0]["min_duty_role"] == "SA"

        # 正常批量修改为 SZ
        batch_ok = test_client.post(
            f"/platform/node-library/versions/{v2_id}/nodes/batch-duty-role",
            json={"node_codes": ["A-1-2", "A-3-1"], "min_duty_role": "SZ"},
            headers=auth_headers,
        )
        assert batch_ok.status_code == 200, batch_ok.text
        assert batch_ok.json()["data"]["updated_count"] == 2

        # 单条清空回 None
        clear_one = test_client.patch(
            f"/platform/node-library/versions/{v2_id}/nodes/A-1-1/duty-role",
            json={"min_duty_role": None},
            headers=auth_headers,
        )
        assert clear_one.status_code == 200
        assert clear_one.json()["data"]["min_duty_role"] is None

        # 确认源已发布版本 v1 未受影响
        v1_nodes = test_client.get(
            f"/platform/node-library/versions/{v1_id}/nodes", headers=auth_headers
        ).json()["data"]
        assert {n["node_code"]: n["min_duty_role"] for n in v1_nodes} == {
            "A-1-1": "SA",
            "A-1-2": "SP",
            "A-3-1": None,
        }


class TestNodeLibraryMenuDualTrack:
    def test_menu_seed_and_migration_roundtrip(self, test_client: TestClient, auth_headers: dict, tmp_path: Path) -> None:
        # 1. 种子轨：空库 init_db 后「平台管理 / 标准节点库」可见
        tree = test_client.get("/system/menu/tree", headers=auth_headers).json()["data"]

        def find_route(nodes: list[dict], route_name: str) -> dict | None:
            for node in nodes:
                if node.get("route_name") == route_name:
                    return node
                found = find_route(node.get("children") or [], route_name)
                if found:
                    return found
            return None

        menu = find_route(tree, "PlatformNodeLibrary")
        assert menu is not None
        assert menu["component_path"] == "module_platform/node_library/index"
        assert menu["permission"] == "module_platform:node_library:query"
        assert {c["permission"] for c in menu.get("children") or []} == {
            "module_platform:node_library:create",
            "module_platform:node_library:update",
            "module_platform:node_library:publish",
        }

        # 2. 迁移轨：独立 SQLite 验证 f2a3b4c5d6e7 幂等 upgrade + 与 JSON 一致 + downgrade 精确清理
        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        migrations = []
        for idx, path in enumerate(_MENU_MIGRATIONS):
            spec = importlib.util.spec_from_file_location(f"nl_menu_mig_{idx}", path)
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            migrations.append(mod)

        seed = json.loads(_MENU_SEED_PATH.read_text(encoding="utf-8"))
        platform_dir = next(n for n in seed if n.get("route_name") == "Platform")
        seed_nl_menu = next(c for c in platform_dir["children"] if c["route_name"] == "PlatformNodeLibrary")

        engine = sa.create_engine(f"sqlite:///{tmp_path}/nl_menu_mig.db")
        try:
            MappedBase.metadata.create_all(engine)
            with engine.begin() as conn:
                ctx = MigrationContext.configure(conn)
                with Operations.context(ctx):
                    migrations[0].upgrade()
                    migrations[1].upgrade()
                    migrations[1].upgrade()  # 幂等
                row = conn.execute(
                    sa.text("SELECT * FROM sys_menu WHERE route_name='PlatformNodeLibrary'")
                ).mappings().one()
                for key in ("name", "type", "order", "route_path", "component_path", "permission", "title"):
                    assert row[key] == seed_nl_menu[key], key
                btns = conn.execute(
                    sa.text("SELECT permission FROM sys_menu WHERE permission LIKE 'module_platform:node_library:%' AND type=3")
                ).scalars().all()
                assert set(btns) == {
                    "module_platform:node_library:create",
                    "module_platform:node_library:update",
                    "module_platform:node_library:publish",
                }
                with Operations.context(ctx):
                    migrations[1].downgrade()
                    migrations[1].downgrade()
                assert (
                    conn.execute(
                        sa.text("SELECT COUNT(*) FROM sys_menu WHERE permission LIKE 'module_platform:node_library:%'")
                    ).scalar_one()
                    == 0
                )
        finally:
            engine.dispose()
