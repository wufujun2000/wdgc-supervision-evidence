"""scripts/reset_test_data.py 聚焦测试。

全部使用确定性虚构数据与 Fake 连接/引擎：不连接真实 MySQL/Redis、
不读取任何环境文件、不执行真实删除；通过 importlib 按路径加载脚本。
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "reset_test_data.py"
SEED_DIR = REPO_ROOT / "src" / "backend" / "sql"

spec = importlib.util.spec_from_file_location("reset_test_data", SCRIPT_PATH)
ri = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ri  # dataclass 处理需经 sys.modules 反查
spec.loader.exec_module(ri)

PREFIXES = ("E2E", "ADR", "R2")
DB = "wdgc_supervision_test"


@pytest.fixture(scope="module")
def seed_tables():
    return ri.inv.load_seed_tables(SEED_DIR)


def make_dataset():
    """覆盖全部 20 个删除步骤的确定性虚构数据集。"""
    return {
        "plat_enterprise": [
            {"id": 1, "name": "E2E企业甲", "enterprise_code": "ENT-1"},   # 测试企业
            {"id": 2, "name": "隔离-A", "enterprise_code": "ENT-2"},       # 未判定（无已知前缀）
        ],
        "sys_user": [
            {"id": 11, "username": "super", "name": "超级管理员"},         # 种子
            {"id": 12, "username": "adr_member", "name": "ADR成员"},       # 测试，仅在测试企业
            {"id": 13, "username": "plain_user", "name": "普通用户"},       # 未判定
            {"id": 14, "username": "adr_shared", "name": "ADR共享"},       # 冲突：同时属测试+未判定企业
            {"id": 15, "username": "follower", "name": "跟随者"},           # 仅成员链属测试企业，无前缀
        ],
        "sys_user_wx_binding": [
            {"id": 91, "user_id": 12},  # 待删测试用户绑定→删
            {"id": 92, "user_id": 13},  # 未判定用户绑定→留
            {"id": 93, "user_id": 14},  # 冲突用户绑定→留
        ],
        "biz_tenant_member": [
            {"id": 21, "tenant_id": 1, "user_id": 12, "emp_no": None},
            {"id": 22, "tenant_id": 1, "user_id": 14, "emp_no": None},   # 冲突用户在测试企业的成员行→删
            {"id": 23, "tenant_id": 2, "user_id": 14, "emp_no": None},   # 冲突用户在未判定企业的成员行→留
            {"id": 24, "tenant_id": 1, "user_id": 15, "emp_no": None},
            {"id": 25, "tenant_id": 2, "user_id": 13, "emp_no": None},
        ],
        "plat_node_baseline_version": [
            {"id": 101, "version_code": "E2E-v1", "name": "E2E基线"},       # 仅测试引用→删
            {"id": 102, "version_code": "E2E-shared", "name": "共享基线"},  # 被未判定企业2锁版本→跳过保留
            {"id": 103, "version_code": "2026-11-30-v1", "name": "正式基线"},
        ],
        "plat_standard_node": [
            {"id": 111, "version_id": 101, "node_code": "A-1-1", "process_name": "节点1"},
            {"id": 112, "version_id": 102, "node_code": "A-1-1", "process_name": "节点2"},
            {"id": 113, "version_id": 103, "node_code": "A-1-1", "process_name": "节点3"},
        ],
        "biz_project": [
            {"id": 31, "tenant_id": 1, "name": "基坑项目", "project_code": "P-1"},
            {"id": 32, "tenant_id": 2, "name": "主体项目", "project_code": "P-2"},
        ],
        "biz_project_node": [
            {"id": 141, "tenant_id": 1, "project_id": 31, "baseline_version_id": 101,
             "standard_node_id": 111, "tenant_node_ext_id": 131},  # 测试企业→删
            {"id": 142, "tenant_id": 2, "project_id": 32, "baseline_version_id": 103,
             "standard_node_id": 113, "tenant_node_ext_id": 132},  # 未判定→留
        ],
        "biz_project_node_review": [
            {"id": 151, "tenant_id": 1, "project_id": 31, "project_node_id": 141},  # 测试→删
            {"id": 152, "tenant_id": 2, "project_id": 32, "project_node_id": 142},  # 未判定→留
        ],
        "biz_evidence_upload_session": [
            {"id": 161, "tenant_id": 1, "project_id": 31},  # 测试→删
            {"id": 162, "tenant_id": 2, "project_id": 32},  # 未判定→留
        ],
        "biz_evidence_upload_chunk": [
            {"id": 171, "tenant_id": 1, "session_id": 161},  # 测试→删
            {"id": 172, "tenant_id": 2, "session_id": 162},  # 未判定→留
        ],
        "biz_evidence_disposal_record": [
            {"id": 191, "tenant_id": 1, "project_id": 31, "media_id": 181},
            {"id": 192, "tenant_id": 2, "project_id": 32, "media_id": 182},
        ],
        "biz_evidence_archive_job": [
            {"id": 201, "tenant_id": 1, "project_id": 31},
            {"id": 202, "tenant_id": 2, "project_id": 32},
        ],
        "biz_evidence_media": [
            {"id": 181, "tenant_id": 1, "project_id": 31, "project_node_id": 141,
             "upload_session_id": 161, "object_key": "secret-object-key"},
            {"id": 182, "tenant_id": 2, "project_id": 32, "project_node_id": 142,
             "upload_session_id": 162, "object_key": "secret-unclassified-key"},
        ],
        "biz_project_baseline_lock": [
            {"id": 121, "tenant_id": 1, "project_id": 31, "baseline_version_id": 101},
            {"id": 122, "tenant_id": 2, "project_id": 32, "baseline_version_id": 102},
        ],
        "biz_tenant_node_ext": [
            {"id": 131, "tenant_id": 1, "base_version_id": 101, "node_code": "A-1-E1", "process_name": "扩展1"},
            {"id": 132, "tenant_id": 2, "base_version_id": 103, "node_code": "A-1-E2", "process_name": "扩展2"},
        ],
        "biz_project_member": [{"id": 41, "tenant_id": 1}, {"id": 42, "tenant_id": 2}],
        "biz_project_member_hazard": [{"id": 51, "tenant_id": 1}, {"id": 52, "tenant_id": 2}],
        "biz_tenant_admin_permission": [{"id": 61, "tenant_id": 1}],
        "biz_tenant_admin": [{"id": 71, "tenant_id": 1}, {"id": 72, "tenant_id": 2}],
        "biz_tenant_owner": [{"id": 81, "tenant_id": 1}],
        "sys_user_roles": [
            {"user_id": 11, "role_id": 201},  # 种子用户关联→留
            {"user_id": 12, "role_id": 201},  # 待删测试用户关联→删
            {"user_id": 13, "role_id": 202},  # 未判定用户关联→留
        ],
    }


def make_plan(seed_tables, dataset=None, prefixes=PREFIXES):
    return ri.build_reset_plan(dataset or make_dataset(), seed_tables=seed_tables, prefixes=prefixes)


# ---------------------------------------------------------------- Fake 连接/引擎


class FakeResult:
    def __init__(self, rows=(), scalar=None, rowcount=0):
        self._rows = list(rows)
        self._scalar = scalar
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._scalar

    def mappings(self):
        return iter(self._rows)

    def __iter__(self):
        return iter(self._rows)


class FakeTxn:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._conn.txn_exit = exc_type  # None=提交；异常=回滚
        return False


class FakeConn:
    """记录全部语句；DELETE 按参数对 Fake 表计算 rowcount；可注入指定表失败。"""

    def __init__(self, database, tables, fail_on=None):
        self.database = database
        self.tables = tables
        self.fail_on = fail_on
        self.statements = []
        self.txn_exit = "not-entered"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execution_options(self, **kwargs):
        self.options = kwargs
        return self

    def begin(self):
        return FakeTxn(self)

    def execute(self, clause, params=None):
        sql = str(clause)
        self.statements.append((sql, params))
        if sql == "SELECT DATABASE()":
            return FakeResult(scalar=self.database)
        if "information_schema" in sql:
            return FakeResult(rows=[(t,) for t in self.tables])
        if sql.startswith("SET SESSION"):
            return FakeResult()
        if sql.startswith("DELETE"):
            table = sql.split("FROM ")[1].split(" ")[0]
            if self.fail_on == table:
                raise RuntimeError("simulated delete failure")
            params = params or {}
            ids = set(params.get("ids") or params.get("uids") or [])
            key = "user_id" if "uids" in params else "id"
            hit = sum(1 for r in self.tables.get(table, []) if r.get(key) in ids)
            return FakeResult(rowcount=hit)
        table = sql.split("FROM ")[1].split(" ")[0]
        return FakeResult(rows=self.tables.get(table, []))

    def deletes(self):
        return [sql.split("FROM ")[1].split(" ")[0] for sql, _ in self.statements if sql.startswith("DELETE")]


class FakeEngine:
    def __init__(self, conn):
        self._conn = conn
        self.disposed = False

    def connect(self):
        return self._conn

    def dispose(self):
        self.disposed = True


# ---------------------------------------------------------------- 计划选择


def test_only_positively_matched_rows_selected(seed_tables):
    plan = make_plan(seed_tables)
    assert plan.tenant_ids == (1,)                      # 仅前缀命中企业
    assert plan.user_ids == (12,)                       # 仅无前缀冲突的测试用户
    assert plan.conflict_user_count == 1                # adr_shared 跳过
    assert plan.membership_only_user_count == 1         # follower 保留
    assert plan.delete_ids["biz_project"] == (31,)      # 未判定企业的项目不删
    assert plan.delete_ids["biz_tenant_member"] == (21, 22, 24)
    assert plan.delete_ids["biz_project_node"] == (141,)
    assert plan.delete_ids["biz_project_node_review"] == (151,)
    assert plan.delete_ids["biz_evidence_upload_session"] == (161,)
    assert plan.delete_ids["biz_evidence_upload_chunk"] == (171,)
    assert plan.delete_ids["biz_evidence_media"] == (181,)
    assert plan.delete_ids["plat_enterprise"] == (1,)
    assert plan.role_link_user_ids == (12,)


def test_unclassified_rows_preserved(seed_tables):
    plan = make_plan(seed_tables)
    for _table, ids in plan.delete_ids.items():
        assert 2 not in ids  # 未判定企业及其链行绝不在删除集
    assert plan.preserved_counts["plat_enterprise"] == 1
    assert plan.preserved_counts["sys_user"] == 4
    assert plan.preserved_counts["biz_tenant_member"] == 2
    assert plan.preserved_counts["sys_user_roles"] == 2
    assert plan.preserved_counts["biz_project_node"] == 1
    assert plan.preserved_counts["biz_project_node_review"] == 1
    assert plan.preserved_counts["biz_evidence_upload_session"] == 1
    assert plan.preserved_counts["biz_evidence_upload_chunk"] == 1
    assert plan.preserved_counts["biz_evidence_media"] == 1


def test_shared_user_conflict_skipped(seed_tables):
    """测试命名用户被非测试/未判定租户引用：跳过用户，其在测试企业的成员行仍删。"""
    plan = make_plan(seed_tables)
    assert 14 not in plan.user_ids
    assert plan.conflict_user_count == 1
    assert 22 in plan.delete_ids["biz_tenant_member"]   # 测试企业内成员行→删
    assert 23 not in plan.delete_ids["biz_tenant_member"]  # 未判定企业内成员行→留


def test_seed_user_never_deleted(seed_tables):
    """用户前缀命中种子用户名（super/admin）也绝不删除。"""
    dataset = make_dataset()
    plan = ri.build_reset_plan(dataset, seed_tables=seed_tables, prefixes=("s", "a", "E2E"))
    # 前缀 s/a 命中 super/admin/adr_member/adr_shared，但种子用户被排除
    assert 11 not in plan.user_ids
    assert plan.user_ids == (12,)  # adr_shared 仍因冲突跳过
    assert plan.conflict_user_count == 1


def test_membership_only_user_preserved(seed_tables):
    plan = make_plan(seed_tables)
    assert 15 not in plan.user_ids
    assert plan.membership_only_user_count == 1
    assert 24 in plan.delete_ids["biz_tenant_member"]  # 其测试企业成员行仍删


# ---------------------------------------------------------------- dry-run 与执行


def run(engine, seed_tables, execute):
    return ri.run_reset(
        engine, DB, seed_tables=seed_tables, prefixes=PREFIXES, environment="dev",
        execute=execute, confirm=DB if execute else None,
    )


def test_dry_run_performs_no_writes(seed_tables):
    conn = FakeConn(DB, make_dataset())
    report = run(FakeEngine(conn), seed_tables, execute=False)
    assert report["mode"] == "dry_run"
    assert conn.deletes() == []  # 无任何 DELETE
    assert any(sql.startswith("SET SESSION TRANSACTION READ ONLY") for sql, _ in conn.statements)
    assert report["read_only"] is True
    planned = {d["table"]: d["planned"] for d in report["deletions"]}
    assert planned["plat_enterprise"] == 1
    assert planned["sys_user"] == 1
    assert planned["biz_tenant_member"] == 3
    assert "deleted" not in report["deletions"][0]


def test_execute_deletes_in_dependency_order_and_commits(seed_tables):
    conn = FakeConn(DB, make_dataset())
    report = run(FakeEngine(conn), seed_tables, execute=True)
    assert report["mode"] == "execute"
    # 依赖安全 子→父 顺序（本数据集每步均非空）
    assert conn.deletes() == list(ri.DELETE_STEPS)
    assert conn.txn_exit is None  # 事务正常提交
    for entry in report["deletions"]:
        assert entry["deleted"] == entry["planned"], entry["table"]
    assert report["deletions"][0]["table"] == "biz_evidence_disposal_record"
    assert report["deletions"][-1]["table"] == "plat_node_baseline_version"
    assert len(ri.DELETE_STEPS) == 22


def test_rollback_on_error(seed_tables):
    conn = FakeConn(DB, make_dataset(), fail_on="biz_project")
    with pytest.raises(RuntimeError, match="simulated delete failure"):
        run(FakeEngine(conn), seed_tables, execute=True)
    assert conn.txn_exit is RuntimeError  # 事务以异常退出→回滚
    assert "biz_project" in conn.deletes()
    assert "sys_user" not in conn.deletes()  # 失败后不再继续删除


def test_execute_deletes_only_planned_ids(seed_tables):
    conn = FakeConn(DB, make_dataset())
    run(FakeEngine(conn), seed_tables, execute=True)
    for sql, params in conn.statements:
        if not sql.startswith("DELETE"):
            continue
        table = sql.split("FROM ")[1].split(" ")[0]
        ids = set((params or {}).get("ids") or (params or {}).get("uids") or [])
        if table == "sys_user_roles":
            assert ids == {12}
        elif table == "sys_user_wx_binding":
            assert ids == {91}
        elif table == "plat_enterprise":
            assert ids == {1}
        elif table == "plat_node_baseline_version":
            assert ids == {101}
        elif table == "plat_standard_node":
            assert ids == {111}
        elif table == "biz_project_baseline_lock":
            assert ids == {121}
        elif table == "biz_tenant_node_ext":
            assert ids == {131}
        elif table == "biz_project_node":
            assert ids == {141}
        elif table == "biz_project_node_review":
            assert ids == {151}
        elif table == "biz_evidence_upload_session":
            assert ids == {161}
        elif table == "biz_evidence_upload_chunk":
            assert ids == {171}
        elif table == "biz_evidence_media":
            assert ids == {181}
        else:
            assert ids and 2 not in ids and 13 not in ids and 14 not in ids and 15 not in ids


def test_execute_aborts_when_required_table_missing(seed_tables):
    """execute 模式缺少 DELETE_STEPS 依赖表：任何 DELETE 之前 fail closed。"""
    tables = make_dataset()
    del tables["biz_project"]  # 删除依赖表缺失
    conn = FakeConn(DB, tables)
    with pytest.raises(ri.InventoryError, match="biz_project"):
        run(FakeEngine(conn), seed_tables, execute=True)
    assert conn.deletes() == []  # 零 DELETE
    assert conn.txn_exit is ri.InventoryError  # 事务回滚


def test_dry_run_reports_missing_required_table(seed_tables):
    """dry-run 对缺失依赖表仍只报告、不报错、零写入。"""
    tables = make_dataset()
    del tables["biz_project"]
    conn = FakeConn(DB, tables)
    report = run(FakeEngine(conn), seed_tables, execute=False)
    assert "biz_project" in report["missing_tables"]
    assert conn.deletes() == []


class ForbiddenEngine:
    """connect() 被调用即失败：证明守卫先于任何连接。"""

    def connect(self):
        raise AssertionError("守卫失败前不得连接数据库")

    def dispose(self):
        pass


@pytest.mark.parametrize(
    ("database", "environment", "execute", "confirm"),
    [
        ("wdgc_supervision", "dev", False, None),      # 生产库名（dry-run 也拒绝）
        ("other_db", "dev", False, None),
        (DB, "prod", False, None),                     # prod（dry-run 也拒绝）
        (DB, "staging", True, DB),
        (DB, "dev", True, None),                       # execute 缺确认
        (DB, "dev", True, "wrong"),                    # execute 确认不符
        (DB, "dev", True, "WDGC_SUPERVISION_TEST"),    # 必须精确匹配
    ],
)
def test_run_reset_defense_in_depth(seed_tables, database, environment, execute, confirm):
    """run_reset 自身在 engine.connect() 前强制 env/db/确认串，不依赖调用方。"""
    with pytest.raises(ri.InventoryError):
        ri.run_reset(
            ForbiddenEngine(), database,
            seed_tables=seed_tables, prefixes=PREFIXES,
            environment=environment, execute=execute, confirm=confirm,
        )


def test_run_reset_accepts_valid_execute_invocation(seed_tables):
    """对照：合法 execute 调用通过自身守卫并正常连接。"""
    conn = FakeConn(DB, make_dataset())
    report = ri.run_reset(
        FakeEngine(conn), DB,
        seed_tables=seed_tables, prefixes=PREFIXES,
        environment="dev", execute=True, confirm=DB,
    )
    assert report["mode"] == "execute"
    assert conn.deletes() != []


def test_build_reset_plan_rejects_empty_prefix(seed_tables):
    """空/纯空白前缀绝不能进入选择逻辑（会匹配任意字符串）。"""
    for bad in ("", "   "):
        with pytest.raises(ri.InventoryError):
            ri.build_reset_plan(make_dataset(), seed_tables=seed_tables, prefixes=(bad,))


def test_main_empty_prefix_fails_before_backend_load(monkeypatch):
    def forbidden_loader():
        raise AssertionError("前缀校验失败前不得加载后端/连接")

    monkeypatch.setattr(ri, "_load_backend", forbidden_loader)
    assert ri.main(["--test-prefix", ""]) == 2
    assert ri.main(["--test-prefix", " ", "--execute", "--confirm", DB]) == 2


# ---------------------------------------------------------------- CLI 守卫（连接前）


def test_missing_execute_confirmation_fails_before_connection(monkeypatch):
    def forbidden_loader():
        raise AssertionError("守卫失败前不得加载后端/连接")

    monkeypatch.setattr(ri, "_load_backend", forbidden_loader)
    assert ri.main(["--execute"]) == 2
    assert ri.main(["--execute", "--confirm", "wrong_name"]) == 2
    assert ri.main(["--execute", "--confirm", "WDGC_SUPERVISION_TEST"]) == 2  # 必须精确匹配


@pytest.mark.parametrize(
    ("env", "db", "db_type", "execute", "confirm", "ok"),
    [
        ("dev", DB, "mysql", False, None, True),          # dry-run
        ("dev", DB, "mysql", True, DB, True),             # 精确确认
        ("dev", DB, "mysql", True, None, False),          # 缺确认
        ("dev", "wdgc_supervision", False, None, None, False),   # 生产库名
        ("dev", "other", False, None, None, False),
        ("prod", "wdgc_supervision", "mysql", True, DB, False),  # prod 拒绝
        ("staging", DB, "mysql", False, None, False),            # staging 拒绝
        ("dev", DB, "sqlite", False, None, False),               # 非 MySQL 拒绝
    ],
)
def test_reset_guard_fail_closed(env, db, db_type, execute, confirm, ok):
    if ok:
        ri.ensure_reset_allowed(env, db, db_type, execute=execute, confirm=confirm)
    else:
        with pytest.raises(ri.InventoryError):
            ri.ensure_reset_allowed(env, db, db_type, execute=execute, confirm=confirm)


def test_env_prod_rejected_by_parser():
    with pytest.raises(SystemExit) as exc:
        ri.build_parser().parse_args(["--env", "prod"])
    assert exc.value.code == 2


def test_main_dry_run_end_to_end(monkeypatch, capsys):
    import os
    import types

    conn = FakeConn(DB, make_dataset())
    engine = FakeEngine(conn)
    fake_settings = types.SimpleNamespace(DATABASE_NAME=DB, DATABASE_TYPE="mysql", DATABASE_PASSWORD="x")
    monkeypatch.setattr(ri, "_load_backend", lambda: (fake_settings, lambda: engine))
    monkeypatch.setitem(os.environ, "ENVIRONMENT", "prod")  # 残留不得影响显式 dev
    assert ri.main([]) == 0
    assert os.environ["ENVIRONMENT"] == "dev"
    assert conn.deletes() == []  # dry-run 无写入
    out = capsys.readouterr().out
    assert "dry-run" in out


# ---------------------------------------------------------------- Redis 省略与输出安全


def test_redis_not_supported(seed_tables):
    with pytest.raises(SystemExit):
        ri.build_parser().parse_args(["--redis"])
    with pytest.raises(SystemExit):
        ri.build_parser().parse_args(["--flushdb"])
    report = ri.build_reset_report(
        make_plan(seed_tables), environment="dev", database=DB, prefixes=PREFIXES, execute=False,
    )
    assert any("Redis" in note and "DB1" in note for note in report["notes"])


def test_output_contains_no_row_level_details(seed_tables):
    dataset = make_dataset()
    plan = make_plan(seed_tables, dataset)
    report = ri.build_reset_report(
        plan, environment="dev", database=DB, prefixes=PREFIXES,
        execute=True, deleted_counts=dict.fromkeys(ri.DELETE_STEPS, 1),
    )
    blob = ri.render_json(report) + ri.render_table(report)
    for leaked in ("E2E企业甲", "隔离-A", "adr_member", "adr_shared", "follower", "plain_user",
                   "ENT-1", "ENT-2", "secret-object-key", "secret-unclassified-key",
                   "mysql", "password", "pymysql"):
        assert leaked not in blob, leaked
    # 无 id 列表/行级键
    def walk(node):
        if isinstance(node, dict):
            for banned in ("ids", "id", "rows", "user_ids", "tenant_ids"):
                assert banned not in node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(report)


def test_sanitize_on_error_path(monkeypatch, capsys):
    import types

    fake_settings = types.SimpleNamespace(
        DATABASE_NAME=DB, DATABASE_TYPE="mysql", DATABASE_PASSWORD="Sup3rSecret"
    )

    def boom():
        raise RuntimeError("connect failed mysql+pymysql://u:Sup3rSecret@db.internal:3306/x")

    monkeypatch.setattr(ri, "_load_backend", lambda: (fake_settings, boom))
    assert ri.main([]) == 2
    err = capsys.readouterr().err
    assert "Sup3rSecret" not in err
    assert "db.internal" not in err
    assert "://" not in err


# ---------------------------------------------------------------- CLI 纯度


def test_help_exits_without_env_or_db():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--help"], capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0
    assert "--execute" in proc.stdout
    assert "--confirm" in proc.stdout


def test_module_import_purity():
    code = (
        "import importlib.util, sys;"
        f"spec = importlib.util.spec_from_file_location('reset_test_data', {str(SCRIPT_PATH)!r});"
        "m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m;"
        "spec.loader.exec_module(m);"
        "assert 'app.config.setting' not in sys.modules, 'import 不得加载环境配置';"
        "assert 'sqlalchemy' not in sys.modules, 'import 不得加载数据库驱动';"
        "assert 'pymysql' not in sys.modules"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------- 2a6fb39 新增表与真实 FK 校验


def test_shared_baseline_version_conflict_via_lock_and_ext(seed_tables):
    """测试基线版本被未判定租户的锁版本或扩展引用时，跳过该版本及其标准节点并计入冲突。"""
    dataset = make_dataset()
    plan = make_plan(seed_tables, dataset)
    assert plan.baseline_version_ids == (101,)
    assert plan.delete_ids["plat_standard_node"] == (111,)
    assert plan.conflict_baseline_version_count == 1  # 版本 102 被企业 2 的锁版本引用

    # 仅被未判定租户 biz_tenant_node_ext 引用的测试版本同样跳过
    dataset["biz_project_baseline_lock"] = [
        row for row in dataset["biz_project_baseline_lock"] if row["tenant_id"] == 1
    ]
    dataset["biz_tenant_node_ext"].append(
        {"id": 133, "tenant_id": 2, "base_version_id": 102, "node_code": "A-1-E3", "process_name": "引用测试基线"}
    )
    plan2 = make_plan(seed_tables, dataset)
    assert plan2.baseline_version_ids == (101,)
    assert plan2.conflict_baseline_version_count == 1
    assert plan2.delete_ids["sys_user_wx_binding"] == (91,)


def _create_sqlite_fk_engine(db_path):
    """构造开启 PRAGMA foreign_keys=ON 的隔离 SQLite 引擎并建表。"""
    import sqlalchemy as sa

    from app.core.base_model import MappedBase
    from app.modules.mp.evidence.model import (
        BizEvidenceMediaModel,
        BizEvidenceUploadChunkModel,
        BizEvidenceUploadSessionModel,
    )
    from app.modules.platform.enterprise.model import EnterpriseModel
    from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
    from app.modules.system.auth.model import SysUserWxBindingModel
    from app.modules.system.dept.model import DeptModel  # noqa: F401
    from app.modules.system.position.model import PositionModel  # noqa: F401
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel
    from app.modules.task.storage.node.model import StorageNodeModel
    from app.modules.tenant.compliance.model import (
        BizEvidenceArchiveJobModel,
        BizEvidenceDisposalRecordModel,
    )
    from app.modules.tenant.member.model import (
        BizTenantAdminModel,
        BizTenantAdminPermissionModel,
        BizTenantMemberModel,
        BizTenantOwnerModel,
    )
    from app.modules.tenant.node_ext.model import BizProjectBaselineLockModel, BizTenantNodeExtModel
    from app.modules.tenant.project.model import (
        BizProjectMemberHazardModel,
        BizProjectMemberModel,
        BizProjectModel,
    )
    from app.modules.tenant.project_node.model import BizProjectNodeModel, BizProjectNodeReviewModel
    tables = [
        DeptModel.__table__,
        RoleModel.__table__,
        UserModel.__table__,
        SysUserWxBindingModel.__table__,
        EnterpriseModel.__table__,
        PlatNodeBaselineVersionModel.__table__,
        PlatStandardNodeModel.__table__,
        BizProjectModel.__table__,
        BizTenantMemberModel.__table__,
        BizTenantOwnerModel.__table__,
        BizTenantAdminModel.__table__,
        BizTenantAdminPermissionModel.__table__,
        BizProjectMemberModel.__table__,
        BizProjectMemberHazardModel.__table__,
        BizTenantNodeExtModel.__table__,
        BizProjectBaselineLockModel.__table__,
        StorageNodeModel.__table__,
        BizProjectNodeModel.__table__,
        BizProjectNodeReviewModel.__table__,
        BizEvidenceUploadSessionModel.__table__,
        BizEvidenceUploadChunkModel.__table__,
        BizEvidenceMediaModel.__table__,
        BizEvidenceArchiveJobModel.__table__,
        BizEvidenceDisposalRecordModel.__table__,
    ]
    user_roles_table = MappedBase.metadata.tables["sys_user_roles"]
    engine = sa.create_engine(f"sqlite:///{db_path}")

    @sa.event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    MappedBase.metadata.create_all(engine, tables=[*tables, user_roles_table])
    models = {
        "user_roles": user_roles_table,
        "Role": RoleModel,
        "User": UserModel,
        "WxBinding": SysUserWxBindingModel,
        "Enterprise": EnterpriseModel,
        "BaselineVersion": PlatNodeBaselineVersionModel,
        "StandardNode": PlatStandardNodeModel,
        "Project": BizProjectModel,
        "TenantMember": BizTenantMemberModel,
        "TenantOwner": BizTenantOwnerModel,
        "TenantAdmin": BizTenantAdminModel,
        "TenantAdminPerm": BizTenantAdminPermissionModel,
        "ProjectMember": BizProjectMemberModel,
        "ProjectMemberHazard": BizProjectMemberHazardModel,
        "TenantNodeExt": BizTenantNodeExtModel,
        "ProjectBaselineLock": BizProjectBaselineLockModel,
        "StorageNode": StorageNodeModel,
        "ProjectNode": BizProjectNodeModel,
        "NodeReview": BizProjectNodeReviewModel,
        "UploadSession": BizEvidenceUploadSessionModel,
        "UploadChunk": BizEvidenceUploadChunkModel,
        "Media": BizEvidenceMediaModel,
        "ArchiveJob": BizEvidenceArchiveJobModel,
        "DisposalRecord": BizEvidenceDisposalRecordModel,
    }
    return engine, models


def test_fetch_dataset_reads_physical_rows_without_is_deleted_filter(seed_tables):
    """回归 R-C1/R-M2：_fetch_dataset 严禁附带 WHERE is_deleted=0，且报告/引擎均对齐新口径。"""
    conn = FakeConn(DB, make_dataset())
    report = run(FakeEngine(conn), seed_tables, execute=False)
    select_sqls = [sql for sql, _ in conn.statements if sql.startswith("SELECT")]
    assert select_sqls
    assert all("is_deleted" not in sql for sql in select_sqls)
    assert any("物理行" in note and "is_deleted=1" in note for note in report["notes"])
    table_text = ri.render_table(report)
    assert "物理行" in table_text and "is_deleted=1" in table_text
    assert ri._load_backend is ri.inv._load_backend


def test_apply_deletes_real_sqlite_foreign_keys_on(seed_tables, tmp_path):
    """隔离 SQLite 真实开启 PRAGMA foreign_keys=ON，经真实 _fetch_dataset 验证 20 步零外键冲突。"""
    import uuid as uuid_lib
    from datetime import UTC, datetime

    import sqlalchemy as sa

    engine, m = _create_sqlite_fk_engine(tmp_path / "fk_reset.db")
    try:
        with engine.begin() as conn:
            conn.execute(sa.insert(m["Role"]).values(id=201, name="普通用户", code="USER", status=0, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["Enterprise"]).values(
                [
                    {"id": 1, "enterprise_code": "ENT-1", "name": "E2E企业甲", "status": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 2, "enterprise_code": "ENT-2", "name": "隔离-A", "status": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["User"]).values(
                [
                    {"id": 12, "username": "adr_member", "password": "x", "name": "ADR成员", "status": 0, "is_superuser": False, "pwd_must_change": False, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 13, "username": "plain_user", "password": "x", "name": "普通用户", "status": 0, "is_superuser": False, "pwd_must_change": False, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["user_roles"]).values([{"user_id": 12, "role_id": 201}, {"user_id": 13, "role_id": 201}]))
            conn.execute(sa.insert(m["WxBinding"]).values(
                [
                    {"id": 91, "user_id": 12, "openid": "oid-12", "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 92, "user_id": 13, "openid": "oid-13", "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["TenantMember"]).values(
                [
                    {"id": 21, "tenant_id": 1, "user_id": 12, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 25, "tenant_id": 2, "user_id": 13, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["TenantOwner"]).values(id=81, tenant_id=1, member_id=21, version=1, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["TenantAdmin"]).values(id=71, tenant_id=1, member_id=21, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["TenantAdminPerm"]).values(id=61, tenant_id=1, admin_id=71, permission_code="tenant_member_manage", uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["Project"]).values(
                [
                    {"id": 31, "tenant_id": 1, "project_code": "P-1", "name": "基坑项目", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 32, "tenant_id": 2, "project_code": "P-2", "name": "主体项目", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["ProjectMember"]).values(id=41, tenant_id=1, project_id=31, member_id=21, role_code="SP", status=0, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["ProjectMemberHazard"]).values(id=51, tenant_id=1, project_member_id=41, hazard_code="01", uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["BaselineVersion"]).values(
                [
                    {"id": 101, "version_code": "E2E-v1", "name": "E2E基线", "status": 1, "node_count": 1, "v_count": 0, "p_count": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 102, "version_code": "E2E-shared", "name": "共享基线", "status": 1, "node_count": 1, "v_count": 0, "p_count": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["StandardNode"]).values(
                [
                    {"id": 111, "version_id": 101, "node_code": "A-1-1", "volume": 1, "seq": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "节点1", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 112, "version_id": 102, "node_code": "A-1-1", "volume": 1, "seq": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "节点2", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["TenantNodeExt"]).values(id=131, tenant_id=1, base_version_id=101, node_code="A-1-E1", volume=1, category_code="01", stage_code="01", capture_mode="P", process_name="扩展1", status=0, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["ProjectBaselineLock"]).values(
                [
                    {"id": 121, "tenant_id": 1, "project_id": 31, "baseline_version_id": 101, "lock_version": 1, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 122, "tenant_id": 2, "project_id": 32, "baseline_version_id": 102, "lock_version": 1, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["StorageNode"]).values(id=901, name="E2E-S3", protocol="s3", port=443, status=0, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["ProjectNode"]).values(
                id=141, tenant_id=1, project_id=31, node_source="baseline", standard_node_id=111,
                tenant_node_ext_id=131, baseline_version_id=101, node_code="A-1-1", category_code="01",
                stage_code="01", capture_mode="P", min_duty_role="SA", process_name="节点1", site_part="部位1",
                node_status="pending", has_defect=False, lock_version=0, uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))
            conn.execute(sa.insert(m["NodeReview"]).values(
                id=151, tenant_id=1, project_id=31, project_node_id=141, reviewer_user_id=12,
                reviewer_role="SZ", review_type="annotation", content="批注", project_status_at_review=0,
                uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))
            conn.execute(sa.insert(m["UploadSession"]).values(
                id=161, tenant_id=1, project_id=31, storage_node_id=901, filename="E2E-1.jpg",
                normalized_ext=".jpg", file_size=10, sha256="a" * 64, content_type="image/jpeg",
                chunk_size=5, total_chunks=1, temp_path="/tmp/e2e-1.tmp", status="done",
                expires_at=datetime.now(UTC), remote_key="evidence/1/31/161.jpg",
                legal_hold_status="pending", lock_version=1, uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))
            conn.execute(sa.insert(m["UploadChunk"]).values(
                id=171, tenant_id=1, session_id=161, chunk_index=0, chunk_size=5, sha256="a" * 64,
                uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))
            conn.execute(sa.insert(m["Media"]).values(
                id=181, tenant_id=1, project_id=31, project_node_id=141, upload_session_id=161,
                object_key="evidence/1/31/161.jpg", version_id="v1", status="sealed",
                integrity_status="valid", lock_status="pending", project_code="P-1", category_code="01",
                stage_code="01", node_code="A-1-1", capture_mode="P", media_kind="photo",
                shot_at=datetime.now(UTC), shooter_emp_no="E2E-001", related_doc_nos="",
                core_risk_brief="brief", media_guid=uuid_lib.uuid4().hex, sha256="a" * 64,
                uploader_emp_no="E2E-001", storage_path="E2E/P-1/01/A-1-1/photo", is_accident=False,
                uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))
            conn.execute(sa.insert(m["ArchiveJob"]).values(
                id=201, tenant_id=1, project_id=31, job_no="EXP-E2E-001", category_scope="ALL",
                include_statutory_tables=True, status="completed", total_objects=1, verified_objects=1,
                tampered_count=0, uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))
            conn.execute(sa.insert(m["DisposalRecord"]).values(
                id=191, tenant_id=1, project_id=31, media_id=181, media_guid=uuid_lib.uuid4().hex,
                original_sha256="a" * 64, original_storage_path="E2E/P-1/01/A-1-1/photo",
                retention_class="routine_p", actual_completion_date=datetime.now(UTC).date(),
                retention_expires_at=datetime.now(UTC).date(), approval_no="XH-E2E-001",
                approver_name="测试技术负责人", disposal_reason="到期测试",
                attachment_filename="a.pdf", attachment_content_type="application/pdf",
                attachment_size=10, attachment_sha256="b" * 64, attachment_storage_path="/tmp/a.pdf",
                operator_user_id=12, operator_emp_no="EMP-12", operator_name="ADR成员",
                disposed_at=datetime.now(UTC), cloud_lock_handoff_status="pending_t0028",
                uuid=uuid_lib.uuid4().hex, is_deleted=False,
            ))

        with engine.begin() as conn:
            dataset, _missing = ri._fetch_dataset(conn, DB)
            plan = ri.build_reset_plan(dataset, seed_tables=seed_tables, prefixes=PREFIXES)
            deleted = ri.apply_deletes(conn, plan)
            assert deleted["biz_project_baseline_lock"] == 1
            assert deleted["plat_enterprise"] == 1
            assert deleted["plat_node_baseline_version"] == 1
            assert deleted["biz_evidence_disposal_record"] == 1
            assert deleted["biz_evidence_archive_job"] == 1
            assert deleted["biz_evidence_media"] == 1
            assert deleted["biz_project_node_review"] == 1
            assert deleted["biz_evidence_upload_chunk"] == 1
            assert deleted["biz_evidence_upload_session"] == 1
            assert deleted["biz_project_node"] == 1

        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM plat_enterprise")).scalar_one() == 1
            assert conn.execute(sa.text("SELECT COUNT(*) FROM sys_user")).scalar_one() == 1
            assert conn.execute(sa.text("SELECT COUNT(*) FROM sys_user_wx_binding")).scalar_one() == 1
            assert conn.execute(sa.text("SELECT COUNT(*) FROM plat_node_baseline_version")).scalar_one() == 1
            assert conn.execute(sa.text("SELECT COUNT(*) FROM plat_standard_node")).scalar_one() == 1
            assert conn.execute(sa.text("SELECT COUNT(*) FROM biz_project_baseline_lock")).scalar_one() == 1
            for table in (
                "biz_evidence_disposal_record", "biz_evidence_archive_job",
                "biz_evidence_media", "biz_project_node_review", "biz_evidence_upload_chunk",
                "biz_evidence_upload_session", "biz_project_node",
            ):
                assert conn.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
    finally:
        engine.dispose()


def test_soft_deleted_rows_real_sqlite_fk_and_guards(seed_tables, tmp_path):
    """回归 R-C1：经真实 _fetch_dataset 在 PRAGMA foreign_keys=ON 下覆盖 4 类 is_deleted=1 场景。"""
    import uuid as uuid_lib

    import sqlalchemy as sa

    engine, m = _create_sqlite_fk_engine(tmp_path / "fk_soft_deleted.db")
    try:
        with engine.begin() as conn:
            conn.execute(sa.insert(m["Role"]).values(id=201, name="普通用户", code="USER", status=0, uuid=uuid_lib.uuid4().hex, is_deleted=False))
            conn.execute(sa.insert(m["Enterprise"]).values(
                [
                    {"id": 1, "enterprise_code": "ENT-1", "name": "E2E企业甲", "status": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 2, "enterprise_code": "ENT-2", "name": "隔离-A", "status": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 3, "enterprise_code": "ENT-3", "name": "E2E软删企业", "status": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                ]
            ))
            conn.execute(sa.insert(m["User"]).values(
                [
                    {"id": 12, "username": "adr_member", "password": "x", "name": "ADR成员", "status": 0, "is_superuser": False, "pwd_must_change": False, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 13, "username": "plain_user", "password": "x", "name": "普通用户", "status": 0, "is_superuser": False, "pwd_must_change": False, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    # 场景 2：测试命名用户仅被非测试企业的 is_deleted=1 成员行引用
                    {"id": 14, "username": "adr_shared_soft", "password": "x", "name": "ADR软删冲突", "status": 0, "is_superuser": False, "pwd_must_change": False, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["user_roles"]).values([{"user_id": 12, "role_id": 201}, {"user_id": 13, "role_id": 201}, {"user_id": 14, "role_id": 201}]))
            conn.execute(sa.insert(m["WxBinding"]).values(
                [
                    {"id": 91, "user_id": 12, "openid": "oid-12", "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    {"id": 92, "user_id": 14, "openid": "oid-14", "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["TenantMember"]).values(
                [
                    # 场景 1：测试企业下已软删成员
                    {"id": 21, "tenant_id": 1, "user_id": 12, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    {"id": 26, "tenant_id": 3, "user_id": 12, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    # 场景 2：非测试企业含 is_deleted=1 成员行引用测试命名用户 14
                    {"id": 23, "tenant_id": 2, "user_id": 14, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    {"id": 25, "tenant_id": 2, "user_id": 13, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["Project"]).values(
                [
                    # 场景 1：活跃/软删测试企业均含 is_deleted=1 子项目
                    {"id": 31, "tenant_id": 1, "project_code": "P-1", "name": "E2E软删项目", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    {"id": 32, "tenant_id": 2, "project_code": "P-2", "name": "主体项目", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 33, "tenant_id": 3, "project_code": "P-3", "name": "E2E软删企业项目", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                ]
            ))
            conn.execute(sa.insert(m["ProjectMember"]).values(
                [
                    {"id": 41, "tenant_id": 1, "project_id": 31, "member_id": 21, "role_code": "SP", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    # 场景 4：非测试企业 biz_project_member 引用场景 2 中已软删的 biz_tenant_member(23)
                    {"id": 42, "tenant_id": 2, "project_id": 32, "member_id": 23, "role_code": "JL", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["BaselineVersion"]).values(
                [
                    {"id": 101, "version_code": "E2E-soft-del", "name": "软删基线", "status": 1, "node_count": 1, "v_count": 0, "p_count": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    {"id": 102, "version_code": "E2E-soft-lock", "name": "软删锁引用基线", "status": 1, "node_count": 1, "v_count": 0, "p_count": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 104, "version_code": "E2E-soft-ext", "name": "软删扩展引用基线", "status": 1, "node_count": 1, "v_count": 0, "p_count": 1, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["StandardNode"]).values(
                [
                    {"id": 111, "version_id": 101, "node_code": "A-1-1", "volume": 1, "seq": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "节点1", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    {"id": 112, "version_id": 102, "node_code": "A-1-1", "volume": 1, "seq": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "节点2", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                    {"id": 114, "version_id": 104, "node_code": "A-1-1", "volume": 1, "seq": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "节点4", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": False},
                ]
            ))
            conn.execute(sa.insert(m["ProjectBaselineLock"]).values(
                [
                    {"id": 121, "tenant_id": 1, "project_id": 31, "baseline_version_id": 101, "lock_version": 1, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    # 场景 3a：非测试企业含 is_deleted=1 锁版本引用测试基线版本 102
                    {"id": 122, "tenant_id": 2, "project_id": 32, "baseline_version_id": 102, "lock_version": 1, "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                ]
            ))
            conn.execute(sa.insert(m["TenantNodeExt"]).values(
                [
                    {"id": 131, "tenant_id": 3, "base_version_id": 101, "node_code": "A-1-E1", "volume": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "扩展1", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                    # 场景 3b：非测试企业含 is_deleted=1 扩展引用测试基线版本 104
                    {"id": 132, "tenant_id": 2, "base_version_id": 104, "node_code": "A-1-E2", "volume": 1, "category_code": "01", "stage_code": "01", "capture_mode": "P", "process_name": "扩展2", "status": 0, "uuid": uuid_lib.uuid4().hex, "is_deleted": True},
                ]
            ))

        with engine.begin() as conn:
            dataset, _missing = ri._fetch_dataset(conn, DB)
            plan = ri.build_reset_plan(dataset, seed_tables=seed_tables, prefixes=PREFIXES)
            assert plan.tenant_ids == (1, 3)
            assert plan.user_ids == (12,)
            assert plan.conflict_user_count == 1
            assert plan.baseline_version_ids == (101,)
            assert plan.conflict_baseline_version_count == 2
            deleted = ri.apply_deletes(conn, plan)
            assert deleted["plat_enterprise"] == 2
            assert deleted["biz_project"] == 2
            assert deleted["biz_tenant_member"] == 2
            assert deleted["sys_user"] == 1
            assert deleted["plat_node_baseline_version"] == 1

        with engine.connect() as conn:
            assert set(conn.execute(sa.text("SELECT id FROM plat_enterprise")).scalars()) == {2}
            assert set(conn.execute(sa.text("SELECT id FROM biz_project")).scalars()) == {32}
            assert set(conn.execute(sa.text("SELECT id FROM sys_user")).scalars()) == {13, 14}
            assert set(conn.execute(sa.text("SELECT id FROM biz_tenant_member")).scalars()) == {23, 25}
            assert set(conn.execute(sa.text("SELECT id FROM biz_project_member")).scalars()) == {42}
            assert set(conn.execute(sa.text("SELECT id FROM plat_node_baseline_version")).scalars()) == {102, 104}
            assert set(conn.execute(sa.text("SELECT id FROM plat_standard_node")).scalars()) == {112, 114}
            assert set(conn.execute(sa.text("SELECT id FROM biz_project_baseline_lock")).scalars()) == {122}
            assert set(conn.execute(sa.text("SELECT id FROM biz_tenant_node_ext")).scalars()) == {132}
    finally:
        engine.dispose()


# ---------------------------------------------------------------- T-0032 五表治理


def test_delete_steps_cover_five_new_tables_before_restricted_parents():
    """media/review/chunk/session/node 显式入列，且严格先于 RESTRICT 父行与现有父步骤。"""
    steps = list(ri.DELETE_STEPS)
    idx = {table: i for i, table in enumerate(steps)}
    new_tables = (
        "biz_evidence_disposal_record",
        "biz_evidence_archive_job",
        "biz_evidence_media",
        "biz_project_node_review",
        "biz_evidence_upload_chunk",
        "biz_evidence_upload_session",
        "biz_project_node",
    )
    for table in new_tables:
        assert table in idx
    for child, parent in (
        ("biz_evidence_disposal_record", "biz_evidence_media"),
        ("biz_evidence_disposal_record", "biz_project"),
        ("biz_evidence_archive_job", "biz_project"),
        ("biz_evidence_media", "biz_project_node"),
        ("biz_evidence_media", "biz_evidence_upload_session"),
        ("biz_evidence_media", "biz_project"),
        ("biz_project_node_review", "biz_project_node"),
        ("biz_project_node_review", "biz_project"),
        ("biz_evidence_upload_chunk", "biz_evidence_upload_session"),
        ("biz_evidence_upload_session", "biz_project"),
        ("biz_project_node", "biz_project"),
        ("biz_project_node", "biz_tenant_node_ext"),
        ("biz_project_node", "plat_standard_node"),
        ("biz_project_node", "plat_node_baseline_version"),
    ):
        assert idx[child] < idx[parent], (child, parent)
    for table in new_tables:
        assert idx[table] < idx["biz_project_baseline_lock"]
        assert idx[table] < idx["biz_project_member"]


def test_project_node_baseline_version_restrict_conflict_preserved(seed_tables):
    """未判定租户项目节点直接引用测试基线版本：跳过版本并保留冲突计数。"""
    dataset = make_dataset()
    dataset["biz_project_baseline_lock"] = [
        row for row in dataset["biz_project_baseline_lock"] if row["baseline_version_id"] != 101
    ]
    dataset["biz_tenant_node_ext"] = [
        row for row in dataset["biz_tenant_node_ext"] if row["base_version_id"] != 101
    ]
    dataset["biz_project_node"].append({
        "id": 143, "tenant_id": 2, "project_id": 32, "baseline_version_id": 101,
        "standard_node_id": 113, "tenant_node_ext_id": 132,
    })
    plan = make_plan(seed_tables, dataset)
    assert plan.baseline_version_ids == ()
    assert plan.conflict_baseline_version_count == 2  # 101(节点直接引用) + 102(锁引用)
    assert 101 not in plan.delete_ids["plat_node_baseline_version"]
    assert plan.delete_ids["plat_standard_node"] == ()
    assert plan.delete_ids["biz_project_node"] == (141,)  # 未判定租户节点 142/143 保留


def test_project_node_standard_node_restrict_conflict_preserved(seed_tables):
    """未判定租户项目节点经 standard_node 间接引用测试版本：同样保留版本/标准节点。"""
    dataset = make_dataset()
    dataset["biz_project_baseline_lock"] = [
        row for row in dataset["biz_project_baseline_lock"] if row["baseline_version_id"] != 101
    ]
    dataset["biz_tenant_node_ext"] = [
        row for row in dataset["biz_tenant_node_ext"] if row["base_version_id"] != 101
    ]
    dataset["plat_node_baseline_version"].append(
        {"id": 104, "version_code": "E2E-v104", "name": "E2E间接基线"}
    )
    dataset["plat_standard_node"].append(
        {"id": 114, "version_id": 104, "node_code": "A-1-1", "process_name": "节点4"}
    )
    dataset["biz_project_node"].append({
        "id": 143, "tenant_id": 2, "project_id": 32, "baseline_version_id": None,
        "standard_node_id": 114, "tenant_node_ext_id": 132,
    })
    plan = make_plan(seed_tables, dataset)
    assert plan.baseline_version_ids == (101,)
    assert plan.conflict_baseline_version_count == 2  # 102 + 104
    assert 104 not in plan.delete_ids["plat_node_baseline_version"]
    assert plan.delete_ids["plat_standard_node"] == (111,)
    assert 114 not in plan.delete_ids["plat_standard_node"]


def test_new_tables_reset_report_aggregate_only(seed_tables):
    """新增五表仅输出聚合计划/删除计数，不含行级标识或对象键。"""
    dataset = make_dataset()
    dataset["biz_evidence_upload_session"][0]["filename"] = "E2E-secret-filename.jpg"
    plan = make_plan(seed_tables, dataset)
    report = ri.build_reset_report(
        plan, environment="dev", database=DB, prefixes=PREFIXES,
        execute=True, deleted_counts=dict.fromkeys(ri.DELETE_STEPS, 1),
    )
    by_table = {entry["table"]: entry for entry in report["deletions"]}
    for table in (
        "biz_evidence_media", "biz_project_node_review", "biz_evidence_upload_chunk",
        "biz_evidence_upload_session", "biz_project_node",
    ):
        assert table in by_table
        assert set(by_table[table]) == {"table", "planned", "deleted"}
        assert by_table[table]["planned"] == 1
    blob = ri.render_json(report) + ri.render_table(report)
    for leaked in ("secret-object-key", "secret-unclassified-key", "E2E-secret-filename.jpg"):
        assert leaked not in blob, leaked
