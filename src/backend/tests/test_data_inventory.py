"""scripts/data_inventory.py 聚焦测试。

全部使用确定性虚构数据：不连接真实数据库、不读取任何环境文件；
通过 importlib 按路径加载脚本（scripts/ 非包），纯分类函数直接调用，
CLI 守卫经 monkeypatch 隔离后端配置，--help/导入纯度经子进程验证。
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "data_inventory.py"
SEED_DIR = REPO_ROOT / "src" / "backend" / "sql"

spec = importlib.util.spec_from_file_location("data_inventory", SCRIPT_PATH)
di = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = di  # dataclass 处理需经 sys.modules 反查模块
spec.loader.exec_module(di)

PREFIXES = ("E2E", "ADR", "R2")


@pytest.fixture(scope="module")
def seed_tables():
    """真实版本化种子期望（仓库内 JSON，确定性）。"""
    return di.load_seed_tables(SEED_DIR)


def build(dataset, seed_tables, prefixes=PREFIXES, **kwargs):
    return di.build_report(
        dataset,
        seed_tables=seed_tables,
        prefixes=prefixes,
        environment=kwargs.pop("environment", "dev"),
        database=kwargs.pop("database", "wdgc_supervision_test"),
        **kwargs,
    )


def table_of(report, name):
    return next(t for t in report["tables"] if t["table"] == name)


# ---------------------------------------------------------------- 种子计数


def test_nested_seed_counting_recursive(seed_tables):
    """sys_menu/sys_dept 嵌套 children 递归计数；期望数与种子文件事实一致。"""
    assert seed_tables["sys_menu"].expected == 191  # 13 顶层 + 递归子节点
    assert seed_tables["sys_dept"].expected == 1
    assert seed_tables["sys_user"].expected == 3
    assert seed_tables["sys_user_roles"].expected == 3
    # sys_user_roles 种子按数组顺序解析为自然键，不假设数据库自增 ID
    assert seed_tables["sys_user_roles"].keys == {("super", "SUPER_ADMIN"): 1, ("admin", "ADMIN"): 1, ("user", "USER"): 1}


def test_nested_seed_counting_synthetic(tmp_path):
    """合成三层嵌套树：计数必须递归而非只数顶层。"""
    tree = [
        {"name": "根", "code": "ROOT", "children": [
            {"name": "子1", "code": "C1", "children": [{"name": "孙1", "code": "G1"}]},
            {"name": "子2", "code": "C2"},
        ]},
    ]
    (tmp_path / "sys_dept.json").write_text(json.dumps(tree, ensure_ascii=False), encoding="utf-8")
    seeds = di.load_seed_tables(tmp_path)
    assert seeds["sys_dept"].expected == 4
    assert ("G1",) in seeds["sys_dept"].keys


def test_seed_vs_runtime_rows(seed_tables):
    """种子行与运行时行区分：整表不得都称为种子。"""
    dataset = {
        "sys_user": [
            {"id": 11, "username": "super", "name": "超级管理员"},
            {"id": 12, "username": "admin", "name": "管理员"},
            {"id": 13, "username": "user", "name": "普通用户"},
            {"id": 14, "username": "manual_op", "name": "手工账号"},
        ]
    }
    report = build(dataset, seed_tables)
    t = table_of(report, "sys_user")
    assert t["system_seed"] == {"expected": 3, "matched": 3, "missing": 0}
    assert t["test_data"]["count"] == 0
    assert t["unclassified"]["count"] == 1
    assert t["unclassified"]["by_reason"] == {"no_positive_baseline_signal": 1}


def test_seed_missing_and_db_id_irrelevant(seed_tables):
    """库内自增 ID 与种子顺序无关：按自然键匹配；缺失种子如实报告。"""
    dataset = {
        "sys_user": [
            {"id": 900, "username": "super", "name": "超级管理员"},
            {"id": 901, "username": "user", "name": "普通用户"},
        ]
    }
    t = table_of(build(dataset, seed_tables), "sys_user")
    assert t["system_seed"] == {"expected": 3, "matched": 2, "missing": 1}


def test_menu_seed_multiset_with_duplicate_keys(seed_tables):
    """sys_menu 种子含重复权限键（AI 菜单双挂）：多重集匹配，整表回放 matched=191。"""
    with open(SEED_DIR / "sys_menu.json", encoding="utf-8") as f:
        nodes = di.flatten_seed_nodes(json.load(f))
    rows = [
        {
            "id": i + 1,
            "parent_id": None,
            "route_name": n.get("route_name"),
            "permission": n.get("permission"),
            "name": n.get("name"),
            "title": n.get("title"),
        }
        for i, n in enumerate(nodes)
    ]
    rows.append({"id": 999, "parent_id": None, "route_name": "E2EProbe", "permission": None, "name": "探针", "title": "探针"})
    t = table_of(build({"sys_menu": rows}, seed_tables), "sys_menu")
    assert t["system_seed"] == {"expected": 191, "matched": 191, "missing": 0}
    assert t["test_data"]["count"] == 1
    assert t["test_data"]["by_prefix"] == {"E2E": 1}


# ---------------------------------------------------------------- 测试前缀


def test_e2e_adr_r2_prefix_facts(seed_tables):
    """默认前缀覆盖既有 E2E/ADR/R2 测试事实，大小写不敏感。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E验收企业", "enterprise_code": "ENT-AAAA0001"},
            {"id": 2, "name": "ADR试点企业", "enterprise_code": "ENT-AAAA0002"},
            {"id": 3, "name": "R2锁-abc123", "enterprise_code": "R2LOCK-abc123"},
            {"id": 4, "name": "r2版本-def456", "enterprise_code": "ENT-AAAA0004"},
        ],
        "sys_user": [{"id": 5, "username": "adr_member1", "name": "ADR成员"}],
    }
    report = build(dataset, seed_tables)
    ent = table_of(report, "plat_enterprise")
    assert ent["test_data"]["count"] == 4
    assert ent["unclassified"]["count"] == 0
    assert ent["test_data"]["by_prefix"] == {"E2E": 1, "ADR": 1, "R2": 2}
    assert table_of(report, "sys_user")["test_data"]["by_basis"] == {"direct_prefix": 1}


def test_overlapping_prefixes_no_double_count(seed_tables):
    """重叠前缀一行只计一次，by_prefix 按最长归属且分项和恒等于总数。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E-TEST甲", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "E2E乙", "enterprise_code": "ENT-2"},
            {"id": 3, "name": "E2E-TEST丙", "enterprise_code": "ENT-3"},
        ]
    }
    t = table_of(build(dataset, seed_tables, prefixes=("E2E", "E2E-TEST")), "plat_enterprise")
    assert t["test_data"]["count"] == 3
    assert t["test_data"]["by_prefix"] == {"E2E-TEST": 2, "E2E": 1}
    assert sum(t["test_data"]["by_prefix"].values()) == t["test_data"]["count"]


def test_cli_prefix_defaults_and_repeatable():
    """CLI 前缀可重复传入并追加到默认前缀（去重保序）。"""
    args = di.build_parser().parse_args(["--test-prefix", "Foo", "--test-prefix", "E2E", "--test-prefix", "Foo"])
    assert di.resolve_prefixes(args.test_prefix) == ("E2E", "ADR", "R2", "Foo")
    assert di.resolve_prefixes([]) == ("E2E", "ADR", "R2")


def test_validate_prefixes_rejects_empty():
    """空/纯空白前缀会匹配任意字符串，必须 fail closed；合法前缀去空白去重。"""
    for bad in ("", "   ", "\t"):
        with pytest.raises(di.InventoryError):
            di.validate_prefixes([bad])
        with pytest.raises(di.InventoryError):
            di.resolve_prefixes([bad])
    assert di.validate_prefixes([" E2E ", "E2E", "ADR"]) == ("E2E", "ADR")


def test_build_report_rejects_empty_prefix(seed_tables):
    with pytest.raises(di.InventoryError):
        build({"sys_user": []}, seed_tables, prefixes=("",))


def test_main_empty_prefix_fails_before_backend(monkeypatch):
    def forbidden_loader():
        raise AssertionError("前缀校验失败前不得加载后端/连接")

    monkeypatch.setattr(di, "_load_backend", forbidden_loader)
    assert di.main(["--test-prefix", ""]) == 2
    assert di.main(["--test-prefix", "  "]) == 2


# ---------------------------------------------------------------- 链路与未判定


def test_tenant_chain_classification(seed_tables):
    """biz_* 经 tenant_id 可靠关联：测试企业→测试；未判定企业→未判定；直接前缀优先。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E企业", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "隔离-A", "enterprise_code": "ENT-2"},  # 无已知前缀的测试命名
        ],
        "biz_project": [
            {"id": 11, "tenant_id": 1, "name": "基坑项目", "project_code": "P-1"},
            {"id": 12, "tenant_id": 2, "name": "E2E项目", "project_code": "P-2"},
            {"id": 13, "tenant_id": 2, "name": "主体项目", "project_code": "P-3"},
        ],
        "biz_tenant_member": [
            {"id": 21, "tenant_id": 1, "user_id": 31, "emp_no": None},
            {"id": 22, "tenant_id": 2, "user_id": 32, "emp_no": "ADR-007"},
            {"id": 23, "tenant_id": 2, "user_id": 33, "emp_no": None},
        ],
        "biz_tenant_owner": [{"id": 41, "tenant_id": 1}, {"id": 42, "tenant_id": 2}],
        "biz_tenant_admin": [{"id": 51, "tenant_id": 2}],
        "biz_project_member": [{"id": 61, "tenant_id": 1}],
        "biz_project_member_hazard": [{"id": 71, "tenant_id": 2}],
    }
    report = build(dataset, seed_tables)
    project = table_of(report, "biz_project")
    assert project["test_data"]["count"] == 2  # 租户链路 1 + 直接前缀 1
    assert project["test_data"]["by_basis"] == {"tenant_chain": 1, "direct_prefix": 1}
    assert project["unclassified"]["count"] == 1
    assert project["unclassified"]["by_reason"] == {"tenant_unclassified": 1}
    member = table_of(report, "biz_tenant_member")
    assert member["test_data"]["by_basis"] == {"tenant_chain": 1, "direct_prefix": 1}
    assert member["unclassified"]["count"] == 1
    assert table_of(report, "biz_tenant_owner")["test_data"]["count"] == 1
    assert table_of(report, "biz_tenant_admin")["unclassified"]["count"] == 1
    assert table_of(report, "biz_project_member_hazard")["unclassified"]["count"] == 1


def test_sys_user_membership_chain(seed_tables):
    """核心身份表：非种子用户经 biz_tenant_member 属于测试企业→测试；否则未判定。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E企业", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "兜底-A", "enterprise_code": "ENT-2"},
        ],
        "sys_user": [
            {"id": 31, "username": "probe_a", "name": "探针甲"},
            {"id": 32, "username": "probe_b", "name": "探针乙"},
            {"id": 33, "username": "lonely", "name": "无归属"},
        ],
        "biz_tenant_member": [
            {"id": 21, "tenant_id": 1, "user_id": 31, "emp_no": None},
            {"id": 22, "tenant_id": 2, "user_id": 32, "emp_no": None},
        ],
    }
    t = table_of(build(dataset, seed_tables), "sys_user")
    assert t["test_data"]["count"] == 1
    assert t["test_data"]["by_basis"] == {"membership_chain": 1}
    assert t["unclassified"]["count"] == 2


def test_user_roles_seed_pair_and_chain(seed_tables):
    """sys_user_roles：种子对经用户名/角色码解析（DB 自增 ID 任意）；测试用户→测试。"""
    dataset = {
        "sys_user": [
            {"id": 101, "username": "super", "name": "超级管理员"},
            {"id": 102, "username": "admin", "name": "管理员"},
            {"id": 103, "username": "user", "name": "普通用户"},
            {"id": 109, "username": "adr_x", "name": "ADR成员"},
            {"id": 110, "username": "plain", "name": "普通人"},
        ],
        "sys_role": [
            {"id": 201, "code": "SUPER_ADMIN", "name": "超级管理员"},
            {"id": 202, "code": "ADMIN", "name": "管理员"},
            {"id": 203, "code": "USER", "name": "普通用户"},
        ],
        "sys_user_roles": [
            {"user_id": 101, "role_id": 201},
            {"user_id": 102, "role_id": 202},
            {"user_id": 103, "role_id": 203},
            {"user_id": 109, "role_id": 201},
            {"user_id": 110, "role_id": 203},
        ],
    }
    report = build(dataset, seed_tables)
    t = table_of(report, "sys_user_roles")
    assert t["system_seed"] == {"expected": 3, "matched": 3, "missing": 0}
    assert t["test_data"]["by_basis"] == {"user_chain": 1}
    assert t["unclassified"]["count"] == 1


def test_unclassified_never_forced_into_baseline(seed_tables):
    """无已知前缀的测试命名（隔离-A/兜底-A/并发移交）→ 未判定；业务基线恒为 0。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "隔离-A", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "兜底-A", "enterprise_code": "ENT-2"},
            {"id": 3, "name": "并发移交", "enterprise_code": "ENT-3"},
            {"id": 4, "name": "杭州某监理有限公司", "enterprise_code": "ENT-4"},
        ]
    }
    report = build(dataset, seed_tables)
    ent = table_of(report, "plat_enterprise")
    assert ent["test_data"]["count"] == 0
    assert ent["unclassified"]["count"] == 4
    assert all(t["business_baseline"]["count"] == 0 for t in report["tables"])
    # 口径声明：未命中前缀不等于业务基线
    assert any("未命中前缀不等于业务基线" in note for note in report["notes"])


def test_missing_table_reported(seed_tables):
    """缺表（如旧库无 biz_*）如实列出，不伪造计数。"""
    report = build({"sys_user": []}, seed_tables, missing_tables=["biz_project"])
    assert report["missing_tables"] == ["biz_project"]
    assert table_of(report, "biz_project")["present"] is False
    assert table_of(report, "sys_user")["present"] is True


def test_missing_seed_table_reports_expected(seed_tables):
    """缺表但有版本化种子：expected=种子期望、matched=0、missing=expected。"""
    report = build({"plat_enterprise": []}, seed_tables, missing_tables=["sys_user"])
    t = table_of(report, "sys_user")
    assert t["present"] is False
    assert t["system_seed"] == {"expected": 3, "matched": 0, "missing": 3}
    # 无种子的缺表期望仍为 0
    t2 = table_of(report, "biz_project")
    assert t2["system_seed"] == {"expected": 0, "matched": 0, "missing": 0}


def test_report_totals_consistent(seed_tables):
    """每表：总数 = 种子匹配 + 测试 + 基线 + 未判定。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E企业", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "隔离-A", "enterprise_code": "ENT-2"},
        ],
        "sys_user": [
            {"id": 1, "username": "super", "name": "超级管理员"},
            {"id": 2, "username": "adr_t", "name": "ADR成员"},
            {"id": 3, "username": "someone", "name": "某人"},
        ],
        "biz_tenant_member": [{"id": 1, "tenant_id": 1, "user_id": 3, "emp_no": None}],
    }
    report = build(dataset, seed_tables)
    for t in report["tables"]:
        if not t["present"]:
            continue
        total = t["system_seed"]["matched"] + t["test_data"]["count"] + t["business_baseline"]["count"] + t["unclassified"]["count"]
        assert t["total"] == total, t["table"]


# ---------------------------------------------------------------- 生产保护与输出安全


@pytest.mark.parametrize(
    ("env", "allow", "db", "ok"),
    [
        ("dev", False, "wdgc_supervision_test", True),
        ("dev", True, "wdgc_supervision_test", True),
        ("dev", False, "wdgc_supervision", False),  # dev 误指生产名
        ("dev", False, "other_db", False),
        ("prod", False, "wdgc_supervision", False),  # 缺 --allow-production
        ("prod", True, "wdgc_supervision_test", False),  # 生产环境名不符
        ("prod", True, "wdgc_supervision", True),
        ("staging", False, "wdgc_supervision_test", False),  # 未知环境 fail closed
        ("production", True, "wdgc_supervision", False),
    ],
)
def test_target_guard_fail_closed(env, allow, db, ok):
    if ok:
        di.ensure_target_allowed(env, allow, db, "mysql")
    else:
        with pytest.raises(di.InventoryError):
            di.ensure_target_allowed(env, allow, db, "mysql")


def test_target_guard_rejects_non_mysql():
    with pytest.raises(di.InventoryError):
        di.ensure_target_allowed("dev", False, "wdgc_supervision_test", "sqlite")


def test_main_prod_without_flag_fails_before_connect(monkeypatch, capsys):
    """CLI 生产保护（R-M1）：未显式 --allow-production 时在 _load_backend 前直接拒绝，不读 env 也不连库。"""

    def forbidden_loader():
        raise AssertionError("缺失 --allow-production 时不得加载后端配置或创建连接")

    monkeypatch.setattr(di, "_load_backend", forbidden_loader)
    assert di.main(["--env", "prod"]) == 2
    assert "--allow-production" in capsys.readouterr().err


def test_cli_prod_without_flag_fails_before_backend_subprocess():
    """真实子进程边界：--env prod 缺 --allow-production 时应明确报错提示参数，而非报配置/导入异常。"""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--env", "prod"],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 2
    assert "--allow-production" in proc.stderr


def test_build_script_sync_engine_forces_echo_false(capsys):
    """回归 R-M2：即便 Settings.DATABASE_ECHO=True，脚本同步引擎也必须显式禁用 SQL echo 且不触 app.core.database。"""
    import types

    import sqlalchemy as sa

    fake_settings = types.SimpleNamespace(
        DB_URI="sqlite:///:memory:",
        DATABASE_ECHO=True,
        ECHO_POOL=True,
        POOL_RECYCLE=1800,
    )
    engine = di.build_script_sync_engine(fake_settings)
    try:
        assert engine.echo is False
        assert getattr(engine.pool, "_echo", False) is False
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT 1")).scalar_one() == 1
        assert capsys.readouterr().out == ""
    finally:
        engine.dispose()


def test_output_contains_no_sensitive_detail(seed_tables):
    """JSON 与表格输出：无企业名/用户名/ID/手机号/密钥/行级数据/连接串。"""
    dataset = {
        "plat_enterprise": [
            {"id": 8801, "name": "E2E机密企业甲", "enterprise_code": "ENT-SECRET1"},
            {"id": 8802, "name": "隔离-A", "enterprise_code": "ENT-PLAIN2"},
        ],
        "sys_user": [
            {"id": 8803, "username": "e2e_secret_user", "name": "张三"},
            {"id": 8804, "username": "manual_wang", "name": "王五"},
        ],
        "biz_tenant_member": [{"id": 8805, "tenant_id": 8801, "user_id": 8803, "emp_no": "ADR-工号-1"}],
    }
    report = build(dataset, seed_tables)
    blob = di.render_json(report) + di.render_table(report)
    for leaked in ("E2E机密企业甲", "ENT-SECRET1", "ENT-PLAIN2", "e2e_secret_user", "张三", "王五",
                   "manual_wang", "ADR-工号-1", "8801", "8803", "mysql", "password", "pymysql"):
        assert leaked not in blob, leaked
    # 递归断言：报告任何层级都不含行级键
    def walk(node):
        if isinstance(node, dict):
            assert "rows" not in node and "id" not in node
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(report)


def test_sanitize_error_hides_password():
    raw = 'pymysql.err.OperationalError: (2003, "Can\'t connect") mysql+pymysql://inv:Sup3rSecret@db.internal:3306/x'
    out = di.sanitize_error(raw, ["Sup3rSecret"])
    assert "Sup3rSecret" not in out  # 密码字面量
    assert "db.internal" not in out  # 主机
    assert "mysql+pymysql" not in out  # scheme
    assert "://" not in out  # 整条 URL 已抹除
    assert "inv" not in out  # 用户名


def test_main_env_selects_backend_profile(monkeypatch, capsys):
    """回归：--env 必须在加载后端配置前写入 ENVIRONMENT，prod 显式选择 prod 配置。"""
    import os
    import types

    seen: dict[str, str | None] = {}
    fake_settings = types.SimpleNamespace(
        DATABASE_NAME="wdgc_supervision", DATABASE_TYPE="mysql", DATABASE_PASSWORD="x"
    )
    fake_engine = types.SimpleNamespace(dispose=lambda: None)

    def fake_loader():
        seen["environment"] = os.environ.get("ENVIRONMENT")
        return fake_settings, lambda: fake_engine

    monkeypatch.setitem(os.environ, "ENVIRONMENT", "dev")  # 进程环境残留不得覆盖显式 --env
    monkeypatch.setattr(di, "_load_backend", fake_loader)
    monkeypatch.setattr(di, "_fetch_dataset", lambda engine, db: ({}, []))

    assert di.main(["--env", "prod", "--allow-production"]) == 0
    assert seen["environment"] == "prod"

    seen.clear()
    monkeypatch.setitem(os.environ, "ENVIRONMENT", "prod")
    fake_settings.DATABASE_NAME = "wdgc_supervision_test"
    assert di.main(["--env", "dev"]) == 0
    assert seen["environment"] == "dev"
    capsys.readouterr()  # 吞掉报告输出


# ---------------------------------------------------------------- CLI 纯度


def test_help_exits_without_env_or_db():
    """--help 直接退出：不加载环境文件、不连接数据库。"""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--help"],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0
    assert "--allow-production" in proc.stdout
    assert "--test-prefix" in proc.stdout


def test_module_import_purity():
    """导入脚本模块不引入 backend 配置/数据库驱动（纯分类函数可独立使用）。"""
    code = (
        "import importlib.util, sys;"
        f"spec = importlib.util.spec_from_file_location('data_inventory', {str(SCRIPT_PATH)!r});"
        "m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m;"
        "spec.loader.exec_module(m);"
        "assert 'app.config.setting' not in sys.modules, 'import 不得加载环境配置';"
        "assert 'sqlalchemy' not in sys.modules, 'import 不得加载数据库驱动';"
        "assert 'pymysql' not in sys.modules"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------- 2a6fb39 新增表与配置矩阵适配


def test_identity_closure_and_b1_tables_classified(seed_tables):
    """覆盖 sys_user_wx_binding（不取 openid）与 B1 节点库 4 表分类链路。"""
    wx_spec = di.SPECS_BY_TABLE["sys_user_wx_binding"]
    assert "openid" not in wx_spec.fetch_columns
    assert "unionid" not in wx_spec.fetch_columns

    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E企业", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "隔离-A", "enterprise_code": "ENT-2"},
        ],
        "sys_user": [
            {"id": 11, "username": "adr_u1", "name": "ADR用户"},
            {"id": 12, "username": "plain_u2", "name": "普通用户"},
        ],
        "sys_user_wx_binding": [
            {"id": 21, "user_id": 11},   # user_chain
            {"id": 22, "user_id": 12},   # user_unclassified
            {"id": 23, "user_id": 999},  # user_missing
        ],
        "plat_node_baseline_version": [
            {"id": 31, "version_code": "E2E-v1", "name": "测试版本"},
            {"id": 32, "version_code": "2026-11-30-v1", "name": "正式基线"},
        ],
        "plat_standard_node": [
            {"id": 41, "version_id": 31, "node_code": "A-1-1", "process_name": "常规工序"},     # version_chain
            {"id": 42, "version_id": 32, "node_code": "A-1-2", "process_name": "E2E测试工序"},  # direct_prefix
            {"id": 43, "version_id": 32, "node_code": "A-1-3", "process_name": "基坑支护"},     # version_unclassified
            {"id": 44, "version_id": 999, "node_code": "A-1-4", "process_name": "孤儿节点"},    # version_missing
        ],
        "biz_tenant_node_ext": [
            {"id": 51, "tenant_id": 1, "base_version_id": 32, "node_code": "A-1-E1", "process_name": "扩展"},
            {"id": 52, "tenant_id": 2, "base_version_id": 32, "node_code": "A-1-E2", "process_name": "E2E扩展"},
            {"id": 53, "tenant_id": 2, "base_version_id": 32, "node_code": "A-1-E3", "process_name": "常规扩展"},
        ],
        "biz_project_baseline_lock": [
            {"id": 61, "tenant_id": 1, "baseline_version_id": 32},
            {"id": 62, "tenant_id": 2, "baseline_version_id": 32},
        ],
    }
    report = di.build_report(
        dataset, seed_tables=seed_tables, prefixes=di.DEFAULT_TEST_PREFIXES,
        environment="dev", database="wdgc_supervision_test",
    )
    by_name = {t["table"]: t for t in report["tables"]}

    assert by_name["sys_user_wx_binding"]["test_data"]["count"] == 1
    assert by_name["sys_user_wx_binding"]["test_data"]["by_basis"] == {"user_chain": 1}
    assert by_name["sys_user_wx_binding"]["unclassified"]["by_reason"] == {
        "user_unclassified": 1,
        "user_missing": 1,
    }
    assert by_name["plat_node_baseline_version"]["test_data"]["count"] == 1
    assert by_name["plat_node_baseline_version"]["unclassified"]["count"] == 1
    assert by_name["plat_standard_node"]["test_data"]["by_basis"] == {"version_chain": 1, "direct_prefix": 1}
    assert by_name["plat_standard_node"]["unclassified"]["by_reason"] == {
        "version_unclassified": 1,
        "version_missing": 1,
    }
    assert by_name["biz_tenant_node_ext"]["test_data"]["by_basis"] == {"tenant_chain": 1, "direct_prefix": 1}
    assert by_name["biz_tenant_node_ext"]["unclassified"]["count"] == 1
    assert by_name["biz_project_baseline_lock"]["test_data"]["count"] == 1
    assert by_name["biz_project_baseline_lock"]["unclassified"]["count"] == 1

    table_text = di.render_table(report)
    wx_line = next(line for line in table_text.splitlines() if line.startswith("sys_user_wx_binding"))
    assert "0/0/0" not in wx_line and "-" in wx_line


def test_dual_environment_design_doc_covers_all_settings_fields():
    """回归：双环境配置结构设计矩阵必须覆盖后端 Settings 全部配置字段（含 T-04 端策略/防暴破字段）。"""
    from app.config.setting import Settings

    design_doc = (REPO_ROOT / "docs" / "03-architecture" / "dual-environment-configuration-design.md").read_text(
        encoding="utf-8"
    )
    missing = [name for name in sorted(Settings.model_fields) if name not in design_doc]
    assert not missing, f"双环境配置设计文档遗漏 Settings 字段: {missing}"


# ---------------------------------------------------------------- T-0032 五表治理


T0032_TABLES = (
    "biz_project_node",
    "biz_project_node_review",
    "biz_evidence_upload_session",
    "biz_evidence_upload_chunk",
    "biz_evidence_media",
    "biz_evidence_archive_job",
    "biz_evidence_disposal_record",
)


def test_t0032_five_tables_in_specs_and_tenant_chain():
    """T-0032 五表与 T-0036 两表均纳入盘点规格与 tenant_id 链，且不读取内部路径/物理键字段。"""
    for name in T0032_TABLES:
        spec = di.SPECS_BY_TABLE[name]
        assert spec.domain == "business"
        assert spec.chain == "tenant_id"
        assert "id" in spec.fetch_columns
        assert "tenant_id" in spec.fetch_columns
        assert name in di._TENANT_CHAIN_TABLES
    assert "object_key" not in di.SPECS_BY_TABLE["biz_evidence_media"].fetch_columns
    assert "version_id" not in di.SPECS_BY_TABLE["biz_evidence_media"].fetch_columns
    assert "temp_path" not in di.SPECS_BY_TABLE["biz_evidence_upload_session"].fetch_columns
    assert "package_path" not in di.SPECS_BY_TABLE["biz_evidence_archive_job"].fetch_columns
    assert "attachment_storage_path" not in di.SPECS_BY_TABLE["biz_evidence_disposal_record"].fetch_columns
    assert "approver_name" not in di.SPECS_BY_TABLE["biz_evidence_disposal_record"].fetch_columns


def test_t0032_five_tables_classified_via_tenant_chain(seed_tables):
    """测试企业链→test_data、未判定企业链→unclassified；输出不含行级明细。"""
    dataset = {
        "plat_enterprise": [
            {"id": 1, "name": "E2E企业", "enterprise_code": "ENT-1"},
            {"id": 2, "name": "未判定企业乙", "enterprise_code": "ENT-2"},
        ],
        "biz_project_node": [
            {"id": 11, "tenant_id": 1, "node_code": "E2E-SECRET-NODE"},
            {"id": 12, "tenant_id": 2, "node_code": "隔离节点"},
        ],
        "biz_project_node_review": [
            {"id": 21, "tenant_id": 1, "content": "E2E评审内容"},
            {"id": 22, "tenant_id": 2, "content": "隔离评审内容"},
        ],
        "biz_evidence_upload_session": [
            {"id": 31, "tenant_id": 1, "filename": "E2E-秘密附件.jpg"},
            {"id": 32, "tenant_id": 2, "filename": "隔离附件.jpg"},
        ],
        "biz_evidence_upload_chunk": [
            {"id": 41, "tenant_id": 1},
            {"id": 42, "tenant_id": 2},
        ],
        "biz_evidence_media": [
            {"id": 51, "tenant_id": 1, "object_key": "E2E-secret-object-key"},
            {"id": 52, "tenant_id": 2, "object_key": "隔离对象键"},
        ],
        "biz_evidence_archive_job": [
            {"id": 61, "tenant_id": 1, "project_id": 1},
            {"id": 62, "tenant_id": 2, "project_id": 2},
        ],
        "biz_evidence_disposal_record": [
            {"id": 71, "tenant_id": 1, "project_id": 1, "media_id": 51},
            {"id": 72, "tenant_id": 2, "project_id": 2, "media_id": 52},
        ],
    }
    report = build(dataset, seed_tables)
    for name in T0032_TABLES:
        t = table_of(report, name)
        assert t["present"] is True
        assert t["total"] == 2
        assert t["test_data"]["count"] == 1
        assert t["test_data"]["by_basis"] == {"tenant_chain": 1}
        assert t["unclassified"]["count"] == 1
        assert t["unclassified"]["by_reason"] == {"tenant_unclassified": 1}
        assert t["business_baseline"]["count"] == 0
    blob = di.render_json(report) + di.render_table(report)
    for leaked in (
        "E2E企业", "未判定企业乙", "ENT-1", "ENT-2", "E2E-SECRET-NODE", "隔离节点",
        "E2E评审内容", "隔离评审内容", "E2E-秘密附件.jpg", "隔离附件.jpg",
        "E2E-secret-object-key", "隔离对象键",
    ):
        assert leaked not in blob, leaked
