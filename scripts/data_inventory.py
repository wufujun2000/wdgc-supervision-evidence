#!/usr/bin/env python3
"""只读数据盘点脚本（开发测试治理，见 docs/03-architecture/environment-isolation-and-production-initialization.md §6.1）。

分类契约
========
每行归入且仅归入以下一类（按优先级判定）：

1. ``system_seed``：与版本化种子（``src/backend/sql/*.json``，嵌套 ``children``
   递归展开计数）按**稳定自然键多重集**匹配成功的行。报告期望数(expected)/
   匹配数(matched)/缺失数(missing)，不假设数据库自增 ID；
   ``sys_user_roles`` 种子的 user_id/role_id 按种子文件数组顺序解析为
   (username, role_code) 自然键后与库内行比对。
   Alembic 口径：迁移 d4e5f6a7b8c9 / f6a7b8c9d0e1 / f2a3b4c5d6e7 的 sys_menu 数据与种子 JSON
   双轨同源，期望数以 JSON 为准、不重复计数；迁移 e5f6a7b8c9d0 的存量映射
   （初始 Owner/Admin）无法与运行时行逐行区分，随所在表按 tenant_id 链路
   同口径分类，不伪造逐行精确匹配。
2. ``test_data``：任一指定字段以已知测试前缀开头（大小写不敏感；默认
   E2E/ADR/R2 来自既有自动化测试事实，可经 ``--test-prefix`` 追加），或经可靠链路
   关联到测试数据（biz_* 行 tenant_id → 测试企业；sys_user 经 biz_tenant_member
   属于测试企业；sys_user_roles/sys_user_wx_binding 的用户或角色为测试；
   plat_standard_node 的 version_id → 测试基线版本）。一行命中多个重叠前缀
   只计一次；by_prefix 按最长前缀归属（同长取字典序小者），分项之和恒等于总数。
   仅识别命中已知前缀的数据；测试企业命名并不统一带前缀，未命中不等于业务基线。
3. ``business_baseline``：虽然 ADR-002/B1 与身份闭环已落盘，但当前 schema 仍无
   ``data_origin`` 等来源标识，没有任何行能被程序化可靠归因为业务基线；该桶恒为 0，
   是口径结果而非数据结论。
4. ``unclassified``：以上皆不命中的行（含未使用已知前缀的 E2E/ADR/身份闭环/B1
   测试数据、无种子匹配的系统表新增行），按原因细分单列，绝不强行归入业务基线。

注：``plat_owner_transfer_audit`` 与 ``plat_identity_audit`` 为 append-only 审计表，
不纳入业务清理统计范围；``sys_user_wx_binding`` 只读取 ``id, user_id`` 用于关联分类，
绝不读取 ``openid`` / ``unionid``。

只读与安全
==========
- 默认 ``--env dev``，仅允许库名 ``wdgc_supervision_test``；``--env prod`` 必须
  同时显式 ``--allow-production`` 且库名为 ``wdgc_supervision``，否则 fail closed。
- 连接仅在真实盘点路径创建（复用 backend Settings 并构造显式 ``echo=False`` 的同步引擎）；
  连接后先核对 ``SELECT DATABASE()``，再 ``SET SESSION TRANSACTION READ ONLY``；
  全部查询为硬编码标识符的 SELECT 与 information_schema 元数据查询，
  无任意 SQL、写操作、迁移或初始化。
- 仅统计 ``is_deleted = 0`` 的有效行（无软删除列的关联表全量统计）。
- 输出仅环境、库名、表名、分类与聚合计数；自然键字段仅在内存中用于分类，
  不输出企业名、用户名、ID、手机号、密钥或行级数据；错误信息经脱敏，
  不含密码或连接串。
- ``--help`` 与纯分类函数不加载环境文件、不连接数据库。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "src" / "backend"
SEED_DIR = BACKEND_DIR / "sql"

DEV_DATABASE_NAME = "wdgc_supervision_test"
PROD_DATABASE_NAME = "wdgc_supervision"

# 默认测试前缀（大小写不敏感），来源为仓库既有测试事实：
# - E2E：手工/浏览器 E2E 探针及 test_input_domain_boundaries.py 的 "E2E"/"e2e_user"/"E2E角色"
# - ADR：ADR-001 验收测试 test_tenant_adr001.py 的 "adr_" 账号与 "ADR成员"
# - R2 ：真实 MySQL 行锁测试 test_tenant_mysql_round2.py 的 "R2锁-"/"R2LOCK-"/"r2lock_" 等
DEFAULT_TEST_PREFIXES: tuple[str, ...] = ("E2E", "ADR", "R2")

CAT_SEED = "system_seed"
CAT_TEST = "test_data"
CAT_BASELINE = "business_baseline"
CAT_UNCLASSIFIED = "unclassified"

REPORT_VERSION = 1

# 报告口径说明（静态事实，随报告输出，不逐行伪造精确性）
REPORT_NOTES: tuple[str, ...] = (
    "仅统计 is_deleted=0 的有效行；sys_user_roles 等无软删除列的关联表全量统计。",
    "system_seed 按版本化种子文件(sql/*.json)自然键多重集匹配；sys_menu/sys_dept 嵌套 children 已递归展开计数。",
    "Alembic 迁移 d4e5f6a7b8c9/f6a7b8c9d0e1/f2a3b4c5d6e7 的 sys_menu 数据与种子 JSON 双轨同源，期望数以 JSON 为准，不重复计数。",
    "Alembic 迁移 e5f6a7b8c9d0 的存量映射(初始 Owner/Admin)无法与运行时行逐行区分，按 tenant_id 链路同口径分类。",
    "已覆盖身份闭环(a7b8c9d0e1f2)、B1 节点库(b7c8d9e0f1a2/d0e1f2a3b4c5)、T-0032 节点/批注/上传会话/分片/媒体五表"
    "及 T-0036 合规归档任务/到期销毁台账两表；"
    "plat_owner_transfer_audit/plat_identity_audit 为 append-only 审计表不纳入清理统计。",
    "当前 schema 仍无 data_origin 等来源标识，非种子且未命中测试前缀的行无法程序化归因，"
    "全部计入 unclassified；business_baseline 恒为 0 是口径结果而非数据结论。",
    "测试数据仅识别命中已知前缀(默认 E2E/ADR/R2 及 --test-prefix 追加项)的行；部分测试命名不带默认前缀"
    "(如“隔离-A”“兜底-A”“ICBIND-”/“B1MY-”等)，未命中前缀不等于业务基线，一律列入 unclassified，可用 --test-prefix 补充后重新盘点。",
    "输出仅聚合计数；自然键字段仅在内存中用于分类，不输出企业名、用户名、ID、手机号、openid、密钥或行级数据。",
)


class InventoryError(Exception):
    """盘点失败（fail closed）；消息不得包含密码或连接串。"""


@dataclass(frozen=True)
class TableSpec:
    """单表盘点规格（标识符全部硬编码，不接受外部输入）。"""

    table: str
    domain: str  # "system" | "business"
    fetch_columns: tuple[str, ...]
    seed_file: bool = False
    key_fields: tuple[str, ...] = ()  # 种子自然键（sys_menu 为特殊提取）
    prefix_fields: tuple[str, ...] = ()  # 测试前缀匹配字段
    chain: str = "none"  # none | self_tenant | tenant_id | user_membership | user_role_pair | user_id | self_version | version_id
    soft_delete: bool = True


TABLE_SPECS: tuple[TableSpec, ...] = (
    # ---- 系统种子表（sql/*.json 有版本化种子）----
    TableSpec("sys_dept", "system", ("id", "code", "name"), seed_file=True,
              key_fields=("code",), prefix_fields=("name", "code")),
    TableSpec("sys_dict_type", "system", ("id", "dict_type", "dict_name"), seed_file=True,
              key_fields=("dict_type",), prefix_fields=("dict_name", "dict_type")),
    TableSpec("sys_dict_data", "system", ("id", "dict_type", "dict_value", "dict_label"), seed_file=True,
              key_fields=("dict_type", "dict_value"), prefix_fields=("dict_label",)),
    TableSpec("sys_menu", "system", ("id", "parent_id", "route_name", "permission", "name", "title"),
              seed_file=True, prefix_fields=("name", "title", "route_name", "permission")),
    TableSpec("sys_param", "system", ("id", "config_key", "config_name"), seed_file=True,
              key_fields=("config_key",), prefix_fields=("config_key", "config_name")),
    TableSpec("sys_role", "system", ("id", "code", "name"), seed_file=True,
              key_fields=("code",), prefix_fields=("name", "code")),
    TableSpec("sys_user", "system", ("id", "username", "name"), seed_file=True,
              key_fields=("username",), prefix_fields=("username", "name"), chain="user_membership"),
    TableSpec("sys_user_roles", "system", ("user_id", "role_id"), seed_file=True,
              chain="user_role_pair", soft_delete=False),
    # 身份闭环新增表（无种子，绝不读取 openid/unionid；按 user_id 链路分类）
    TableSpec("sys_user_wx_binding", "system", ("id", "user_id"), chain="user_id"),
    TableSpec("sys_version", "system", ("id", "version", "title"), seed_file=True,
              key_fields=("version",), prefix_fields=("title",)),
    TableSpec("task_cornjob_node", "system", ("id", "code", "name"), seed_file=True,
              key_fields=("code",), prefix_fields=("name", "code")),
    TableSpec("task_storage_node", "system", ("id", "name"), seed_file=True,
              key_fields=("name",), prefix_fields=("name",)),
    # ---- 业务表（无种子；测试前缀 + tenant_id / version_id 链路）----
    TableSpec("plat_enterprise", "business", ("id", "name", "enterprise_code"),
              prefix_fields=("name", "enterprise_code"), chain="self_tenant"),
    TableSpec("plat_node_baseline_version", "business", ("id", "version_code", "name"),
              prefix_fields=("version_code", "name"), chain="self_version"),
    TableSpec("plat_standard_node", "business", ("id", "version_id", "node_code", "process_name"),
              prefix_fields=("process_name",), chain="version_id"),
    TableSpec("biz_project", "business", ("id", "tenant_id", "name", "project_code"),
              prefix_fields=("name", "project_code"), chain="tenant_id"),
    TableSpec("biz_project_node", "business",
              ("id", "tenant_id", "project_id", "standard_node_id", "tenant_node_ext_id", "baseline_version_id"),
              chain="tenant_id"),
    TableSpec("biz_project_node_review", "business",
              ("id", "tenant_id", "project_id", "project_node_id"), chain="tenant_id"),
    TableSpec("biz_project_baseline_lock", "business", ("id", "tenant_id", "baseline_version_id"), chain="tenant_id"),
    TableSpec("biz_project_member", "business", ("id", "tenant_id"), chain="tenant_id"),
    TableSpec("biz_project_member_hazard", "business", ("id", "tenant_id"), chain="tenant_id"),
    TableSpec("biz_tenant_node_ext", "business", ("id", "tenant_id", "base_version_id", "node_code", "process_name"),
              prefix_fields=("process_name",), chain="tenant_id"),
    TableSpec("biz_tenant_member", "business", ("id", "tenant_id", "user_id", "emp_no"),
              prefix_fields=("emp_no",), chain="tenant_id"),
    TableSpec("biz_tenant_owner", "business", ("id", "tenant_id"), chain="tenant_id"),
    TableSpec("biz_tenant_admin", "business", ("id", "tenant_id"), chain="tenant_id"),
    TableSpec("biz_tenant_admin_permission", "business", ("id", "tenant_id"), chain="tenant_id"),
    TableSpec("biz_evidence_upload_session", "business",
              ("id", "tenant_id", "project_id"), chain="tenant_id"),
    TableSpec("biz_evidence_upload_chunk", "business",
              ("id", "tenant_id", "session_id"), chain="tenant_id"),
    TableSpec("biz_evidence_media", "business",
              ("id", "tenant_id", "project_id", "project_node_id", "upload_session_id"), chain="tenant_id"),
    TableSpec("biz_evidence_archive_job", "business",
              ("id", "tenant_id", "project_id"), chain="tenant_id"),
    TableSpec("biz_evidence_disposal_record", "business",
              ("id", "tenant_id", "project_id", "media_id"), chain="tenant_id"),
)

SPECS_BY_TABLE: dict[str, TableSpec] = {spec.table: spec for spec in TABLE_SPECS}

# 简单系统表（种子→前缀→未判定，无链路）
_SIMPLE_SYSTEM_TABLES = (
    "sys_dept", "sys_dict_type", "sys_dict_data", "sys_menu", "sys_param",
    "sys_version", "task_cornjob_node", "task_storage_node",
)
# tenant_id 链路业务表
_TENANT_CHAIN_TABLES = (
    "biz_project", "biz_project_node", "biz_project_node_review",
    "biz_project_baseline_lock", "biz_project_member", "biz_project_member_hazard",
    "biz_tenant_node_ext", "biz_tenant_owner", "biz_tenant_admin", "biz_tenant_admin_permission",
    "biz_evidence_upload_session", "biz_evidence_upload_chunk", "biz_evidence_media",
    "biz_evidence_archive_job", "biz_evidence_disposal_record",
)


@dataclass(frozen=True)
class SeedTable:
    """单表版本化种子期望：自然键多重集。"""

    table: str
    expected: int
    keys: Counter


def flatten_seed_nodes(nodes: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """递归展开嵌套 children 树（sys_menu/sys_dept），返回全部节点。"""
    flat: list[Mapping[str, Any]] = []
    for node in nodes:
        flat.append(node)
        children = node.get("children")
        if children:
            flat.extend(flatten_seed_nodes(children))
    return flat


def _seed_natural_key(table: str, row: Mapping[str, Any]) -> tuple:
    """种子/库内行共用的自然键提取（不依赖数据库自增 ID）。"""
    if table == "sys_menu":
        return (row.get("route_name") or row.get("permission") or row.get("name"),)
    spec = SPECS_BY_TABLE[table]
    return tuple(row.get(field) for field in spec.key_fields)


def load_seed_tables(sql_dir: Path | str = SEED_DIR) -> dict[str, SeedTable]:
    """加载版本化种子期望数（纯函数：只读种子 JSON，不触碰环境文件/数据库）。"""
    sql_path = Path(sql_dir)
    seeds: dict[str, SeedTable] = {}
    raw: dict[str, list[Mapping[str, Any]]] = {}
    for json_file in sorted(sql_path.glob("*.json")):
        table = json_file.stem
        if table not in SPECS_BY_TABLE or not SPECS_BY_TABLE[table].seed_file:
            continue
        with open(json_file, encoding="utf-8") as f:
            rows = flatten_seed_nodes(json.load(f))
        raw[table] = rows
        keys: Counter = Counter(_seed_natural_key(table, row) for row in rows)
        seeds[table] = SeedTable(table=table, expected=len(rows), keys=keys)

    # sys_user_roles 种子以数组顺序引用 sys_user/sys_role（1 基），
    # 解析为 (username, role_code) 稳定自然键，不假设数据库自增 ID。
    if "sys_user_roles" in raw:
        users = raw.get("sys_user", [])
        roles = raw.get("sys_role", [])
        pairs: Counter = Counter()
        for row in raw["sys_user_roles"]:
            user_seq, role_seq = row.get("user_id"), row.get("role_id")
            if not isinstance(user_seq, int) or not isinstance(role_seq, int) \
                    or not 1 <= user_seq <= len(users) or not 1 <= role_seq <= len(roles):
                raise InventoryError("种子文件 sys_user_roles.json 引用的用户/角色序号越界")
            pairs[(users[user_seq - 1].get("username"), roles[role_seq - 1].get("code"))] += 1
        seeds["sys_user_roles"] = SeedTable(
            table="sys_user_roles", expected=len(raw["sys_user_roles"]), keys=pairs,
        )
    return seeds


def match_prefixes(values: Sequence[Any], prefixes: Sequence[str]) -> list[str]:
    """返回命中的全部前缀（大小写不敏感 startswith）；None/非字符串值跳过。"""
    hits: list[str] = []
    for prefix in prefixes:
        folded = prefix.casefold()
        for value in values:
            if isinstance(value, str) and value.casefold().startswith(folded):
                hits.append(prefix)
                break
    return hits


def attribute_prefix(hits: Sequence[str]) -> str:
    """重叠前缀归属：最长前缀优先，同长取字典序小者，保证一行只计一次。"""
    return sorted(hits, key=lambda p: (-len(p), p))[0]


def validate_prefixes(prefixes: Sequence[str]) -> tuple[str, ...]:
    """规范化并校验测试前缀：去空白、去重保序；空/纯空白前缀 fail closed。

    空前缀会匹配任意字符串（''.startswith('') 为 True），在重置路径是灾难性的，
    因此在 CLI 与纯函数入口统一拒绝。
    """
    normalized: list[str] = []
    for prefix in prefixes:
        value = prefix.strip() if isinstance(prefix, str) else ""
        if not value:
            raise InventoryError("测试前缀不能为空或纯空白，已拒绝")
        normalized.append(value)
    return tuple(dict.fromkeys(normalized))


def resolve_prefixes(cli_prefixes: Sequence[str]) -> tuple[str, ...]:
    """默认前缀（E2E/ADR/R2 测试事实）+ CLI 重复传入前缀，去重保序并校验非空。"""
    return validate_prefixes((*DEFAULT_TEST_PREFIXES, *cli_prefixes))


def ensure_inventory_invocation(environment: str, allow_production: bool) -> None:
    """加载后端/连接前守卫（fail closed）：未知环境或 prod 缺 --allow-production 直接拒绝。"""
    if environment not in ("dev", "prod"):
        raise InventoryError(f"未知目标环境 {environment!r}，仅支持 dev/prod，已拒绝")
    if environment == "prod" and not allow_production:
        raise InventoryError("生产盘点必须显式传入 --allow-production，已拒绝")


def ensure_target_allowed(
    environment: str,
    allow_production: bool,
    database_name: str,
    database_type: str = "mysql",
) -> None:
    """目标环境守卫（fail closed）：任何不满足项直接拒绝，不创建连接。"""
    ensure_inventory_invocation(environment, allow_production)
    if database_type != "mysql":
        raise InventoryError(f"盘点仅支持 MySQL 目标库，当前 DATABASE_TYPE={database_type!r}，已拒绝")
    if environment == "prod":
        if database_name != PROD_DATABASE_NAME:
            raise InventoryError(
                f"生产盘点要求库名为 {PROD_DATABASE_NAME!r}，当前配置不符，已拒绝"
            )
    elif database_name != DEV_DATABASE_NAME:
        raise InventoryError(
            f"开发测试盘点要求库名为 {DEV_DATABASE_NAME!r}，当前配置不符，已拒绝（防止误连生产）"
        )


def sanitize_error(message: Any, secrets: Sequence[str] = ()) -> str:
    """脱敏错误信息：移除密码字面量，并整体抹除 scheme:// 连接串（含用户/主机/路径）。"""
    out = str(message)
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return re.sub(r"[A-Za-z][A-Za-z0-9+.\-]*://\S+", "<redacted-url>", out)


class _TableAccumulator:
    """单表分类计数器：种子多重集消耗 + 分类/前缀/原因计数。"""

    def __init__(self, spec: TableSpec, seed: SeedTable | None) -> None:
        self.spec = spec
        self.seed = seed
        self.total = 0
        self.categories: Counter = Counter()
        self.by_prefix: Counter = Counter()
        self.by_basis: Counter = Counter()
        self.by_reason: Counter = Counter()
        self._seed_consumed: Counter = Counter()

    def try_seed(self, key: tuple) -> bool:
        """按多重集消耗种子期望：一种子键最多匹配其期望次数。"""
        if self.seed is None:
            return False
        expected = self.seed.keys.get(key, 0)
        if self._seed_consumed[key] < expected:
            self._seed_consumed[key] += 1
            return True
        return False

    def add_seed(self) -> None:
        self.total += 1
        self.categories[CAT_SEED] += 1

    def add_test(self, *, prefix: str | None = None, basis: str) -> None:
        self.total += 1
        self.categories[CAT_TEST] += 1
        if prefix is not None:
            self.by_prefix[prefix] += 1
        self.by_basis[basis] += 1

    def add_unclassified(self, reason: str) -> None:
        self.total += 1
        self.categories[CAT_UNCLASSIFIED] += 1
        self.by_reason[reason] += 1

    def result(self) -> dict[str, Any]:
        expected = self.seed.expected if self.seed else 0
        matched = sum(self._seed_consumed.values())
        return {
            "table": self.spec.table,
            "domain": self.spec.domain,
            "present": True,
            "total": self.total,
            CAT_SEED: {"expected": expected, "matched": matched, "missing": expected - matched},
            CAT_TEST: {
                "count": self.categories[CAT_TEST],
                "by_prefix": dict(self.by_prefix),
                "by_basis": dict(self.by_basis),
            },
            CAT_BASELINE: {"count": self.categories[CAT_BASELINE]},
            CAT_UNCLASSIFIED: {
                "count": self.categories[CAT_UNCLASSIFIED],
                "by_reason": dict(self.by_reason),
            },
        }


def _missing_table_result(spec: TableSpec, seed: SeedTable | None) -> dict[str, Any]:
    expected = seed.expected if seed else 0
    return {
        "table": spec.table,
        "domain": spec.domain,
        "present": False,
        "total": 0,
        CAT_SEED: {"expected": expected, "matched": 0, "missing": expected},
        CAT_TEST: {"count": 0, "by_prefix": {}, "by_basis": {}},
        CAT_BASELINE: {"count": 0},
        CAT_UNCLASSIFIED: {"count": 0, "by_reason": {}},
    }


def build_report(
    dataset: Mapping[str, list[dict[str, Any]]],
    *,
    seed_tables: Mapping[str, SeedTable],
    prefixes: Sequence[str],
    environment: str,
    database: str,
    missing_tables: Sequence[str] = (),
) -> dict[str, Any]:
    """纯分类函数：对内存数据集分类汇总，不加载环境文件、不连接数据库。

    dataset: {表名: [行字典]}；行字典仅含 TableSpec.fetch_columns 声明的列。
    """
    prefixes = validate_prefixes(prefixes)
    accs = {
        spec.table: _TableAccumulator(spec, seed_tables.get(spec.table))
        for spec in TABLE_SPECS
        if spec.table in dataset
    }

    ent_class: dict[Any, str] = {}
    user_class: dict[Any, str] = {}
    role_class: dict[Any, str] = {}

    # 1. plat_enterprise：前缀命中→测试；否则无正面基线信号→未判定
    if "plat_enterprise" in accs:
        acc = accs["plat_enterprise"]
        for row in dataset["plat_enterprise"]:
            hits = match_prefixes((row.get("name"), row.get("enterprise_code")), prefixes)
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
                ent_class[row.get("id")] = CAT_TEST
            else:
                acc.add_unclassified("no_positive_baseline_signal")
                ent_class[row.get("id")] = CAT_UNCLASSIFIED

    # 2. sys_user 第一遍：种子→前缀；其余延迟到成员链路判定
    deferred_users: list[dict[str, Any]] = []
    if "sys_user" in accs:
        acc = accs["sys_user"]
        for row in dataset["sys_user"]:
            if acc.try_seed(_seed_natural_key("sys_user", row)):
                acc.add_seed()
                user_class[row.get("id")] = CAT_SEED
                continue
            hits = match_prefixes((row.get("username"), row.get("name")), prefixes)
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
                user_class[row.get("id")] = CAT_TEST
            else:
                deferred_users.append(row)

    # 3. sys_role：种子→前缀→未判定
    if "sys_role" in accs:
        acc = accs["sys_role"]
        for row in dataset["sys_role"]:
            if acc.try_seed(_seed_natural_key("sys_role", row)):
                acc.add_seed()
                role_class[row.get("id")] = CAT_SEED
                continue
            hits = match_prefixes((row.get("name"), row.get("code")), prefixes)
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
                role_class[row.get("id")] = CAT_TEST
            else:
                acc.add_unclassified("no_positive_baseline_signal")
                role_class[row.get("id")] = CAT_UNCLASSIFIED

    # 4. biz_tenant_member：直接前缀→租户链路→用户链路→未判定
    memberships_by_user: dict[Any, list[Any]] = {}
    if "biz_tenant_member" in accs:
        acc = accs["biz_tenant_member"]
        for row in dataset["biz_tenant_member"]:
            tenant_id, user_id = row.get("tenant_id"), row.get("user_id")
            memberships_by_user.setdefault(user_id, []).append(tenant_id)
            hits = match_prefixes((row.get("emp_no"),), prefixes)
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
            elif ent_class.get(tenant_id) == CAT_TEST:
                acc.add_test(basis="tenant_chain")
            elif user_class.get(user_id) == CAT_TEST:
                acc.add_test(basis="user_chain")
            elif tenant_id not in ent_class:
                acc.add_unclassified("tenant_missing")
            else:
                acc.add_unclassified("tenant_unclassified")

    # 5. sys_user 第二遍：经 biz_tenant_member 属于测试企业→测试；其余→未判定
    for row in deferred_users:
        acc = accs["sys_user"]
        tenants = memberships_by_user.get(row.get("id"), [])
        if any(ent_class.get(t) == CAT_TEST for t in tenants):
            acc.add_test(basis="membership_chain")
            user_class[row.get("id")] = CAT_TEST
        else:
            acc.add_unclassified("no_positive_baseline_signal")
            user_class[row.get("id")] = CAT_UNCLASSIFIED

    # 6. sys_user_roles：种子对(经用户名/角色码解析)→用户/角色链路→未判定
    if "sys_user_roles" in accs:
        acc = accs["sys_user_roles"]
        username_by_id = {row.get("id"): row.get("username") for row in dataset.get("sys_user", [])}
        code_by_id = {row.get("id"): row.get("code") for row in dataset.get("sys_role", [])}
        for row in dataset["sys_user_roles"]:
            user_id, role_id = row.get("user_id"), row.get("role_id")
            pair = (username_by_id.get(user_id), code_by_id.get(role_id))
            if None not in pair and acc.try_seed(pair):
                acc.add_seed()
            elif user_class.get(user_id) == CAT_TEST or role_class.get(role_id) == CAT_TEST:
                acc.add_test(basis="user_chain")
            else:
                acc.add_unclassified("no_positive_baseline_signal")

    # 6b. sys_user_wx_binding：user_id 链路→测试；其余→未判定（不读取 openid）
    if "sys_user_wx_binding" in accs:
        acc = accs["sys_user_wx_binding"]
        for row in dataset["sys_user_wx_binding"]:
            user_id = row.get("user_id")
            if user_class.get(user_id) == CAT_TEST:
                acc.add_test(basis="user_chain")
            elif user_id not in user_class:
                acc.add_unclassified("user_missing")
            else:
                acc.add_unclassified("user_unclassified")

    # 7. plat_node_baseline_version & plat_standard_node：版本前缀→节点直接前缀/版本链路→未判定
    version_class: dict[Any, str] = {}
    if "plat_node_baseline_version" in accs:
        acc = accs["plat_node_baseline_version"]
        for row in dataset["plat_node_baseline_version"]:
            hits = match_prefixes((row.get("version_code"), row.get("name")), prefixes)
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
                version_class[row.get("id")] = CAT_TEST
            else:
                acc.add_unclassified("no_positive_baseline_signal")
                version_class[row.get("id")] = CAT_UNCLASSIFIED

    if "plat_standard_node" in accs:
        acc = accs["plat_standard_node"]
        for row in dataset["plat_standard_node"]:
            hits = match_prefixes((row.get("process_name"),), prefixes)
            version_id = row.get("version_id")
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
            elif version_class.get(version_id) == CAT_TEST:
                acc.add_test(basis="version_chain")
            elif version_id not in version_class:
                acc.add_unclassified("version_missing")
            else:
                acc.add_unclassified("version_unclassified")

    # 8. tenant_id 链路业务表：直接前缀→租户链路→未判定
    for table in _TENANT_CHAIN_TABLES:
        if table not in accs:
            continue
        spec, acc = SPECS_BY_TABLE[table], accs[table]
        for row in dataset[table]:
            hits = match_prefixes(tuple(row.get(f) for f in spec.prefix_fields), prefixes)
            tenant_id = row.get("tenant_id")
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
            elif ent_class.get(tenant_id) == CAT_TEST:
                acc.add_test(basis="tenant_chain")
            elif tenant_id not in ent_class:
                acc.add_unclassified("tenant_missing")
            else:
                acc.add_unclassified("tenant_unclassified")

    # 9. 简单系统表：种子→前缀→未判定
    for table in _SIMPLE_SYSTEM_TABLES:
        if table not in accs:
            continue
        spec, acc = SPECS_BY_TABLE[table], accs[table]
        for row in dataset[table]:
            if acc.try_seed(_seed_natural_key(table, row)):
                acc.add_seed()
                continue
            hits = match_prefixes(tuple(row.get(f) for f in spec.prefix_fields), prefixes)
            if hits:
                acc.add_test(prefix=attribute_prefix(hits), basis="direct_prefix")
            else:
                acc.add_unclassified("system_row_not_in_seed")

    tables_report: list[dict[str, Any]] = []
    for spec in TABLE_SPECS:
        if spec.table in accs:
            tables_report.append(accs[spec.table].result())
        else:
            tables_report.append(_missing_table_result(spec, seed_tables.get(spec.table)))

    return {
        "report_version": REPORT_VERSION,
        "tool": "scripts/data_inventory.py",
        "environment": environment,
        "database": database,
        "read_only": True,
        "test_prefixes": list(prefixes),
        "missing_tables": list(missing_tables),
        "tables": tables_report,
        "notes": list(REPORT_NOTES),
    }


def render_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


def render_table(report: Mapping[str, Any]) -> str:
    """简洁表格输出：仅聚合数字，无行级明细。"""
    lines = [
        f"环境: {report['environment']}    库: {report['database']}    模式: 只读",
        f"测试前缀: {', '.join(report['test_prefixes'])}",
        "",
        f"{'表名':<28}{'总数':>6}{'种子(期望/匹配/缺失)':>20}{'测试':>6}{'基线':>6}{'未判定':>8}",
    ]
    for t in report["tables"]:
        if not t["present"]:
            lines.append(f"{t['table']:<28}{'-':>6}{'表不存在':>20}")
            continue
        seed = t[CAT_SEED]
        seed_text = (
            f"{seed['expected']}/{seed['matched']}/{seed['missing']}"
            if SPECS_BY_TABLE[t["table"]].seed_file
            else "-"
        )
        lines.append(
            f"{t['table']:<28}{t['total']:>6}{seed_text:>20}"
            f"{t[CAT_TEST]['count']:>6}{t[CAT_BASELINE]['count']:>6}{t[CAT_UNCLASSIFIED]['count']:>8}"
        )
    missing = report["missing_tables"]
    lines += [
        "",
        f"缺失表: {', '.join(missing) if missing else '无'}",
        "口径: 仅 is_deleted=0 有效行；schema 无 data_origin 来源标识，业务基线恒为 0，"
        "未命中种子/测试前缀的行归入未判定；完整口径见 --format json 输出 notes。",
    ]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="data_inventory.py",
        description="只读数据盘点：按系统种子/业务基线/测试前缀分类统计（默认 dev，仅聚合输出）",
    )
    parser.add_argument("--env", choices=("dev", "prod"), default="dev",
                        help="目标环境（默认 dev；prod 需同时显式 --allow-production）")
    parser.add_argument("--allow-production", action="store_true",
                        help="确认允许盘点生产库（仅 --env prod 时需要，缺省 fail closed）")
    parser.add_argument("--test-prefix", action="append", default=[], metavar="PREFIX",
                        help="追加测试数据前缀（可重复传入；默认前缀 E2E/ADR/R2 始终生效）")
    parser.add_argument("--format", choices=("table", "json"), default="table",
                        help="输出格式（默认 table）")
    return parser


def build_script_sync_engine(settings: Any) -> Any:
    """构造治理脚本专用同步引擎：强制 echo=False/echo_pool=False，避免泄漏主键 ID 或破坏 JSON 输出。"""
    from sqlalchemy import create_engine

    return create_engine(
        url=settings.DB_URI,
        echo=False,
        echo_pool=False,
        pool_pre_ping=True,
        pool_recycle=settings.POOL_RECYCLE,
    )


def _load_backend() -> tuple[Any, Any]:
    """延迟加载后端 Settings 并返回 echo=False 同步引擎工厂（避免导入 app.core.database 触发模块级 async_engine）。"""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    try:
        from app.config.setting import settings
    except Exception as exc:
        raise InventoryError(f"无法加载后端配置({type(exc).__name__})，请确认在仓库环境内运行") from exc
    return settings, lambda: build_script_sync_engine(settings)


def _fetch_dataset(engine: Any, database: str) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """只读取数：核对当前库→会话只读→元数据查询→硬编码列 SELECT（无任何写操作）。"""
    from sqlalchemy import text

    dataset: dict[str, list[dict[str, Any]]] = {}
    missing: list[str] = []
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        current = conn.execute(text("SELECT DATABASE()")).scalar_one_or_none()
        if current != database:
            raise InventoryError(f"当前连接库 {current!r} 与目标库 {database!r} 不一致，已拒绝继续")
        conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
        existing = {
            row[0]
            for row in conn.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema = :db"),
                {"db": database},
            )
        }
        for spec in TABLE_SPECS:
            if spec.table not in existing:
                missing.append(spec.table)
                continue
            columns = ", ".join(spec.fetch_columns)
            sql = f"SELECT {columns} FROM {spec.table}"
            if spec.soft_delete:
                sql += " WHERE is_deleted = 0"
            dataset[spec.table] = [dict(row) for row in conn.execute(text(sql)).mappings()]
    return dataset, missing


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings: Any = None
    try:
        prefixes = resolve_prefixes(args.test_prefix)  # 空/纯空白前缀在此 fail closed
        # 加载后端配置前先校验 --env prod 必带 --allow-production（fail closed，避免提前读取 env/建引擎）
        ensure_inventory_invocation(args.env, args.allow_production)
        # 后端 Settings 依 ENVIRONMENT 选择 env 文件；显式 --env 必须优先于进程
        # 环境变量并在导入 app.config.setting 前生效（--help 与纯导入不经过此路径）。
        os.environ["ENVIRONMENT"] = args.env
        settings, create_sync_engine = _load_backend()
        ensure_target_allowed(
            args.env, args.allow_production, settings.DATABASE_NAME, settings.DATABASE_TYPE,
        )
        engine = create_sync_engine()
        try:
            dataset, missing = _fetch_dataset(engine, settings.DATABASE_NAME)
        finally:
            engine.dispose()
        report = build_report(
            dataset,
            seed_tables=load_seed_tables(SEED_DIR),
            prefixes=prefixes,
            environment=args.env,
            database=settings.DATABASE_NAME,
            missing_tables=missing,
        )
    except InventoryError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # 连接/驱动错误：脱敏后 fail closed，不泄露密码或连接串
        secrets = [getattr(settings, "DATABASE_PASSWORD", "") or ""] if settings is not None else []
        print(f"错误: 盘点失败({type(exc).__name__}): {sanitize_error(exc, secrets)}", file=sys.stderr)
        return 2
    print(render_json(report) if args.format == "json" else render_table(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
