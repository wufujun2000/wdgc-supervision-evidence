#!/usr/bin/env python3
"""开发测试库小程序联调场景一键种子脚本（T-0037 DoD #18）。

仅限 ``dev / wdgc_supervision_test``，默认 ``dry-run``，绝不导入或触碰 Redis（DB1/DB2）：
1. ``--env`` 仅接受 ``dev``，其他值立即拒绝；
2. 默认 ``dry-run``，仅校验并输出计划摘要，不写库；
3. ``--execute`` 必须同时传入 ``--confirm wdgc_supervision_test``；
4. 连接前校验 ``DATABASE_TYPE == "mysql"`` 且 ``DATABASE_NAME == "wdgc_supervision_test"``；
5. 连接后执行 ``SELECT DATABASE()`` 二次核对（仅单元测试传 ``expected_database=None``）；
6. 所有企业与用户均采用 ``reset_test_data.py`` 默认识别的 ``E2E`` 前缀，支持幂等重跑与干净回收。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "src" / "backend"
SCRIPT_DIR = Path(__file__).resolve().parent
DEV_DATABASE_NAME = "wdgc_supervision_test"
BASELINE_VERSION_CODE = "v0.9-test-sa"
DEFAULT_JSON_PATH = REPO_ROOT / "docs" / "04-baseline-data" / "standard_nodes_215_v20261130.json"

ENTERPRISE_CODE = "E2E-MP-ENT-01"
ENTERPRISE_NAME = "E2E-小程序联调示范监理公司"
DEFAULT_TEST_PASSWORD_ENV = "WDGC_MP_E2E_PASSWORD"
DEFAULT_DEV_PASSWORD = "E2e@Demo2026"

DEMO_USERS: tuple[dict[str, Any], ...] = (
    {"username": "e2e_mp_owner_sz", "name": "E2E-拥有者兼总监", "mobile": "13900010001", "emp_no": "E2E001"},
    {"username": "e2e_mp_sz", "name": "E2E-项目总监", "mobile": "13900010002", "emp_no": "E2E002"},
    {"username": "e2e_mp_sp", "name": "E2E-专监", "mobile": "13900010003", "emp_no": "E2E003"},
    {"username": "e2e_mp_sa", "name": "E2E-监理员", "mobile": "13900010004", "emp_no": "E2E004"},
    {"username": "e2e_mp_admin", "name": "E2E-企业管理员", "mobile": "13900010005", "emp_no": "E2E005"},
    {"username": "e2e_mp_idle", "name": "E2E-无项目成员", "mobile": "13900010006", "emp_no": "E2E006"},
)

DEMO_PROJECTS: tuple[dict[str, Any], ...] = (
    {"code": "E2E-MP-PRJ-PREP", "name": "E2E-城北筹备中基坑工程", "short_name": "E2E筹备项目", "status": 2},
    {"code": "E2E-MP-PRJ-RUN", "name": "E2E-城西在监综合体工程", "short_name": "E2E在监项目", "status": 0},
    {"code": "E2E-MP-PRJ-STOP", "name": "E2E-城南已停工支护工程", "short_name": "E2E停工项目", "status": 1},
    {"code": "E2E-MP-PRJ-DONE", "name": "E2E-城东已竣工示范工程", "short_name": "E2E竣工项目", "status": 3},
)

DEMO_EXT_NODES: tuple[dict[str, Any], ...] = (
    {
        "node_code": "A-1-E1",
        "volume": 1,
        "category_code": "01",
        "stage_code": "02",
        "capture_mode": "V",
        "min_duty_role": "SP",
        "process_name": "E2E扩展-深基坑钢支撑预加轴力复核",
    },
    {
        "node_code": "A-4-E1",
        "volume": 4,
        "category_code": "04",
        "stage_code": "02",
        "capture_mode": "P",
        "min_duty_role": "SA",
        "process_name": "E2E扩展-连墙件拉结点巡检抽拍",
    },
)


def _load_script_module(name: str, filename: str) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


inv = _load_script_module("data_inventory", "data_inventory.py")
baseline_seed = _load_script_module("seed_test_baseline_v09", "seed_test_baseline_v09.py")
SeedError = inv.InventoryError


def _ensure_backend_on_path() -> None:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))


def ensure_invocation_allowed(environment: str, *, execute: bool, confirm: str | None) -> None:
    """连接前参数守卫（fail closed）：仅 dev，--execute 必带精确库名确认。"""
    if environment != "dev":
        raise SeedError(f"仅支持 dev 环境，{environment!r} 已拒绝（严禁写入生产/预发）")
    if execute and confirm != DEV_DATABASE_NAME:
        raise SeedError(f"--execute 必须同时传入 --confirm {DEV_DATABASE_NAME}（精确匹配），已拒绝")


def ensure_database_allowed(
    environment: str,
    database_name: str,
    database_type: str,
    *,
    execute: bool,
    confirm: str | None,
) -> None:
    """连接前完整环境守卫（fail closed）。"""
    ensure_invocation_allowed(environment, execute=execute, confirm=confirm)
    if database_type != "mysql":
        raise SeedError(f"仅支持 MySQL 目标库，当前 DATABASE_TYPE={database_type!r}，已拒绝")
    if database_name != DEV_DATABASE_NAME:
        raise SeedError(f"目标库必须为 {DEV_DATABASE_NAME!r}，当前配置不符，已拒绝")


def build_plan_summary() -> dict[str, Any]:
    return {
        "enterprise_code": ENTERPRISE_CODE,
        "baseline_version_code": BASELINE_VERSION_CODE,
        "user_count": len(DEMO_USERS),
        "usernames": [u["username"] for u in DEMO_USERS],
        "project_count": len(DEMO_PROJECTS),
        "projects": [{"code": p["code"], "status": p["status"]} for p in DEMO_PROJECTS],
        "ext_node_codes": [n["node_code"] for n in DEMO_EXT_NODES],
        "reset_prefix": "E2E",
        "touches_redis": False,
    }


def seed_mp_e2e_scenario_sync(
    engine: Any,
    *,
    password: str = DEFAULT_DEV_PASSWORD,
    expected_database: str | None = DEV_DATABASE_NAME,
    baseline_json_path: Path = DEFAULT_JSON_PATH,
) -> dict[str, Any]:
    """在单事务内幂等写入小程序联调场景数据（SQLite 单元测试传 expected_database=None）。"""
    _ensure_backend_on_path()
    from sqlalchemy import select, text
    from sqlalchemy.orm import Session

    from app.modules.platform.enterprise.model import EnterpriseModel
    from app.modules.platform.node_library.model import PlatStandardNodeModel
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel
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
    from app.utils.password_util import PwdUtil

    if expected_database is not None:
        with engine.connect() as conn:
            actual_db = conn.execute(text("SELECT DATABASE()")).scalar()
            if actual_db != expected_database:
                raise SeedError(f"数据库连接核对失败：期望 {expected_database!r}，实际 {actual_db!r}，已中止")

    # 确保 v0.9-test-sa 基线存在（复用既有幂等函数）
    rows = baseline_seed.load_validated_rows(baseline_json_path)
    baseline_res = baseline_seed.seed_test_baseline_sync(
        engine,
        rows,
        version_code=BASELINE_VERSION_CODE,
        expected_database=expected_database,
    )
    baseline_version_id = int(baseline_res["version_id"])

    password_hash = PwdUtil.hash_password(password)
    now = datetime.now(UTC)

    with Session(engine) as session, session.begin():
        # 1. 测试企业
        ent = session.scalar(select(EnterpriseModel).where(EnterpriseModel.enterprise_code == ENTERPRISE_CODE))
        if ent is None:
            ent = EnterpriseModel(
                enterprise_code=ENTERPRISE_CODE,
                name=ENTERPRISE_NAME,
                credit_code="91110105E2EMP00001",
                status=1,
                description="T-0037 小程序联调测试企业（可被 reset_test_data.py 回收）",
            )
            session.add(ent)
            session.flush()
        tenant_id = int(ent.id)

        # 2. 6 个测试账号 + 复用「普通用户」角色（data_scope=1 仅本人，确保 current/info 自查可见）+ 企业成员
        default_role = session.scalar(
            select(RoleModel).where(
                RoleModel.name == "普通用户",
                RoleModel.is_deleted.is_(False),
                RoleModel.status == 0,
            )
        )
        if default_role is None:
            if expected_database is not None:
                raise SeedError("目标库缺失种子角色「普通用户」（data_scope=1），已中止以免账号无法读取 current/info")
            print("[seed_mp_e2e_scenario] WARNING: 未找到「普通用户」角色，跳过角色挂接（仅限无角色表的极简测试库）", file=sys.stderr)
        users_by_name: dict[str, UserModel] = {}
        members_by_name: dict[str, BizTenantMemberModel] = {}
        for spec in DEMO_USERS:
            user = session.scalar(select(UserModel).where(UserModel.username == spec["username"]))
            if user is None:
                user = UserModel(
                    username=spec["username"],
                    password=password_hash,
                    name=spec["name"],
                    mobile=spec["mobile"],
                    is_superuser=False,
                    status=0,
                    pwd_must_change=False,
                    description="T-0037 E2E 小程序联调账号",
                )
                session.add(user)
                session.flush()
            if default_role is not None and all(r.id != default_role.id for r in user.roles):
                user.roles.append(default_role)
                session.flush()
            users_by_name[spec["username"]] = user

            member = session.scalar(
                select(BizTenantMemberModel).where(
                    BizTenantMemberModel.tenant_id == tenant_id,
                    BizTenantMemberModel.user_id == user.id,
                )
            )
            if member is None:
                member = BizTenantMemberModel(
                    tenant_id=tenant_id,
                    user_id=user.id,
                    emp_no=spec["emp_no"],
                    status=0,
                )
                session.add(member)
                session.flush()
            members_by_name[spec["username"]] = member

        # 3. 企业拥有者 + 企业管理员
        owner_member = members_by_name["e2e_mp_owner_sz"]
        if session.scalar(select(BizTenantOwnerModel).where(BizTenantOwnerModel.tenant_id == tenant_id)) is None:
            session.add(BizTenantOwnerModel(tenant_id=tenant_id, member_id=owner_member.id, version=1))
            session.flush()

        admin_member = members_by_name["e2e_mp_admin"]
        admin_row = session.scalar(
            select(BizTenantAdminModel).where(
                BizTenantAdminModel.tenant_id == tenant_id,
                BizTenantAdminModel.member_id == admin_member.id,
            )
        )
        if admin_row is None:
            admin_row = BizTenantAdminModel(tenant_id=tenant_id, member_id=admin_member.id)
            session.add(admin_row)
            session.flush()
            for perm in ("project_manage", "tenant_evidence_export"):
                session.add(BizTenantAdminPermissionModel(tenant_id=tenant_id, admin_id=admin_row.id, permission_code=perm))
            session.flush()

        # 4. 4 态项目 + 锁定 v0.9-test-sa
        projects_by_code: dict[str, BizProjectModel] = {}
        for pspec in DEMO_PROJECTS:
            proj = session.scalar(
                select(BizProjectModel).where(
                    BizProjectModel.tenant_id == tenant_id,
                    BizProjectModel.project_code == pspec["code"],
                )
            )
            if proj is None:
                proj = BizProjectModel(
                    tenant_id=tenant_id,
                    project_code=pspec["code"],
                    name=pspec["name"],
                    short_name=pspec["short_name"],
                    status=pspec["status"],
                    region_province="北京市",
                    region_city="北京市",
                    region_district="朝阳区",
                    address="E2E 示范联调工地",
                    actual_start_date=date.today() - timedelta(days=90),
                    actual_completion_date=(date.today() - timedelta(days=5)) if pspec["status"] == 3 else None,
                    description="T-0037 四态项目联调样本",
                )
                session.add(proj)
                session.flush()
            projects_by_code[pspec["code"]] = proj

            lock = session.scalar(
                select(BizProjectBaselineLockModel).where(
                    BizProjectBaselineLockModel.tenant_id == tenant_id,
                    BizProjectBaselineLockModel.project_id == proj.id,
                    BizProjectBaselineLockModel.status == 0,
                )
            )
            if lock is None:
                session.add(
                    BizProjectBaselineLockModel(
                        tenant_id=tenant_id,
                        project_id=proj.id,
                        baseline_version_id=baseline_version_id,
                        lock_version=1,
                        status=0,
                        locked_time=now,
                    )
                )
                session.flush()

        # 5. 项目成员任命（严格遵守每项目至多 1 名在任 SZ）
        def ensure_appt(proj_code: str, username: str, role_code: str, hazards: tuple[str, ...] = ()) -> None:
            proj = projects_by_code[proj_code]
            member = members_by_name[username]
            appt = session.scalar(
                select(BizProjectMemberModel).where(
                    BizProjectMemberModel.tenant_id == tenant_id,
                    BizProjectMemberModel.project_id == proj.id,
                    BizProjectMemberModel.member_id == member.id,
                    BizProjectMemberModel.status == 0,
                )
            )
            if appt is None:
                appt = BizProjectMemberModel(
                    tenant_id=tenant_id,
                    project_id=proj.id,
                    member_id=member.id,
                    role_code=role_code,
                    status=0,
                )
                session.add(appt)
                session.flush()
            for hc in hazards:
                exists_h = session.scalar(
                    select(BizProjectMemberHazardModel).where(
                        BizProjectMemberHazardModel.tenant_id == tenant_id,
                        BizProjectMemberHazardModel.project_member_id == appt.id,
                        BizProjectMemberHazardModel.hazard_code == hc,
                    )
                )
                if exists_h is None:
                    session.add(
                        BizProjectMemberHazardModel(
                            tenant_id=tenant_id,
                            project_member_id=appt.id,
                            hazard_code=hc,
                        )
                    )

        ensure_appt("E2E-MP-PRJ-RUN", "e2e_mp_owner_sz", "SZ")
        ensure_appt("E2E-MP-PRJ-RUN", "e2e_mp_sp", "SP", ("01", "02", "04"))
        ensure_appt("E2E-MP-PRJ-RUN", "e2e_mp_sa", "SA")
        ensure_appt("E2E-MP-PRJ-PREP", "e2e_mp_sz", "SZ")
        ensure_appt("E2E-MP-PRJ-PREP", "e2e_mp_sp", "SP", ("01", "02"))
        ensure_appt("E2E-MP-PRJ-PREP", "e2e_mp_sa", "SA")
        ensure_appt("E2E-MP-PRJ-STOP", "e2e_mp_sz", "SZ")
        ensure_appt("E2E-MP-PRJ-STOP", "e2e_mp_sp", "SP", ("01",))
        ensure_appt("E2E-MP-PRJ-DONE", "e2e_mp_sz", "SZ")
        ensure_appt("E2E-MP-PRJ-DONE", "e2e_mp_sp", "SP", ("01",))

        # 6. 示例扩展节点
        ext_by_code: dict[str, BizTenantNodeExtModel] = {}
        for nspec in DEMO_EXT_NODES:
            ext = session.scalar(
                select(BizTenantNodeExtModel).where(
                    BizTenantNodeExtModel.tenant_id == tenant_id,
                    BizTenantNodeExtModel.node_code == nspec["node_code"],
                )
            )
            if ext is None:
                ext = BizTenantNodeExtModel(
                    tenant_id=tenant_id,
                    node_code=nspec["node_code"],
                    volume=nspec["volume"],
                    category_code=nspec["category_code"],
                    stage_code=nspec["stage_code"],
                    capture_mode=nspec["capture_mode"],
                    min_duty_role=nspec["min_duty_role"],
                    process_name=nspec["process_name"],
                    base_version_id=baseline_version_id,
                    status=0,
                )
                session.add(ext)
                session.flush()
            ext_by_code[nspec["node_code"]] = ext

        # 7. 示例节点任务（含在监四态样本、停工/竣工历史隐患只读样本）
        std_node = session.scalar(
            select(PlatStandardNodeModel)
            .where(
                PlatStandardNodeModel.version_id == baseline_version_id,
                PlatStandardNodeModel.is_deleted.is_(False),
            )
            .order_by(PlatStandardNodeModel.id)
            .limit(1)
        )
        assert std_node is not None

        def ensure_node(
            proj_code: str,
            site_part: str,
            *,
            node_status: str,
            has_defect: bool = False,
            submit_note: str | None = None,
            rectify_note: str | None = None,
            rectify_deadline: datetime | None = None,
            submitted_by: str | None = None,
            use_ext: bool = False,
            review_content: str | None = None,
        ) -> BizProjectNodeModel:
            proj = projects_by_code[proj_code]
            existing = session.scalar(
                select(BizProjectNodeModel).where(
                    BizProjectNodeModel.tenant_id == tenant_id,
                    BizProjectNodeModel.project_id == proj.id,
                    BizProjectNodeModel.site_part == site_part,
                )
            )
            if existing is None:
                ext_node = ext_by_code["A-4-E1"]
                existing = BizProjectNodeModel(
                    tenant_id=tenant_id,
                    project_id=proj.id,
                    node_source="ext" if use_ext else "baseline",
                    standard_node_id=None if use_ext else std_node.id,
                    tenant_node_ext_id=ext_node.id if use_ext else None,
                    baseline_version_id=baseline_version_id,
                    node_code=ext_node.node_code if use_ext else std_node.node_code,
                    category_code=ext_node.category_code if use_ext else std_node.category_code,
                    stage_code=ext_node.stage_code if use_ext else std_node.stage_code,
                    capture_mode=ext_node.capture_mode if use_ext else std_node.capture_mode,
                    min_duty_role=(ext_node.min_duty_role or "SA") if use_ext else (std_node.min_duty_role or "SA"),
                    process_name=ext_node.process_name if use_ext else std_node.process_name,
                    site_part=site_part,
                    node_status=node_status,
                    has_defect=has_defect,
                    submit_note=submit_note,
                    rectify_note=rectify_note,
                    rectify_deadline=rectify_deadline,
                    submitted_by_user_id=users_by_name[submitted_by].id if submitted_by else None,
                    submitted_role="SA" if submitted_by == "e2e_mp_sa" else ("SP" if submitted_by == "e2e_mp_sp" else None),
                    submitted_at=now - timedelta(days=3) if submitted_by else None,
                    lock_version=1 if node_status != "pending" else 0,
                )
                session.add(existing)
                session.flush()
            if review_content:
                has_rev = session.scalar(
                    select(BizProjectNodeReviewModel).where(
                        BizProjectNodeReviewModel.tenant_id == tenant_id,
                        BizProjectNodeReviewModel.project_node_id == existing.id,
                    )
                )
                if has_rev is None:
                    reviewer_user = users_by_name["e2e_mp_owner_sz" if proj_code == "E2E-MP-PRJ-RUN" else "e2e_mp_sz"]
                    session.add(
                        BizProjectNodeReviewModel(
                            tenant_id=tenant_id,
                            project_id=proj.id,
                            project_node_id=existing.id,
                            reviewer_user_id=reviewer_user.id,
                            reviewer_role="SZ",
                            review_type="annotation",
                            content=review_content,
                            project_status_at_review=proj.status,
                        )
                    )
            return existing

        ensure_node("E2E-MP-PRJ-RUN", "E2E-1#基坑东侧-待留证", node_status="pending")
        ensure_node("E2E-MP-PRJ-RUN", "E2E-扩展点位-待留证", node_status="pending", use_ext=True)
        ensure_node(
            "E2E-MP-PRJ-RUN",
            "E2E-1#基坑南侧-待整改",
            node_status="pending_rectify",
            has_defect=True,
            submit_note="现场支护位移监测点保护缺失（独立隐患说明样本）",
            rectify_deadline=now + timedelta(days=3),
            submitted_by="e2e_mp_sa",
        )
        ensure_node(
            "E2E-MP-PRJ-RUN",
            "E2E-1#基坑北侧-已销项",
            node_status="closed_rectified",
            has_defect=True,
            submit_note="排水沟淤堵（原隐患说明）",
            rectify_note="已完成清淤并复查合格（独立复查销项说明）",
            submitted_by="e2e_mp_sp",
            review_content="总监复核：资料齐备，同意留档。",
        )
        ensure_node(
            "E2E-MP-PRJ-STOP",
            "E2E-停工工点-历史隐患",
            node_status="pending_rectify",
            has_defect=True,
            submit_note="停工前记录的隐患说明，只读保留",
            submitted_by="e2e_mp_sp",
            review_content="停工期间总监补充批注留痕。",
        )
        ensure_node(
            "E2E-MP-PRJ-DONE",
            "E2E-竣工工点-历史销项",
            node_status="closed_rectified",
            has_defect=True,
            submit_note="竣工前隐患上报说明",
            rectify_note="竣工前复查销项说明",
            submitted_by="e2e_mp_sp",
            review_content="竣工后总监归档批注。",
        )

        project_ids = {code: int(p.id) for code, p in projects_by_code.items()}

    return {
        "status": "seeded",
        "tenant_id": tenant_id,
        "enterprise_code": ENTERPRISE_CODE,
        "baseline_version_code": BASELINE_VERSION_CODE,
        "baseline_version_id": baseline_version_id,
        "users": [u["username"] for u in DEMO_USERS],
        "projects": project_ids,
        "ext_nodes": [n["node_code"] for n in DEMO_EXT_NODES],
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="小程序 dev/test 联调场景一键种子脚本（默认 dry-run）")
    parser.add_argument("--env", default="dev", help="目标环境（仅允许 dev）")
    parser.add_argument("--execute", action="store_true", help="实际写库（须同时传 --confirm wdgc_supervision_test）")
    parser.add_argument("--confirm", default=None, help="精确库名确认：wdgc_supervision_test")
    parser.add_argument("--password", default=None, help=f"联调账号口令（默认读环境变量 {DEFAULT_TEST_PASSWORD_ENV} 或开发默认口令）")
    parser.add_argument("--format", choices=("text", "json"), default="json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    ensure_invocation_allowed(args.env, execute=args.execute, confirm=args.confirm)
    summary = build_plan_summary()

    if not args.execute:
        payload = {"mode": "dry_run", "summary": summary}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    _ensure_backend_on_path()
    os.environ.setdefault("ENVIRONMENT", "dev")
    from sqlalchemy import create_engine

    from app.config.setting import settings

    ensure_database_allowed(
        args.env,
        settings.DATABASE_NAME,
        settings.DATABASE_TYPE,
        execute=True,
        confirm=args.confirm,
    )
    engine = create_engine(settings.DATABASE_SYNC_URI, echo=False, pool_pre_ping=True)
    pwd = args.password or os.environ.get(DEFAULT_TEST_PASSWORD_ENV) or DEFAULT_DEV_PASSWORD
    try:
        result = seed_mp_e2e_scenario_sync(
            engine,
            password=pwd,
            expected_database=DEV_DATABASE_NAME,
        )
    finally:
        engine.dispose()
    print(json.dumps({"mode": "execute", "result": result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
