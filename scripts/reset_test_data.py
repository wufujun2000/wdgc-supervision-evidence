#!/usr/bin/env python3
"""开发测试库测试数据重置脚本（仅限 dev / wdgc_supervision_test；默认 dry-run）。

范围与安全契约
==============
- **这不是整库清空**：当前 schema 无 data_origin，unclassified 行可能包含真实
  业务基线。只有被正面识别为测试数据的对象才会被删除：默认 E2E/ADR/R2 及
  ``--test-prefix`` 追加前缀命中的企业/用户，以及经 tenant_id 链可靠归属于
  测试企业的 biz_* 行、待删测试用户的角色关联。system_seed、business_baseline
  与 unclassified（含未命中前缀的手工测试数据）一律保留，绝不为凑齐计数
  删除未判定对象。
- 默认 **dry-run**：只输出聚合计数，不写库。实际删除必须同时显式
  ``--execute`` 与 ``--confirm wdgc_supervision_test``（精确匹配），缺一
  fail closed，且在连接数据库前即拒绝。
- 仅支持 dev：``--env`` 仅接受 dev；连接前校验库名/驱动，连接后核对
  ``SELECT DATABASE()``；prod/staging/错误库名一律在连接前拒绝。
- 删除在**单个事务**内按依赖安全的 子→父 顺序执行，任一步失败整体回滚。
  因执行物理 DELETE，脚本按**全量物理行（含 ``is_deleted=1`` 软删除行）**评估
  外键依赖、冲突守卫与计划/保留计数（与 ``data_inventory.py`` 仅统计
  ``is_deleted=0`` 有效行的口径不同）。冲突守卫：
  1. 测试命名用户若同时被非测试/未判定租户引用，跳过该用户并计入
     ``shared_user_skipped``（其在测试租户内的成员行仍随租户链删除）；
  2. 测试命名基线版本若同时被非测试/未判定租户的 ``biz_project_baseline_lock``、
     ``biz_tenant_node_ext``、``biz_project_node.baseline_version_id`` 或
     ``biz_project_node.standard_node_id`` 间接引用，跳过该版本及其
     ``plat_standard_node`` 并计入 ``shared_baseline_version_skipped``。
- **Redis 有意不支持**：DB2 会话/缓存键清理与 DB1 历史键处置均为单独决策
  事项（DB1 永不可由本脚本触碰），本脚本不含任何 Redis 代码路径。
- 复用 scripts/data_inventory.py 的分类事实与常量；模块导入与 ``--help``
  不加载环境文件、不连接数据库；错误输出经脱敏，不含密码/连接串/行级明细。

删除范围（依赖安全的 子→父 顺序，22 步）
=========================================
1.  biz_evidence_disposal_record (tenant_id ∈ 测试企业；先于 media/project，RESTRICT)
2.  biz_evidence_archive_job     (tenant_id ∈ 测试企业；先于 project，RESTRICT)
3.  biz_evidence_media           (tenant_id ∈ 测试企业；先于 node/session/project，RESTRICT)
4.  biz_project_node_review      (tenant_id ∈ 测试企业；先于 node/project，RESTRICT)
5.  biz_evidence_upload_chunk    (tenant_id ∈ 测试企业；先于 session，显式删除不借 CASCADE)
6.  biz_evidence_upload_session  (tenant_id ∈ 测试企业；先于 project，RESTRICT)
7.  biz_project_node             (tenant_id ∈ 测试企业；先于 project/node_ext/standard_node/版本，RESTRICT)
8.  biz_project_baseline_lock    (tenant_id ∈ 测试企业)
9.  biz_tenant_node_ext          (tenant_id ∈ 测试企业)
10. biz_project_member_hazard    (tenant_id ∈ 测试企业)
11. biz_project_member           (tenant_id ∈ 测试企业)
12. biz_project                  (tenant_id ∈ 测试企业)
13. biz_tenant_admin_permission  (tenant_id ∈ 测试企业)
14. biz_tenant_admin             (tenant_id ∈ 测试企业)
15. biz_tenant_owner             (tenant_id ∈ 测试企业)
16. biz_tenant_member            (tenant_id ∈ 测试企业)
17. sys_user_wx_binding          (user_id ∈ 待删测试用户)
18. sys_user_roles               (user_id ∈ 待删测试用户)
19. sys_user                     (前缀命中且通过冲突守卫的测试用户；种子用户永不删除)
20. plat_enterprise              (前缀命中的测试企业)
21. plat_standard_node           (version_id ∈ 待删测试基线版本)
22. plat_node_baseline_version   (前缀命中且通过冲突守卫的测试基线版本)

有意不删除（保留并计数）：测试命名的 sys_role/sys_menu/sys_param/sys_dict/
sys_dept/sys_version 等系统行、plat_owner_transfer_audit 与 plat_identity_audit
审计行（append-only 且无 FK 约束）、日志表、仅经成员链归属但无前缀命中的用户
（保留为未判定）、sys_user_positions/sys_notice_read 等用户关联（FK CASCADE/
SET NULL 随用户删除由数据库处理）。Redis 见上。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_inventory() -> Any:
    """按路径加载同目录 data_inventory（scripts/ 非包；幂等，纯模块无环境副作用）。"""
    if "data_inventory" in sys.modules:
        return sys.modules["data_inventory"]
    spec = importlib.util.spec_from_file_location("data_inventory", SCRIPT_DIR / "data_inventory.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["data_inventory"] = mod  # dataclass 处理需经 sys.modules 反查
    spec.loader.exec_module(mod)
    return mod


inv = _load_inventory()

DEV_DATABASE_NAME = inv.DEV_DATABASE_NAME
InventoryError = inv.InventoryError
_load_backend = inv._load_backend  # 复用后端延迟加载（仅真实执行路径调用）

# 依赖安全的 子→父 删除顺序（依据模型 FK：
# disposal_record→media/project(RESTRICT)；archive_job→project(RESTRICT)；
# media→project_node/upload_session/project(RESTRICT)；
# review→project_node/project(RESTRICT)；
# chunk→session(CASCADE，仍显式先删)；session→project(RESTRICT)/storage_node(RESTRICT)；
# project_node→project/standard_node/tenant_node_ext/baseline_version(RESTRICT)；
# baseline_lock→project/enterprise/baseline_version(RESTRICT)；
# node_ext→enterprise/baseline_version(RESTRICT)；
# hazard→project_member(CASCADE)；project_member→project/member(RESTRICT)；
# admin_permission→admin(CASCADE)；owner/admin→member(RESTRICT)；
# member→enterprise(RESTRICT)/user(CASCADE)；wx_binding/user_roles→user(CASCADE)；
# standard_node→baseline_version(CASCADE)）
DELETE_STEPS: tuple[str, ...] = (
    "biz_evidence_disposal_record",
    "biz_evidence_archive_job",
    "biz_evidence_media",
    "biz_project_node_review",
    "biz_evidence_upload_chunk",
    "biz_evidence_upload_session",
    "biz_project_node",
    "biz_project_baseline_lock",
    "biz_tenant_node_ext",
    "biz_project_member_hazard",
    "biz_project_member",
    "biz_project",
    "biz_tenant_admin_permission",
    "biz_tenant_admin",
    "biz_tenant_owner",
    "biz_tenant_member",
    "sys_user_wx_binding",
    "sys_user_roles",
    "sys_user",
    "plat_enterprise",
    "plat_standard_node",
    "plat_node_baseline_version",
)

REPORT_NOTES: tuple[str, ...] = (
    "本脚本不是整库清空：仅删除正面识别为测试数据的对象；system_seed/business_baseline/unclassified 一律保留。",
    "未命中已知前缀不等于可删除：无统一前缀的手工测试数据保留为 unclassified，可经 --test-prefix 补充后重新评估。",
    "测试命名用户若被非测试/未判定租户引用，跳过删除并计入冲突；其在测试租户内的成员行仍随租户链删除。",
    "测试命名基线版本若被非测试/未判定租户的 biz_project_baseline_lock、biz_tenant_node_ext "
    "或 biz_project_node（baseline_version_id/standard_node_id）引用，"
    "跳过该版本及其标准节点并计入冲突（防止误删未判定租户依赖基线）。",
    "仅经成员链归属但无前缀命中的用户保留为未判定，不随测试企业删除。",
    "plat_owner_transfer_audit 与 plat_identity_audit 为 append-only 审计且无 FK 约束，测试租户审计行有意保留。",
    "Redis 不在本脚本范围：DB2 键清理与 DB1 历史键处置须单独决策，DB1 永不可由本脚本触碰。",
    "默认 dry-run 不写库；实际执行须 --execute --confirm wdgc_supervision_test，且仍须取得用户当次明确授权。",
    "重置脚本执行物理 DELETE，按全量物理行（含 is_deleted=1 软删除行）评估外键引用、冲突守卫与计划/保留计数，与 data_inventory.py 仅统计 is_deleted=0 有效行的口径不同。",
    "输出仅聚合计数与冲突/保留汇总，不含密码、连接串、openid 或行级明细。",
)


@dataclass(frozen=True)
class ResetPlan:
    """删除计划（纯数据，id 仅用于执行，不进入输出）。"""

    tenant_ids: tuple[int, ...]
    user_ids: tuple[int, ...]
    baseline_version_ids: tuple[int, ...]
    delete_ids: Mapping[str, tuple[int, ...]]  # sys_user_roles 以外各表的待删 id
    role_link_user_ids: tuple[int, ...]  # sys_user_roles 删除依据（user_id）
    conflict_user_count: int  # 被非测试/未判定租户引用的测试命名用户（跳过）
    conflict_baseline_version_count: int  # 被非测试/未判定租户引用的测试基线版本（跳过）
    membership_only_user_count: int  # 仅成员链归属、无前缀命中的用户（保留）
    preserved_counts: Mapping[str, int]  # 覆盖表保留行数
    totals: Mapping[str, int]  # 覆盖表总行数


def build_reset_plan(
    dataset: Mapping[str, list[dict[str, Any]]],
    *,
    seed_tables: Mapping[str, Any],
    prefixes: Sequence[str],
) -> ResetPlan:
    """纯函数：从内存数据集正面识别测试对象，生成删除计划（不写库）。

    空/纯空白前缀 fail closed（空前缀会匹配任意字符串，绝不进入选择逻辑）。
    """
    prefixes = inv.validate_prefixes(prefixes)
    tenant_set = {
        row.get("id")
        for row in dataset.get("plat_enterprise", [])
        if row.get("id") is not None
        and inv.match_prefixes((row.get("name"), row.get("enterprise_code")), prefixes)
    }

    memberships_by_user: dict[Any, set] = {}
    for row in dataset.get("biz_tenant_member", []):
        memberships_by_user.setdefault(row.get("user_id"), set()).add(row.get("tenant_id"))

    seed_usernames = {
        key[0] for key in seed_tables.get("sys_user", inv.SeedTable("sys_user", 0, Counter())).keys
    }

    user_ids: list[int] = []
    conflict_count = 0
    membership_only_count = 0
    for row in dataset.get("sys_user", []):
        user_id = row.get("id")
        if user_id is None or row.get("username") in seed_usernames:
            continue  # 种子用户永不删除
        tenants = memberships_by_user.get(user_id, set())
        if inv.match_prefixes((row.get("username"), row.get("name")), prefixes):
            if tenants - tenant_set:
                conflict_count += 1  # 共享用户：跳过删除，计入冲突
                continue
            user_ids.append(user_id)
        elif tenants and tenants <= tenant_set:
            membership_only_count += 1  # 仅成员链归属、无前缀：保留为未判定

    user_id_set = set(user_ids)
    delete_ids: dict[str, tuple[int, ...]] = {}
    for table in (
        "biz_evidence_disposal_record",
        "biz_evidence_archive_job",
        "biz_evidence_media",
        "biz_project_node_review",
        "biz_evidence_upload_chunk",
        "biz_evidence_upload_session",
        "biz_project_node",
        "biz_project_baseline_lock",
        "biz_tenant_node_ext",
        "biz_project_member_hazard",
        "biz_project_member",
        "biz_project",
        "biz_tenant_admin_permission",
        "biz_tenant_admin",
        "biz_tenant_owner",
        "biz_tenant_member",
    ):
        delete_ids[table] = tuple(sorted(
            row["id"] for row in dataset.get(table, [])
            if row.get("id") is not None and row.get("tenant_id") in tenant_set
        ))
    delete_ids["sys_user_wx_binding"] = tuple(sorted(
        row["id"] for row in dataset.get("sys_user_wx_binding", [])
        if row.get("id") is not None and row.get("user_id") in user_id_set
    ))
    delete_ids["sys_user"] = tuple(sorted(user_ids))
    delete_ids["plat_enterprise"] = tuple(sorted(tenant_set))

    non_test_referenced_versions: set[Any] = {
        row.get("baseline_version_id")
        for row in dataset.get("biz_project_baseline_lock", [])
        if row.get("tenant_id") not in tenant_set and row.get("baseline_version_id") is not None
    } | {
        row.get("base_version_id")
        for row in dataset.get("biz_tenant_node_ext", [])
        if row.get("tenant_id") not in tenant_set and row.get("base_version_id") is not None
    } | {
        row.get("baseline_version_id")
        for row in dataset.get("biz_project_node", [])
        if row.get("tenant_id") not in tenant_set and row.get("baseline_version_id") is not None
    }
    # standard_node→baseline_version(CASCADE)：未判定租户项目节点若直接引用标准节点，
    # 其所属测试基线版本同样必须保留，避免删除标准节点/版本时被 RESTRICT 拦截。
    version_by_standard_node = {
        row.get("id"): row.get("version_id")
        for row in dataset.get("plat_standard_node", [])
        if row.get("id") is not None
    }
    non_test_referenced_versions |= {
        version_by_standard_node.get(row.get("standard_node_id"))
        for row in dataset.get("biz_project_node", [])
        if row.get("tenant_id") not in tenant_set
        and row.get("standard_node_id") is not None
        and version_by_standard_node.get(row.get("standard_node_id")) is not None
    }
    deletable_version_ids: list[int] = []
    conflict_version_count = 0
    for row in dataset.get("plat_node_baseline_version", []):
        vid = row.get("id")
        if vid is None:
            continue
        if inv.match_prefixes((row.get("version_code"), row.get("name")), prefixes):
            if vid in non_test_referenced_versions:
                conflict_version_count += 1
                continue
            deletable_version_ids.append(vid)
    deletable_version_set = set(deletable_version_ids)
    delete_ids["plat_standard_node"] = tuple(sorted(
        row["id"] for row in dataset.get("plat_standard_node", [])
        if row.get("id") is not None and row.get("version_id") in deletable_version_set
    ))
    delete_ids["plat_node_baseline_version"] = tuple(sorted(deletable_version_ids))

    role_link_rows = [
        row for row in dataset.get("sys_user_roles", []) if row.get("user_id") in user_id_set
    ]

    totals: dict[str, int] = {}
    preserved: dict[str, int] = {}
    for table in DELETE_STEPS:
        total = len(dataset.get(table, []))
        totals[table] = total
        if table == "sys_user_roles":
            preserved[table] = total - len(role_link_rows)
        else:
            preserved[table] = total - len(delete_ids.get(table, ()))

    return ResetPlan(
        tenant_ids=tuple(sorted(tenant_set)),
        user_ids=tuple(sorted(user_ids)),
        baseline_version_ids=tuple(sorted(deletable_version_ids)),
        delete_ids=delete_ids,
        role_link_user_ids=tuple(sorted({row.get("user_id") for row in role_link_rows})),
        conflict_user_count=conflict_count,
        conflict_baseline_version_count=conflict_version_count,
        membership_only_user_count=membership_only_count,
        preserved_counts=preserved,
        totals=totals,
    )


def planned_counts(plan: ResetPlan) -> dict[str, int]:
    """各表计划删除行数（按 DELETE_STEPS 顺序）。"""
    counts: dict[str, int] = {}
    for table in DELETE_STEPS:
        if table == "sys_user_roles":
            counts[table] = plan.totals[table] - plan.preserved_counts[table]
        else:
            counts[table] = len(plan.delete_ids.get(table, ()))
    return counts


def apply_deletes(conn: Any, plan: ResetPlan) -> dict[str, int]:
    """在既有事务内按计划删除（参数化 expanding IN；任一步失败由调用方回滚）。"""
    from sqlalchemy import bindparam, text

    deleted: dict[str, int] = {}
    for table in DELETE_STEPS:
        if table == "sys_user_roles":
            ids = plan.role_link_user_ids
            if not ids:
                deleted[table] = 0
                continue
            result = conn.execute(
                text("DELETE FROM sys_user_roles WHERE user_id IN :uids").bindparams(
                    bindparam("uids", expanding=True)
                ),
                {"uids": list(ids)},
            )
        else:
            ids = plan.delete_ids.get(table, ())
            if not ids:
                deleted[table] = 0
                continue
            result = conn.execute(
                text(f"DELETE FROM {table} WHERE id IN :ids").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": list(ids)},
            )
        deleted[table] = result.rowcount
    return deleted


def build_reset_report(
    plan: ResetPlan,
    *,
    environment: str,
    database: str,
    prefixes: Sequence[str],
    execute: bool,
    deleted_counts: Mapping[str, int] | None = None,
    missing_tables: Sequence[str] = (),
) -> dict[str, Any]:
    """聚合报告：仅计数与冲突/保留汇总，无任何行级明细或 id 列表。"""
    deletions = []
    for table in DELETE_STEPS:
        entry: dict[str, Any] = {"table": table, "planned": planned_counts(plan)[table]}
        if execute:
            entry["deleted"] = (deleted_counts or {}).get(table, 0)
        deletions.append(entry)
    return {
        "report_version": 1,
        "tool": "scripts/reset_test_data.py",
        "environment": environment,
        "database": database,
        "mode": "execute" if execute else "dry_run",
        "read_only": not execute,
        "test_prefixes": list(prefixes),
        "missing_tables": list(missing_tables),
        "deletions": deletions,
        "conflicts": {
            "shared_user_skipped": plan.conflict_user_count,
            "shared_baseline_version_skipped": plan.conflict_baseline_version_count,
        },
        "preserved": {
            "membership_only_user": plan.membership_only_user_count,
            "unclassified_or_other_rows": sum(plan.preserved_counts.values()),
            "by_table": dict(plan.preserved_counts),
        },
        "notes": list(REPORT_NOTES),
    }


def render_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


def render_table(report: Mapping[str, Any]) -> str:
    mode = "EXECUTE（已写入）" if report["mode"] == "execute" else "dry-run（未写入）"
    lines = [
        f"环境: {report['environment']}    库: {report['database']}    模式: {mode}",
        f"测试前缀: {', '.join(report['test_prefixes'])}",
        "",
        f"{'表名':<28}{'计划删除':>8}" + (f"{'实际删除':>8}" if report["mode"] == "execute" else ""),
    ]
    for d in report["deletions"]:
        line = f"{d['table']:<28}{d['planned']:>8}"
        if report["mode"] == "execute":
            line += f"{d['deleted']:>8}"
        lines.append(line)
    lines += [
        "",
        f"冲突跳过（共享用户，已保留）: {report['conflicts']['shared_user_skipped']}；"
        f"共享基线版本（已保留）: {report['conflicts']['shared_baseline_version_skipped']}",
        f"保留：仅成员链用户 {report['preserved']['membership_only_user']}；"
        f"未判定/种子/其他行 {report['preserved']['unclassified_or_other_rows']}（未触碰）",
        "说明: 非整库清空；未命中前缀≠可删除；按物理行（含 is_deleted=1）计划与计数，"
        "与盘点有效行口径不同；实际执行需 --execute --confirm "
        f"{DEV_DATABASE_NAME} 及用户当次单独授权；Redis 重置另行决策。",
    ]
    return "\n".join(lines)


def ensure_reset_invocation(environment: str, *, execute: bool, confirm: str | None) -> None:
    """连接前守卫：仅 dev；--execute 必须配精确 --confirm，缺一 fail closed。"""
    if environment != "dev":
        raise InventoryError(f"重置仅支持 dev 环境，{environment!r} 已拒绝")
    if execute and confirm != DEV_DATABASE_NAME:
        raise InventoryError(
            f"--execute 必须同时传入 --confirm {DEV_DATABASE_NAME}（精确匹配），已拒绝"
        )


def ensure_reset_allowed(
    environment: str,
    database_name: str,
    database_type: str,
    *,
    execute: bool,
    confirm: str | None,
) -> None:
    """连接前完整守卫（fail closed）：环境/驱动/库名/确认串任一不符即拒绝。"""
    ensure_reset_invocation(environment, execute=execute, confirm=confirm)
    if database_type != "mysql":
        raise InventoryError(f"重置仅支持 MySQL 目标库，当前 DATABASE_TYPE={database_type!r}，已拒绝")
    if database_name != DEV_DATABASE_NAME:
        raise InventoryError(
            f"重置目标库必须为 {DEV_DATABASE_NAME!r}，当前配置不符，已拒绝（防止误连生产）"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reset_test_data.py",
        description="开发测试库测试数据重置（默认 dry-run；仅正面识别测试数据；仅限 dev）",
    )
    parser.add_argument("--env", choices=("dev",), default="dev",
                        help="仅支持 dev；prod/staging 在连接前直接拒绝")
    parser.add_argument("--test-prefix", action="append", default=[], metavar="PREFIX",
                        help="追加测试数据前缀（可重复；默认前缀 E2E/ADR/R2 始终生效）")
    parser.add_argument("--execute", action="store_true",
                        help="实际执行删除（默认 dry-run 只输出聚合计数）")
    parser.add_argument("--confirm", default=None, metavar="DB_NAME",
                        help=f"执行确认：必须精确等于 {DEV_DATABASE_NAME}")
    parser.add_argument("--format", choices=("table", "json"), default="table",
                        help="输出格式（默认 table）")
    return parser


def _list_existing_tables(conn: Any, database: str) -> set[str]:
    """查询目标库已存在的表名（MySQL/FakeConn 走 information_schema；SQLite 兼容测试直查 sqlite_master）。"""
    from sqlalchemy import text

    if getattr(getattr(conn, "dialect", None), "name", "mysql") == "sqlite":
        return {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            )
        }
    return {
        row[0]
        for row in conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = :db"),
            {"db": database},
        )
    }


def _fetch_dataset(conn: Any, database: str) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """经既有连接读取全量物理行（含 is_deleted=1，确保物理 DELETE 与 FK 冲突守卫基于真实物理引用；无 WHERE 过滤）。"""
    from sqlalchemy import text

    dataset: dict[str, list[dict[str, Any]]] = {}
    missing: list[str] = []
    existing = _list_existing_tables(conn, database)
    for spec in inv.TABLE_SPECS:
        if spec.table not in existing:
            missing.append(spec.table)
            continue
        columns = ", ".join(spec.fetch_columns)
        sql = f"SELECT {columns} FROM {spec.table}"
        dataset[spec.table] = [dict(row) for row in conn.execute(text(sql)).mappings()]
    return dataset, missing


def _verify_current_db(conn: Any, database: str) -> None:
    from sqlalchemy import text

    current = conn.execute(text("SELECT DATABASE()")).scalar_one_or_none()
    if current != database:
        raise InventoryError(f"当前连接库 {current!r} 与目标库 {database!r} 不一致，已拒绝继续")


def run_reset(
    engine: Any,
    database: str,
    *,
    seed_tables: Mapping[str, Any],
    prefixes: Sequence[str],
    environment: str,
    execute: bool,
    confirm: str | None = None,
) -> dict[str, Any]:
    """执行盘点→计划→（可选）单事务删除；失败整体回滚。

    纵深防御：本函数在 engine.connect() 之前自行强制 环境=dev、库名=
    wdgc_supervision_test 与 execute 确认串校验，不依赖调用方已守卫。
    """
    from sqlalchemy import text

    ensure_reset_invocation(environment, execute=execute, confirm=confirm)
    if database != DEV_DATABASE_NAME:
        raise InventoryError(
            f"重置目标库必须为 {DEV_DATABASE_NAME!r}，当前 {database!r}，已拒绝（防止误连生产）"
        )

    with engine.connect() as conn:
        if not execute:
            conn = conn.execution_options(isolation_level="AUTOCOMMIT")
            _verify_current_db(conn, database)
            conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
            dataset, missing = _fetch_dataset(conn, database)
            plan = build_reset_plan(dataset, seed_tables=seed_tables, prefixes=prefixes)
            return build_reset_report(
                plan, environment=environment, database=database, prefixes=prefixes,
                execute=False, missing_tables=missing,
            )
        with conn.begin():  # 单事务：任一步失败整体回滚
            _verify_current_db(conn, database)
            dataset, missing = _fetch_dataset(conn, database)
            missing_required = sorted(set(missing) & set(DELETE_STEPS))
            if missing_required:
                raise InventoryError(
                    f"缺少删除所依赖的表 {missing_required}，已拒绝执行（可先 dry-run 查看）"
                )
            plan = build_reset_plan(dataset, seed_tables=seed_tables, prefixes=prefixes)
            deleted = apply_deletes(conn, plan)
        return build_reset_report(
            plan, environment=environment, database=database, prefixes=prefixes,
            execute=True, deleted_counts=deleted, missing_tables=missing,
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings: Any = None
    try:
        prefixes = inv.resolve_prefixes(args.test_prefix)  # 空/纯空白前缀在此 fail closed
        # 连接前守卫：--execute 缺精确 --confirm 时在此 fail closed，不触后端/连接
        ensure_reset_invocation(args.env, execute=args.execute, confirm=args.confirm)
        # 后端 Settings 依 ENVIRONMENT 选择 env 文件；显式 --env 必须先于导入生效
        os.environ["ENVIRONMENT"] = args.env
        settings, create_sync_engine = _load_backend()
        ensure_reset_allowed(
            args.env, settings.DATABASE_NAME, settings.DATABASE_TYPE,
            execute=args.execute, confirm=args.confirm,
        )
        engine = create_sync_engine()
        try:
            report = run_reset(
                engine, settings.DATABASE_NAME,
                seed_tables=inv.load_seed_tables(inv.SEED_DIR),
                prefixes=prefixes, environment=args.env, execute=args.execute,
                confirm=args.confirm,
            )
        finally:
            engine.dispose()
    except InventoryError as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # 连接/驱动/删除错误：脱敏后 fail closed
        secrets = [getattr(settings, "DATABASE_PASSWORD", "") or ""] if settings is not None else []
        print(f"错误: 重置失败({type(exc).__name__}): {inv.sanitize_error(exc, secrets)}", file=sys.stderr)
        return 2
    print(render_json(report) if args.format == "json" else render_table(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
