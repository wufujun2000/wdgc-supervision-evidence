#!/usr/bin/env python3
"""开发测试库临时基线初始化脚本（DEC-005 §五：仅限 dev / wdgc_supervision_test，默认 dry-run）。

范围与安全契约
==============
- 用途：在开发/测试库显式写入临时测试基线版本（默认 ``v0.9-test-sa``），
  将 ``docs/04-baseline-data/standard_nodes_215_v20261130.json`` 的 215 条标准节点
  全部显式标注为 ``min_duty_role="SA"`` 并发布为可用版本（status=1），
  以便在不放宽后端强门禁（未标注返回 409 NODE_DUTY_ROLE_UNLABELED）的前提下解锁联调。
- 严禁用于生产（门禁 G-01）：
  1. ``--env`` 仅接受 ``dev``，prod/staging 一律拒绝；
  2. ``--version-code`` 必须包含 ``test``（不区分大小写），拒绝正式版本编码如 ``v1.0-prod``；
  3. 默认 **dry-run** 仅校验 215 JSON 并输出计划摘要，不写库；
  4. 实际写库必须同时显式传入 ``--execute`` 与 ``--confirm wdgc_supervision_test``；
  5. 连接前核对 ``DATABASE_TYPE == "mysql"`` 且 ``DATABASE_NAME == "wdgc_supervision_test"``，
     连接后执行 ``SELECT DATABASE()`` 二次核对；
  6. 幂等：若目标 ``version_code`` 已存在则返回 ``already_exists`` 且不覆写。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "src" / "backend"
DEFAULT_JSON_PATH = REPO_ROOT / "docs" / "04-baseline-data" / "standard_nodes_215_v20261130.json"
DEFAULT_VERSION_CODE = "v0.9-test-sa"
DEFAULT_VERSION_NAME = "TEST 临时测试基线（215节点全标SA，严禁进生产）"
DEFAULT_SOURCE_BASIS = "DEC-005 §五 测试期临时基线（严禁进生产）"
DEV_DATABASE_NAME = "wdgc_supervision_test"
SCRIPT_DIR = Path(__file__).resolve().parent


def _load_inventory() -> Any:
    if "data_inventory" in sys.modules:
        return sys.modules["data_inventory"]
    spec = importlib.util.spec_from_file_location("data_inventory", SCRIPT_DIR / "data_inventory.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["data_inventory"] = mod
    spec.loader.exec_module(mod)
    return mod


inv = _load_inventory()
SeedError = inv.InventoryError


def _ensure_backend_on_path() -> None:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))


def validate_version_code(version_code: str) -> str:
    """强制版本编码包含 test（不区分大小写），防止误写正式生产版本号。"""
    code = (version_code or "").strip()
    if not code or len(code) > 32:
        raise SeedError(f"version_code 长度必须在 1~32 之间，收到: {version_code!r}")
    if "test" not in code.lower():
        raise SeedError(f"仅允许写入测试基线版本号（必须包含 'test'），已拒绝: {version_code!r}")
    return code


def ensure_seed_invocation(
    environment: str,
    *,
    version_code: str,
    execute: bool,
    confirm: str | None,
) -> str:
    """连接前参数守卫（fail closed）：仅 dev + 含 test 版本号；--execute 必须精确确认库名。"""
    if environment != "dev":
        raise SeedError(f"仅支持 dev 环境，{environment!r} 已拒绝（严禁写入生产/预发）")
    code = validate_version_code(version_code)
    if execute and confirm != DEV_DATABASE_NAME:
        raise SeedError(f"--execute 必须同时传入 --confirm {DEV_DATABASE_NAME}（精确匹配），已拒绝")
    return code


def ensure_seed_allowed(
    environment: str,
    database_name: str,
    database_type: str,
    *,
    version_code: str,
    execute: bool,
    confirm: str | None,
) -> str:
    """连接前完整环境守卫（fail closed）。"""
    code = ensure_seed_invocation(environment, version_code=version_code, execute=execute, confirm=confirm)
    if database_type != "mysql":
        raise SeedError(f"仅支持 MySQL 目标库，当前 DATABASE_TYPE={database_type!r}，已拒绝")
    if database_name != DEV_DATABASE_NAME:
        raise SeedError(f"目标库必须为 {DEV_DATABASE_NAME!r}，当前配置不符，已拒绝（防止误连生产）")
    return code


def load_validated_rows(json_path: Path) -> list[Any]:
    """解析并校验 215 条标准节点 JSON（复用后端契约校验，不自动推导 min_duty_role）。"""
    _ensure_backend_on_path()
    from app.modules.platform.node_library.service import load_standard_nodes_json

    if not json_path.is_file():
        raise SeedError(f"标准节点 JSON 不存在: {json_path}")
    return load_standard_nodes_json(json_path)


def seed_test_baseline_sync(
    engine: Any,
    rows: list[Any],
    *,
    version_code: str = DEFAULT_VERSION_CODE,
    version_name: str = DEFAULT_VERSION_NAME,
    source_basis: str = DEFAULT_SOURCE_BASIS,
    expected_database: str | None = DEV_DATABASE_NAME,
) -> dict[str, Any]:
    """在单事务内幂等写入测试基线（215 条显式全标 min_duty_role='SA' 并发布）。

    注意：SQLite 单元测试可传 ``expected_database=None``；真实 MySQL 必须传入 ``wdgc_supervision_test``。
    """
    code = validate_version_code(version_code)
    if not rows:
        raise SeedError("标准节点列表为空，拒绝写入")

    _ensure_backend_on_path()
    from sqlalchemy import func, select, text
    from sqlalchemy.orm import Session

    from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
    from evidence_contract import CaptureMode

    if expected_database is not None:
        with engine.connect() as conn:
            actual_db = conn.execute(text("SELECT DATABASE()")).scalar()
            if actual_db != expected_database:
                raise SeedError(f"数据库连接核对失败：期望 {expected_database!r}，实际 {actual_db!r}，已中止")

    with Session(engine) as session, session.begin():
        existing = session.scalar(
            select(PlatNodeBaselineVersionModel).where(
                PlatNodeBaselineVersionModel.version_code == code,
            )
        )
        if existing is not None:
            if existing.is_deleted:
                raise SeedError(
                    f"基线版本 {code!r} 存在历史软删记录占用唯一键，请更换测试版本号或清理后再初始化"
                )
            role_rows = session.execute(
                select(PlatStandardNodeModel.min_duty_role, func.count(PlatStandardNodeModel.id))
                .where(
                    PlatStandardNodeModel.version_id == existing.id,
                    PlatStandardNodeModel.status == 0,
                    PlatStandardNodeModel.is_deleted.is_(False),
                )
                .group_by(PlatStandardNodeModel.min_duty_role)
            ).all()
            dist = {(role if role is not None else "UNLABELED"): int(cnt) for role, cnt in role_rows}
            role_summary = next(iter(dist)) if len(dist) == 1 else ("mixed" if dist else None)
            return {
                "status": "already_exists",
                "read_only": False,
                "version_id": int(existing.id),
                "version_code": existing.version_code,
                "node_count": int(existing.node_count),
                "v_count": int(existing.v_count),
                "p_count": int(existing.p_count),
                "min_duty_role": role_summary,
                "duty_role_distribution": dist,
            }

        v_count = sum(1 for r in rows if r.capture_mode is CaptureMode.VIDEO_PLUS_PHOTO or str(r.capture_mode) == "V")
        p_count = len(rows) - v_count
        version = PlatNodeBaselineVersionModel(
            version_code=code,
            name=version_name,
            source_basis=source_basis,
            remark="DEC-005 §五 测试期临时全标 SA 基线（严禁晋升或导入生产）",
            status=1,
            node_count=len(rows),
            v_count=v_count,
            p_count=p_count,
            published_time=datetime.now(UTC),
        )
        session.add(version)
        session.flush()

        for row in rows:
            session.add(
                PlatStandardNodeModel(
                    version_id=version.id,
                    node_code=row.node_code,
                    volume=row.volume,
                    seq=row.seq,
                    category_code=row.category_code,
                    stage_code=row.stage_code,
                    capture_mode=str(row.capture_mode),
                    min_duty_role="SA",  # 测试基线显式落标 SA；代码与模型层绝不隐式兜底
                    process_name=row.process_name,
                    risk_desc=row.risk_desc,
                    supervision_duty=row.supervision_duty,
                    capture_timing=row.capture_timing,
                    capture_content=row.capture_content,
                    related_documents=row.related_documents,
                    sub_table_group=row.sub_table_group,
                    sub_table=row.sub_table,
                    status=0,
                )
            )
        session.flush()
        version_id = int(version.id)

    return {
        "status": "created",
        "read_only": False,
        "version_id": version_id,
        "version_code": code,
        "node_count": len(rows),
        "v_count": v_count,
        "p_count": p_count,
        "min_duty_role": "SA",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="seed_test_baseline_v09.py",
        description="开发测试库临时基线初始化（默认 dry-run；仅限 dev / wdgc_supervision_test；严禁进生产）",
    )
    parser.add_argument(
        "--env",
        choices=("dev",),
        default="dev",
        help="仅支持 dev；prod/staging 一律拒绝",
    )
    parser.add_argument(
        "--version-code",
        default=DEFAULT_VERSION_CODE,
        help=f"临时基线版本编码（必须含 test，默认 {DEFAULT_VERSION_CODE}）",
    )
    parser.add_argument(
        "--json-path",
        type=Path,
        default=DEFAULT_JSON_PATH,
        help="标准节点 JSON 路径（默认 docs/04-baseline-data/standard_nodes_215_v20261130.json）",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="实际写入测试库（默认 dry-run 只做校验与规划输出）",
    )
    parser.add_argument(
        "--confirm",
        default=None,
        metavar="DB_NAME",
        help=f"写入确认串：必须精确等于 {DEV_DATABASE_NAME}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        code = ensure_seed_invocation(
            args.env,
            version_code=args.version_code,
            execute=args.execute,
            confirm=args.confirm,
        )
        rows = load_validated_rows(args.json_path)
        if not args.execute:
            v_count = sum(1 for r in rows if str(r.capture_mode) == "V")
            print(
                json.dumps(
                    {
                        "status": "dry_run",
                        "read_only": True,
                        "environment": args.env,
                        "target_database": DEV_DATABASE_NAME,
                        "version_code": code,
                        "planned_node_count": len(rows),
                        "v_count": v_count,
                        "p_count": len(rows) - v_count,
                        "explicit_min_duty_role": "SA",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        os.environ["ENVIRONMENT"] = args.env
        settings, engine_factory = inv._load_backend()
        ensure_seed_allowed(
            args.env,
            settings.DATABASE_NAME,
            str(settings.DATABASE_TYPE),
            version_code=code,
            execute=args.execute,
            confirm=args.confirm,
        )
        engine = engine_factory()
        try:
            result = seed_test_baseline_sync(
                engine,
                rows,
                version_code=code,
                expected_database=DEV_DATABASE_NAME,
            )
        finally:
            engine.dispose()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except SeedError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        # 脱敏输出异常类型，不泄露数据库密码或连接串
        print(f"ERROR: 初始化失败 ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
