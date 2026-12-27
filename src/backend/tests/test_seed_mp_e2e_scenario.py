"""scripts/seed_mp_e2e_scenario.py 聚焦测试（5 层 fail-closed + 幂等 + reset_test_data 可干净回收）。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"


def _load(name: str, filename: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


seed_mod = _load("seed_mp_e2e_scenario", "seed_mp_e2e_scenario.py")
reset_mod = _load("reset_test_data", "reset_test_data.py")


class TestFailClosedGuards:
    def test_rejects_non_dev_env(self):
        with pytest.raises(seed_mod.SeedError, match="dev"):
            seed_mod.ensure_invocation_allowed("prod", execute=False, confirm=None)

    def test_execute_requires_exact_confirm(self):
        with pytest.raises(seed_mod.SeedError, match="confirm"):
            seed_mod.ensure_invocation_allowed("dev", execute=True, confirm="wrong_db")

    def test_rejects_non_mysql_or_wrong_db_name(self):
        with pytest.raises(seed_mod.SeedError, match="MySQL"):
            seed_mod.ensure_database_allowed("dev", "wdgc_supervision_test", "sqlite", execute=True, confirm="wdgc_supervision_test")
        with pytest.raises(seed_mod.SeedError, match="wdgc_supervision_test"):
            seed_mod.ensure_database_allowed("dev", "wdgc_supervision", "mysql", execute=True, confirm="wdgc_supervision_test")

    def test_dry_run_exits_zero_without_db(self):
        assert seed_mod.main(["--env", "dev"]) == 0


def test_seed_idempotent_and_reset_recovers_cleanly_preserving_non_test(tmp_path):
    from app.core.base_model import MappedBase
    from app.modules.platform.enterprise.model import EnterpriseModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel
    from app.modules.tenant.node_ext.model import BizTenantNodeExtModel
    from app.modules.tenant.project.model import BizProjectModel
    from app.modules.tenant.project_node.model import BizProjectNodeModel, BizProjectNodeReviewModel

    db_file = tmp_path / "seed_mp_e2e.sqlite"
    engine = create_engine(f"sqlite:///{db_file}", echo=False)
    MappedBase.metadata.create_all(engine)

    # 先写入非测试哨兵数据（无 E2E 前缀）与「普通用户」种子角色
    with Session(engine) as session, session.begin():
        session.add(EnterpriseModel(enterprise_code="PRODLIKE-KEEP-01", name="存量正式示范企业", status=1))
        session.add(UserModel(username="plain_keep_user", password="hashed-password", name="存量用户", status=0))
        session.add(RoleModel(name="普通用户", code="user", data_scope=1, status=0))

    # 首次执行 + 幂等第二次执行
    res1 = seed_mod.seed_mp_e2e_scenario_sync(engine, expected_database=None)
    res2 = seed_mod.seed_mp_e2e_scenario_sync(engine, expected_database=None)
    assert res1["tenant_id"] == res2["tenant_id"]
    assert len(res1["projects"]) == 4
    assert len(res1["users"]) == 6

    with Session(engine) as session:
        assert len(session.scalars(select(BizProjectModel)).all()) == 4
        assert len(session.scalars(select(BizTenantNodeExtModel)).all()) == 2
        assert len(session.scalars(select(BizProjectNodeModel)).all()) == 6
        assert len(session.scalars(select(BizProjectNodeReviewModel)).all()) == 3
        e2e_users = session.scalars(select(UserModel).where(UserModel.username.like("e2e_mp_%"))).all()
        assert len(e2e_users) == 6
        assert all(any(r.name == "普通用户" for r in u.roles) for u in e2e_users)

    # 使用 reset_test_data.py 回收 E2E 前缀数据，验证存量非测试哨兵完好无损
    raw_rows: dict[str, list[dict]] = {}
    with engine.connect() as conn:
        for table_name in reset_mod.DELETE_STEPS:
            table = MappedBase.metadata.tables.get(table_name)
            if table is None:
                raw_rows[table_name] = []
                continue
            rows = conn.execute(select(table)).mappings().all()
            raw_rows[table_name] = [dict(r) for r in rows]

    seed_tables = reset_mod.inv.load_seed_tables(REPO_ROOT / "src" / "backend" / "sql")
    plan = reset_mod.build_reset_plan(
        raw_rows,
        seed_tables=seed_tables,
        prefixes=reset_mod.inv.DEFAULT_TEST_PREFIXES,
    )
    assert len(plan.tenant_ids) == 1
    assert len(plan.user_ids) == 6
    assert plan.conflict_user_count == 0

    with engine.begin() as conn:
        deleted = reset_mod.apply_deletes(conn, plan)
    assert deleted["plat_enterprise"] == 1
    assert deleted["sys_user"] == 6
    assert deleted["sys_user_roles"] == 6
    assert deleted["biz_project"] == 4
    assert deleted["biz_tenant_node_ext"] == 2
    assert deleted["biz_project_node"] == 6
    assert deleted["biz_project_node_review"] == 3

    # 校验存量非测试企业、用户与共享 v0.9-test-sa 基线均完好保留
    with Session(engine) as session:
        remaining_ents = session.scalars(select(EnterpriseModel)).all()
        remaining_users = session.scalars(select(UserModel)).all()
        assert [e.enterprise_code for e in remaining_ents] == ["PRODLIKE-KEEP-01"]
        assert [u.username for u in remaining_users] == ["plain_keep_user"]
        assert len(session.scalars(select(BizProjectModel)).all()) == 0
    engine.dispose()
