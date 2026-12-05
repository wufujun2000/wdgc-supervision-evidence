"""测试库临时基线初始化脚本（scripts/seed_test_baseline_v09.py）回归测试（DEC-005 §五）。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from test_tenant_platform_api import _login, _mk_user, _provision

from app.common import error_codes
from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService, load_standard_nodes_json
from app.modules.tenant.node_ext.service import ProjectBaselineLockService

pytest_plugins = ["test_tenant_platform_api"]

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "seed_test_baseline_v09.py"
NODES_JSON = REPO_ROOT / "docs" / "04-baseline-data" / "standard_nodes_215_v20261130.json"


def _load_seed_module():
    if "seed_test_baseline_v09" in sys.modules:
        return sys.modules["seed_test_baseline_v09"]
    spec = importlib.util.spec_from_file_location("seed_test_baseline_v09", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["seed_test_baseline_v09"] = mod
    spec.loader.exec_module(mod)
    return mod


seed_mod = _load_seed_module()


class TestSeedTestBaselineGuards:
    def test_load_standard_nodes_json_never_defaults_min_duty_role(self) -> None:
        rows = load_standard_nodes_json(NODES_JSON)
        assert len(rows) == 215
        assert all(row.min_duty_role is None for row in rows)

    def test_fail_closed_guards_reject_prod_and_missing_confirm(self) -> None:
        with pytest.raises(seed_mod.SeedError, match="仅支持 dev"):
            seed_mod.ensure_seed_invocation("prod", version_code="v0.9-test-sa", execute=False, confirm=None)

        with pytest.raises(seed_mod.SeedError, match="必须同时传入 --confirm wdgc_supervision_test"):
            seed_mod.ensure_seed_invocation("dev", version_code="v0.9-test-sa", execute=True, confirm=None)

        with pytest.raises(seed_mod.SeedError, match="必须同时传入 --confirm wdgc_supervision_test"):
            seed_mod.ensure_seed_invocation(
                "dev", version_code="v0.9-test-sa", execute=True, confirm="wdgc_supervision"
            )

        with pytest.raises(seed_mod.SeedError, match="必须包含 'test'"):
            seed_mod.ensure_seed_invocation(
                "dev", version_code="v1.0-prod", execute=True, confirm="wdgc_supervision_test"
            )

        with pytest.raises(seed_mod.SeedError, match="仅支持 MySQL"):
            seed_mod.ensure_seed_allowed(
                "dev",
                "wdgc_supervision_test",
                "sqlite",
                version_code="v0.9-test-sa",
                execute=True,
                confirm="wdgc_supervision_test",
            )

        with pytest.raises(seed_mod.SeedError, match="目标库必须为 'wdgc_supervision_test'"):
            seed_mod.ensure_seed_allowed(
                "dev",
                "wdgc_supervision",
                "mysql",
                version_code="v0.9-test-sa",
                execute=True,
                confirm="wdgc_supervision_test",
            )

    def test_dry_run_cli_returns_215_plan_without_db(self, capsys: pytest.CaptureFixture[str]) -> None:
        rc = seed_mod.main(["--env", "dev"])
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["status"] == "dry_run"
        assert payload["read_only"] is True
        assert payload["planned_node_count"] == 215
        assert payload["v_count"] == 14
        assert payload["p_count"] == 201
        assert payload["explicit_min_duty_role"] == "SA"

    def test_seed_sqlite_writes_215_sa_nodes_and_is_idempotent(self, tmp_path: Path) -> None:
        engine = sa.create_engine(f"sqlite:///{tmp_path}/seed_v09.db")
        try:
            MappedBase.metadata.create_all(
                engine,
                tables=[PlatNodeBaselineVersionModel.__table__, PlatStandardNodeModel.__table__],
            )
            rows = seed_mod.load_validated_rows(NODES_JSON)
            res1 = seed_mod.seed_test_baseline_sync(engine, rows, expected_database=None)
            assert res1["status"] == "created"
            assert (res1["node_count"], res1["v_count"], res1["p_count"]) == (215, 14, 201)

            with engine.connect() as conn:
                ver_row = conn.execute(
                    sa.text("SELECT version_code, status, node_count FROM plat_node_baseline_version")
                ).mappings().one()
                assert ver_row["version_code"] == "v0.9-test-sa"
                assert ver_row["status"] == 1
                assert ver_row["node_count"] == 215
                roles = conn.execute(
                    sa.text("SELECT DISTINCT min_duty_role FROM plat_standard_node WHERE version_id = :vid"),
                    {"vid": res1["version_id"]},
                ).scalars().all()
                assert roles == ["SA"]

            res2 = seed_mod.seed_test_baseline_sync(engine, rows, expected_database=None)
            assert res2["status"] == "already_exists"
            assert res2["version_id"] == res1["version_id"]
        finally:
            engine.dispose()

    def test_v09_test_sa_unlocks_sa_while_strict_gate_remains(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        """DEC-005 §五：v0.9-test-sa 解锁 SA 联调，但未标注仍 409、SP/SZ 样本仍 403。"""
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)
        uid_sa, u_sa, p_sa = _mk_user(test_client, auth_headers)
        m_sa = test_client.post("/tenant/members", json={"user_id": uid_sa}, headers=hdr_o).json()["data"]
        prj = test_client.post("/tenant/projects", json={"name": "v0.9联调项目", "status": 0}, headers=hdr_o).json()["data"]
        pid = prj["id"]
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/members", json={"member_id": m_sa["id"], "role_code": "SA"}, headers=hdr_o
            ).status_code
            < 300
        )
        hdr_sa = _login(test_client, u_sa, p_sa)

        v09_code = f"v0.9-test-sa-{uuid.uuid4().hex[:6]}"

        async def _seed_and_lock() -> dict[str, int]:
            rows = load_standard_nodes_json(NODES_JSON)
            sa_rows = [row.model_copy(update={"min_duty_role": "SA"}) for row in rows]
            async with async_db_session() as db:
                svc = BaselineService(db)
                v09 = await svc.create_draft_version(
                    BaselineVersionCreateSchema(version_code=v09_code, name="TEST 215全标SA")
                )
                await svc.import_nodes(v09.id, sa_rows)
                await svc.publish_version(v09.id)
                v09_nodes = await svc.list_nodes(v09.id)

                strict_ver = await svc.create_draft_version(
                    BaselineVersionCreateSchema(version_code=f"strict-{uuid.uuid4().hex[:6]}", name="强拦截对照")
                )
                await svc.import_nodes(
                    strict_ver.id,
                    [
                        StandardNodeRowSchema(
                            node_code="A-1-1",
                            volume=1,
                            seq=1,
                            category_code="01",
                            stage_code="01",
                            capture_mode="P",
                            min_duty_role="SP",
                            process_name="SP门槛样本",
                        ),
                        StandardNodeRowSchema(
                            node_code="A-1-2",
                            volume=1,
                            seq=2,
                            category_code="01",
                            stage_code="01",
                            capture_mode="P",
                            min_duty_role=None,
                            process_name="未标注样本",
                        ),
                    ],
                )
                await svc.publish_version(strict_ver.id)
                strict_nodes = {n.node_code: n.id for n in await svc.list_nodes(strict_ver.id)}

                v09_first_id = int(v09_nodes[0].id)
                strict_ver_id = int(strict_ver.id)
                sp_node_id = int(strict_nodes["A-1-1"])
                unlabeled_node_id = int(strict_nodes["A-1-2"])
                await ProjectBaselineLockService(db).lock(ent["id"], pid, v09.id)
                return {
                    "v09_first": v09_first_id,
                    "strict_ver": strict_ver_id,
                    "sp_node": sp_node_id,
                    "unlabeled_node": unlabeled_node_id,
                }

        ids = asyncio.run(_seed_and_lock())

        # SA 锁定 v0.9-test-sa 可零阻断实例化标准节点
        ok_add = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": ids["v09_first"], "site_part": "基坑1区"},
            headers=hdr_sa,
        )
        assert ok_add.status_code < 300, ok_add.text

        # 换锁至严格对照样本后：未标注仍返回 409 NODE_DUTY_ROLE_UNLABELED；SP 样本仍返回 403
        async def _relock_strict() -> None:
            async with async_db_session() as db:
                await ProjectBaselineLockService(db).lock(ent["id"], pid, ids["strict_ver"])

        asyncio.run(_relock_strict())

        r_unlabeled = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": ids["unlabeled_node"], "site_part": "东侧"},
            headers=hdr_sa,
        )
        assert r_unlabeled.status_code == 409
        assert r_unlabeled.json()["error_code"] == error_codes.NODE_DUTY_ROLE_UNLABELED

        r_sp = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": ids["sp_node"], "site_part": "东侧"},
            headers=hdr_sa,
        )
        assert r_sp.status_code == 403
        assert r_sp.json()["error_code"] == error_codes.NODE_DUTY_ROLE_FORBIDDEN
