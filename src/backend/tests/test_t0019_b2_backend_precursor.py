"""T-0019 B2 先导纯后端回归测试：7 权限码、双向域隔离、业务门禁、mp-password-login、项目档案与归档/作废接口。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from test_tenant_adr001 import _grant_menu_permissions
from test_tenant_platform_api import _login, _mk_user, _provision, _token

from app.common import error_codes
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.dependencies import require_mp_channel
from app.core.exceptions import CustomException
from app.core.security import decode_access_token
from app.core.tenant_permission import DELEGABLE_PERMISSIONS, PLATFORM_OWNER_TRANSFER_PERMISSION
from app.modules.platform.member.model import PlatIdentityAuditModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.system.log.model import OperationLogModel
from app.modules.tenant.node_ext.service import ProjectBaselineLockService
from app.modules.tenant.project.model import BizProjectModel
from app.modules.tenant.project_node.model import BizProjectNodeReviewModel
from app.modules.tenant.project_node.schema import ProjectNodeSubmitSchema

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_PROJ_MIG_PATH = _BACKEND_DIR / "app" / "alembic" / "versions" / "2026_12_13_2350_c5d6e7f8a9b0.py"


def _publish_baseline(version_code: str, nodes: list[StandardNodeRowSchema]) -> tuple[int, dict[str, int]]:
    async def _do() -> tuple[int, dict[str, int]]:
        async with async_db_session() as db:
            svc = BaselineService(db)
            draft = await svc.create_draft_version(
                BaselineVersionCreateSchema(version_code=version_code, name=f"基线 {version_code}")
            )
            await svc.import_nodes(draft.id, nodes)
            await svc.publish_version(draft.id)
            rows = await svc.list_nodes(draft.id)
            return draft.id, {r.node_code: r.id for r in rows}

    return asyncio.run(_do())


def _create_member_and_login(
    client: TestClient, auth_headers: dict, owner_headers: dict
) -> tuple[int, dict, dict]:
    uid, uname, pwd = _mk_user(client, auth_headers)
    member = client.post("/tenant/members", json={"user_id": uid}, headers=owner_headers).json()["data"]
    hdr = _login(client, uname, pwd)
    return uid, member, hdr


def _mp_headers(headers: dict[str, str]) -> dict[str, str]:
    """将登录会话切换为小程序 channel=mp，供 require_mp_channel 保护的现场提交/销项接口使用。"""
    session_id = decode_access_token(_token(headers)).sub
    key = f"user_session:{session_id}"
    session = json.loads(_mock_redis_store[key])
    session["channel"] = "mp"
    _mock_redis_store[key] = json.dumps(session).encode()
    return headers



def _find_menu_ids(client: TestClient, admin_headers: dict, perms: set[str]) -> list[int]:
    tree = client.get("/system/menu/tree", headers=admin_headers).json()["data"]
    found: list[int] = []

    def walk(nodes: list[dict]) -> None:
        for node in nodes:
            if node.get("permission") in perms:
                found.append(int(node["id"]))
            walk(node.get("children") or [])

    walk(tree)
    return found


class TestT0019PermissionsAndIsolation:
    def test_delegable_permissions_and_platform_transfer_constant(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        assert DELEGABLE_PERMISSIONS == frozenset(
            {
                "tenant_member_manage",
                "tenant_admin_manage",
                "project_manage",
                "project_member_assign",
                "tenant_audit_view",
                "tenant_node_ext_manage",
                "tenant_evidence_export",
            }
        )
        assert PLATFORM_OWNER_TRANSFER_PERMISSION == "module_platform:enterprise:transfer"

        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        _, m_adm1, hdr_adm1 = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_adm2, _ = _create_member_and_login(test_client, auth_headers, hdr_o)

        granted = test_client.post(
            "/tenant/admins",
            json={
                "member_id": m_adm1["id"],
                "permissions": ["tenant_admin_manage", "tenant_audit_view", "tenant_node_ext_manage"],
            },
            headers=hdr_o,
        )
        assert granted.status_code == 200, granted.text

        # 可转授自身持有的新增权限码，不可越权转授未持有的 tenant_evidence_export
        sub_ok = test_client.post(
            "/tenant/admins",
            json={"member_id": m_adm2["id"], "permissions": ["tenant_audit_view", "tenant_node_ext_manage"]},
            headers=hdr_adm1,
        )
        assert sub_ok.status_code == 200, sub_ok.text

        sub_exceed = test_client.post(
            "/tenant/admins",
            json={"member_id": m_adm2["id"], "permissions": ["tenant_evidence_export"]},
            headers=hdr_adm1,
        )
        assert sub_exceed.status_code == 403

    def test_tenant_audit_view_isolation_and_owner_audit(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_oa, u_oa, p_oa = _mk_user(test_client, auth_headers)
        ent_a = _provision(test_client, auth_headers, admin_user_id=uid_oa)
        hdr_oa = _login(test_client, u_oa, p_oa)

        uid_ob, u_ob, p_ob = _mk_user(test_client, auth_headers)
        ent_b = _provision(test_client, auth_headers, admin_user_id=uid_ob)
        hdr_ob = _login(test_client, u_ob, p_ob)

        # B 产生租户成员审计
        _create_member_and_login(test_client, auth_headers, hdr_ob)

        # A 创建管理员（初始仅含 project_manage，无 tenant_audit_view）
        _, m_adm, hdr_adm = _create_member_and_login(test_client, auth_headers, hdr_oa)
        test_client.post(
            "/tenant/admins",
            json={"member_id": m_adm["id"], "permissions": ["project_manage"]},
            headers=hdr_oa,
        )
        assert test_client.get("/tenant/owner-audit", headers=hdr_adm).status_code == 403
        assert test_client.get("/tenant/audit-logs", headers=hdr_adm).status_code == 403

        # 授予 tenant_audit_view 后放行，且严守租户隔离与 source='tenant'
        test_client.put(
            f"/tenant/admins/{m_adm['id']}/permissions",
            json={"permissions": ["tenant_audit_view"]},
            headers=hdr_oa,
        )
        assert test_client.get("/tenant/owner-audit", headers=hdr_adm).status_code == 200
        assert test_client.get("/tenant/owner-audit", headers=hdr_oa).status_code == 200

        logs_resp = test_client.get("/tenant/audit-logs", params={"page_size": 100}, headers=hdr_adm)
        assert logs_resp.status_code == 200, logs_resp.text
        logs_page = logs_resp.json()["data"]
        logs = logs_page["items"]
        assert logs and logs_page["total"] >= len(logs)
        assert all(row["tenant_id"] == ent_a["id"] and row["source"] == "tenant" for row in logs)
        assert all(row["tenant_id"] != ent_b["id"] for row in logs)

        filtered = test_client.get(
            "/tenant/audit-logs", params={"event_type": "admin_grant", "page_size": 100}, headers=hdr_adm
        )
        assert filtered.status_code == 200
        filtered_items = filtered.json()["data"]["items"]
        assert filtered_items
        assert all(row["event_type"] == "admin_grant" for row in filtered_items)

    def test_node_ext_manage_and_t06_read_tightening(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        v1_id, node_map = _publish_baseline(
            f"t19-v1-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="基坑核验V1",
                )
            ],
        )
        v2_id, _ = _publish_baseline(
            f"t19-v2-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SP",
                    process_name="基坑核验V2",
                )
            ],
        )

        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        _, m_pm, hdr_pm = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_assign, hdr_assign = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_exp, hdr_exp = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_ext, hdr_ext = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_sz, hdr_sz = _create_member_and_login(test_client, auth_headers, hdr_o)

        test_client.post("/tenant/admins", json={"member_id": m_pm["id"], "permissions": ["project_manage"]}, headers=hdr_o)
        test_client.post(
            "/tenant/admins", json={"member_id": m_assign["id"], "permissions": ["project_member_assign"]}, headers=hdr_o
        )
        test_client.post(
            "/tenant/admins", json={"member_id": m_exp["id"], "permissions": ["tenant_evidence_export"]}, headers=hdr_o
        )
        test_client.post(
            "/tenant/admins", json={"member_id": m_ext["id"], "permissions": ["tenant_node_ext_manage"]}, headers=hdr_o
        )

        prj = test_client.post("/tenant/projects", json={"name": "T06边界项目", "status": 0}, headers=hdr_o).json()["data"]
        pid = prj["id"]
        test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sz["id"], "role_code": "SZ"}, headers=hdr_o)
        # 切到 v1 再选加节点并加一条总监批注
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/baseline-lock/relock",
                json={"baseline_version_id": v1_id, "reason": "初始化基线v1"},
                headers=hdr_ext,
            ).status_code
            == 200
        )
        nid = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_map["A-1-1"], "site_part": "1#基坑"},
            headers=hdr_sz,
        ).json()["data"]["id"]
        test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid}/reviews",
            json={"content": "总监批注内容"},
            headers=hdr_sz,
        )

        # 仅持 project_manage 的管理员：禁止 relock 与创建扩展节点（必须 tenant_node_ext_manage）
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/baseline-lock/relock",
                json={"baseline_version_id": v2_id, "reason": "越权换锁"},
                headers=hdr_pm,
            ).status_code
            == 403
        )
        assert (
            test_client.post(
                "/tenant/node-ext",
                json={
                    "node_code": "A-1-E1",
                    "stage_code": "01",
                    "capture_mode": "P",
                    "process_name": "越权扩展",
                    "base_version_id": v1_id,
                },
                headers=hdr_pm,
            ).status_code
            == 403
        )

        # 仅持 project_member_assign 且未获项目任命的管理员（T-06）：保留项目列表和成员列表只读，拦截基线/节点/批注只读
        assert test_client.get("/tenant/projects/list", headers=hdr_assign).status_code == 200
        assert test_client.get(f"/tenant/projects/{pid}/members", headers=hdr_assign).status_code == 200
        assert test_client.get(f"/tenant/projects/{pid}/baseline-lock", headers=hdr_assign).status_code == 403
        assert test_client.get(f"/tenant/projects/{pid}/baseline-lock/available-versions", headers=hdr_assign).status_code == 403
        assert (
            test_client.get(
                f"/tenant/projects/{pid}/baseline-lock/diff",
                params={"target_version_id": v2_id},
                headers=hdr_assign,
            ).status_code
            == 403
        )
        assert test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_assign).status_code == 403
        assert test_client.get(f"/tenant/projects/{pid}/nodes/{nid}/reviews", headers=hdr_assign).status_code == 403
        assert test_client.get("/tenant/node-ext", headers=hdr_assign).status_code == 403

        # 持 tenant_evidence_export 管理员：可只读查看基线/节点/批注/扩展节点，不可写扩展或换锁
        assert test_client.get("/tenant/projects/list", headers=hdr_exp).status_code == 200
        assert test_client.get(f"/tenant/projects/{pid}/baseline-lock", headers=hdr_exp).status_code == 200
        assert test_client.get(f"/tenant/projects/{pid}/baseline-lock/available-versions", headers=hdr_exp).status_code == 200
        assert (
            test_client.get(
                f"/tenant/projects/{pid}/baseline-lock/diff",
                params={"target_version_id": v2_id},
                headers=hdr_exp,
            ).status_code
            == 200
        )
        assert test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_exp).status_code == 200
        assert test_client.get(f"/tenant/projects/{pid}/nodes/{nid}/reviews", headers=hdr_exp).status_code == 200
        assert test_client.get("/tenant/node-ext", headers=hdr_exp).status_code == 200
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/baseline-lock/relock",
                json={"baseline_version_id": v2_id, "reason": "只读角色越权换锁"},
                headers=hdr_exp,
            ).status_code
            == 403
        )

        # 持 tenant_node_ext_manage 管理员：可创建扩展、手标 min_duty_role 并换锁；同版本幂等换锁不重复记审计（P2-01）
        ext_create = test_client.post(
            "/tenant/node-ext",
            json={
                "node_code": "A-1-E1",
                "stage_code": "01",
                "capture_mode": "P",
                "process_name": "企业扩展基坑抽检",
                "base_version_id": v1_id,
            },
            headers=hdr_ext,
        )
        assert ext_create.status_code == 201, ext_create.text
        duty_patch = test_client.patch(
            "/tenant/node-ext/A-1-E1/duty-role",
            json={"min_duty_role": "SA"},
            headers=hdr_ext,
        )
        assert duty_patch.status_code == 200
        assert duty_patch.json()["data"]["min_duty_role"] == "SA"
        assert len(test_client.get("/tenant/node-ext", headers=hdr_ext).json()["data"]) >= 1

        relock_v2 = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v2_id, "reason": "切换至v2"},
            headers=hdr_ext,
        )
        assert relock_v2.status_code == 200 and relock_v2.json()["data"]["changed"] is True

        async def _count_relock_audits() -> int:
            async with async_db_session() as db:
                return int(
                    (
                        await db.scalar(
                            sa.select(sa.func.count(PlatIdentityAuditModel.id)).where(
                                PlatIdentityAuditModel.event_type == "project_baseline_relock"
                            )
                        )
                    )
                    or 0
                )

        before_cnt = asyncio.run(_count_relock_audits())
        idem_v2 = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v2_id, "reason": "幂等重发同版本"},
            headers=hdr_ext,
        )
        assert idem_v2.status_code == 200 and idem_v2.json()["data"]["changed"] is False
        assert asyncio.run(_count_relock_audits()) == before_cnt

    def test_p1_02_bidirectional_domain_isolation(self, test_client: TestClient, auth_headers: dict) -> None:
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        uid_m, _, hdr_m = _create_member_and_login(test_client, auth_headers, hdr_o)

        # 新建普通角色并赋给在任租户成员
        role_resp = test_client.post(
            "/system/role/create",
            json={"name": f"普通角色-{uuid.uuid4().hex[:6]}", "code": f"NOR_{uuid.uuid4().hex[:6]}"},
            headers=auth_headers,
        )
        assert role_resp.json()["success"] is True, role_resp.text
        role_id = role_resp.json()["data"]["id"]
        assert test_client.put(f"/system/user/update/{uid_m}", json={"role_ids": [role_id]}, headers=auth_headers).status_code == 200

        # 反向隔离：禁止给已被在任租户成员持有的角色追加 module_platform:* 菜单
        plat_menu_ids = _find_menu_ids(test_client, auth_headers, {"module_platform:enterprise:query"})
        assert plat_menu_ids
        perm_resp = test_client.put(
            "/system/role/permission",
            json={"role_ids": [role_id], "menu_ids": plat_menu_ids, "data_scope": 1},
            headers=auth_headers,
        )
        assert perm_resp.status_code == 403, perm_resp.text
        assert perm_resp.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

        # 禁止将该角色编码改为 SYSADMIN/ADMIN
        upd_role = test_client.put(
            f"/system/role/update/{role_id}",
            json={"name": role_resp.json()["data"]["name"], "code": "SYSADMIN"},
            headers=auth_headers,
        )
        assert upd_role.status_code == 403, upd_role.text
        assert upd_role.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

        # EnterpriseRouter 与 PlatformUserAdminRouter 统一受 require_platform_domain_only 拦截
        r_ent = test_client.get("/platform/enterprise/list", headers=hdr_m)
        assert r_ent.status_code == 403
        assert r_ent.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN
        r_ua = test_client.post(
            f"/platform/user-admin/{uid_o}/status",
            json={"status": 1, "reason": "越权试探", "confirm": True},
            headers=hdr_m,
        )
        assert r_ua.status_code == 403
        assert r_ua.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

        # 纯平台移交专员（无租户绑定）仍可正常访问 /platform/enterprise/{id}
        uid_p, u_p, p_p = _mk_user(test_client, auth_headers)
        _grant_menu_permissions(test_client, auth_headers, uid_p, {"module_platform:enterprise:transfer"})
        hdr_p = _login(test_client, u_p, p_p)
        assert test_client.get(f"/platform/enterprise/detail/{ent['id']}", headers=hdr_p).status_code == 200


class TestT0019BusinessGatesAndMpAuth:
    def test_e01_e02_e05_and_schema_tightening(self, test_client: TestClient, auth_headers: dict) -> None:
        v1_id, node_map = _publish_baseline(
            f"t19-gate-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="基坑日常检查",
                )
            ],
        )

        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        _, m_sz, hdr_sz = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_sp, hdr_sp = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_sa1, hdr_sa1 = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_sa2, hdr_sa2 = _create_member_and_login(test_client, auth_headers, hdr_o)
        for _hdr in (hdr_sz, hdr_sp, hdr_sa1, hdr_sa2):
            _mp_headers(_hdr)

        # 新建项目处于 筹备中(2)
        prj = test_client.post("/tenant/projects", json={"name": "门禁测试项目", "status": 2}, headers=hdr_o).json()["data"]
        pid = prj["id"]
        test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sz["id"], "role_code": "SZ"}, headers=hdr_o)
        test_client.post(
            f"/tenant/projects/{pid}/members",
            json={"member_id": m_sp["id"], "role_code": "SP", "hazard_codes": ["01"]},
            headers=hdr_o,
        )
        test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sa1["id"], "role_code": "SA"}, headers=hdr_o)
        test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sa2["id"], "role_code": "SA"}, headers=hdr_o)

        # E-02：筹备中(2) 允许选加节点、作废与换锁，禁止提交证据/销项（409 PROJECT_WRITE_FORBIDDEN_IN_STATUS）
        n1_prep = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_map["A-1-1"], "site_part": "1#基坑"},
            headers=hdr_sa1,
        )
        assert n1_prep.status_code == 200, n1_prep.text
        n1_id = n1_prep.json()["data"]["id"]

        prep_submit = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n1_id}/submit",
            json={"has_defect": False},
            headers=hdr_sa1,
        )
        assert prep_submit.status_code == 409
        assert prep_submit.json().get("error_code") == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS

        # 切换到 在监(0)
        assert test_client.post(f"/tenant/projects/{pid}/status", json={"status": 0}, headers=hdr_o).status_code == 200
        n2_id = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_map["A-1-1"], "site_part": "2#基坑"},
            headers=hdr_sa1,
        ).json()["data"]["id"]

        # E-05：待留证(pending) 全部 SA 可见
        assert {row["id"] for row in test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_sa2).json()["data"]} == {
            n1_id,
            n2_id,
        }

        # 字数收紧（501 -> 422）与纯日期 rectify_deadline 归一化至 23:59:59+08:00（过去日期不阻断）
        parsed_deadline = ProjectNodeSubmitSchema(has_defect=True, rectify_deadline="2020-01-01")
        assert parsed_deadline.rectify_deadline == datetime(2020, 1, 1, 15, 59, 59, tzinfo=UTC)

        over_submit = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n1_id}/submit",
            json={"has_defect": True, "submit_note": "x" * 501},
            headers=hdr_sa1,
        )
        assert over_submit.status_code == 422

        sub_ok = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n1_id}/submit",
            json={"has_defect": True, "rectify_deadline": "2020-01-01", "submit_note": "y" * 500},
            headers=hdr_sa1,
        )
        assert sub_ok.status_code == 200, sub_ok.text
        sub_data = sub_ok.json()["data"]
        assert sub_data["node_status"] == "pending_rectify"
        assert sub_data["submit_note"] == "y" * 500
        assert sub_data["rectify_deadline"] == "2020-01-01 23:59:59"

        # E-05：SA1 已提交后，SA2 在列表中仅能看到 pending 的 N2，不可见 N1，且不可看 N1 批注
        sa2_ids = [row["id"] for row in test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_sa2).json()["data"]]
        assert sa2_ids == [n2_id]
        sa1_ids = {row["id"] for row in test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_sa1).json()["data"]}
        assert sa1_ids == {n1_id, n2_id}
        assert test_client.get(f"/tenant/projects/{pid}/nodes/{n1_id}/reviews", headers=hdr_sa2).status_code == 403

        # E-01：SA2 禁止跨人销项 N1（403 NODE_DUTY_ROLE_FORBIDDEN）
        cross_close = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n1_id}/rectify-close",
            json={"rectify_note": "他人尝试销项"},
            headers=hdr_sa2,
        )
        assert cross_close.status_code == 403
        assert cross_close.json().get("error_code") == error_codes.NODE_DUTY_ROLE_FORBIDDEN

        # 字数收紧：rectify_note 501 -> 422；review.content 501 -> 422，500 -> 201
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/nodes/{n1_id}/rectify-close",
                json={"rectify_note": "r" * 501},
                headers=hdr_sa1,
            ).status_code
            == 422
        )
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/nodes/{n1_id}/reviews",
                json={"content": "c" * 501},
                headers=hdr_sz,
            ).status_code
            == 422
        )
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/nodes/{n1_id}/reviews",
                json={"content": "c" * 500},
                headers=hdr_sz,
            ).status_code
            == 200
        )

        # 即使 rectify_deadline 已超期（2020-01-01），原留证人 SA1 仍可正常销项，且 submit_note 不会被覆盖
        from t0036_media_helpers import seed_rectify_close_media

        seed_rectify_close_media(n1_id)
        close_ok = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n1_id}/rectify-close",
            json={"rectify_note": "z" * 500},
            headers=hdr_sa1,
        )
        assert close_ok.status_code == 200, close_ok.text
        closed_data = close_ok.json()["data"]
        assert closed_data["node_status"] == "closed_rectified"
        assert closed_data["submit_note"] == "y" * 500
        assert closed_data["rectify_note"] == "z" * 500

        # 对应类别 SP 与本项目 SZ 对同类隐患销项同样允许
        n2_sub = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n2_id}/submit",
            json={"has_defect": True, "submit_note": "隐患2"},
            headers=hdr_sa1,
        )
        assert n2_sub.status_code == 200
        seed_rectify_close_media(n2_id)
        sp_close = test_client.post(
            f"/tenant/projects/{pid}/nodes/{n2_id}/rectify-close",
            json={"rectify_note": "专监兜底销项"},
            headers=hdr_sp,
        )
        assert sp_close.status_code == 200

    def test_t01_mp_password_login_channel_and_redaction(
        self, test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.modules.system.auth import wx_mini_service

        async def _fake_code2session(code: str) -> dict:
            if code != "wx-code-ok":
                raise CustomException(msg="微信code2Session失败: [40029] invalid code")
            return {"openid": "op_boss_sz", "session_key": "sk_boss", "unionid": None}

        monkeypatch.setattr(wx_mini_service, "code2session", _fake_code2session)

        # Boss（TENANT_OWNER）兼任 SZ
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)

        # 错误 wx code 被拒绝
        bad_code = test_client.post(
            "/system/auth/mp-password-login",
            json={"code": "bad-code", "username": u_o, "password": p_o},
        )
        assert bad_code.status_code != 200

        # 正确 code + 账号密码 → 200，签发 channel='mp' 且沿用 7 天 PC 档位
        mp_resp = test_client.post(
            "/system/auth/mp-password-login",
            json={"code": "wx-code-ok", "username": u_o, "password": p_o},
        )
        assert mp_resp.status_code == 200, mp_resp.text
        mp_data = mp_resp.json()["data"]
        assert mp_data["user_info"]["channel"] == "mp"

        mp_access = mp_data["access_token"]
        mp_refresh = mp_data["refresh_token"]
        payload = decode_access_token(mp_access)
        assert payload.channel == "mp"
        sess = json.loads(_mock_redis_store[f"user_session:{payload.sub}"])
        assert sess["client"] == "pc"
        assert sess["channel"] == "mp"
        assert sess["refresh_ttl"] == settings.PC_REFRESH_TOKEN_EXPIRE_SECONDS
        assert sess["max_lifetime"] == settings.PC_SESSION_MAX_LIFETIME_SECONDS

        # /token/refresh 轮换保持 channel='mp'
        ref_resp = test_client.post("/system/auth/token/refresh", json=mp_refresh)
        assert ref_resp.status_code == 200, ref_resp.text
        rotated_access = ref_resp.json()["data"]["access_token"]
        assert decode_access_token(rotated_access).channel == "mp"

        # 验证 require_mp_channel：放行 mp-password-login，拒绝 PC /system/auth/login (EX-11)
        pc_hdr = _login(test_client, u_o, p_o)
        pc_tok = _token(pc_hdr)
        assert decode_access_token(pc_tok).channel == "pc"

        async def _check_channel_guard() -> None:
            mp_auth = AuthSchema(user=CoreUserSchema(id=uid_o), channel="mp")
            pc_auth = AuthSchema(user=CoreUserSchema(id=uid_o), channel="pc")
            assert (await require_mp_channel(mp_auth)).channel == "mp"
            with pytest.raises(CustomException) as exc:
                await require_mp_channel(pc_auth)
            assert exc.value.code == 403 and exc.value.error_code == error_codes.CAPTURE_CHANNEL_FORBIDDEN

        asyncio.run(_check_channel_guard())

        # 操作日志脱敏密码/code/token
        async def _check_op_log() -> None:
            async with async_db_session() as db:
                row = (
                    await db.execute(
                        select_op := sa.select(OperationLogModel)
                        .where(OperationLogModel.request_path == "/system/auth/mp-password-login")
                        .order_by(OperationLogModel.id.desc())
                        .limit(1)
                    )
                ).scalar_one()
                _ = select_op
                combined = (row.request_payload or "") + (row.response_json or "")
                assert p_o not in combined
                assert "wx-code-ok" not in combined
                assert mp_access[:20] not in combined
                assert mp_refresh[:20] not in combined

        asyncio.run(_check_op_log())

        # 5 次密码错误锁定 15 分钟
        for _ in range(5):
            r = test_client.post(
                "/system/auth/mp-password-login",
                json={"code": "wx-code-ok", "username": u_o, "password": "WrongPassword99!"},
            )
            assert r.status_code in (401, 429)
        locked = test_client.post(
            "/system/auth/mp-password-login",
            json={"code": "wx-code-ok", "username": u_o, "password": p_o},
        )
        assert locked.status_code == 429
        assert locked.json().get("error_code") == error_codes.PASSWORD_ATTEMPTS_LOCKED


class TestT0019ProjectArchiveAndLifecycle:
    def test_project_archive_fields_migration_and_crud(
        self, test_client: TestClient, auth_headers: dict, tmp_path: Path
    ) -> None:
        # 1. L-02 核验：biz_project 不含分包单位与总监注册号（走 P-TEN-09 导出弹窗补填）
        col_names = set(BizProjectModel.__table__.columns.keys())
        assert "subcontractor_name" not in col_names
        assert "sz_license_no" not in col_names
        for expected in (
            "short_name",
            "region_province",
            "region_city",
            "region_district",
            "address",
            "owner_org_name",
            "general_contractor_name",
            "planned_start_date",
            "planned_completion_date",
        ):
            assert expected in col_names

        # 2. 新迁移 c5d6e7f8a9b0 SQLite 升降级往返探针
        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        spec = importlib.util.spec_from_file_location("proj_archive_mig", _PROJ_MIG_PATH)
        assert spec and spec.loader
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)

        engine = sa.create_engine(f"sqlite:///{tmp_path}/proj_mig.db")
        try:
            MappedBase.metadata.create_all(engine)
            with engine.begin() as conn:
                ctx = MigrationContext.configure(conn)
                with Operations.context(ctx):
                    mig.downgrade()
                cols_after_down = {c["name"] for c in sa.inspect(conn).get_columns("biz_project")}
                assert "owner_org_name" not in cols_after_down
                assert "planned_completion_date" not in cols_after_down
                with Operations.context(ctx):
                    mig.upgrade()
                cols_after_up = {c["name"] for c in sa.inspect(conn).get_columns("biz_project")}
                assert "owner_org_name" in cols_after_up
                assert "planned_completion_date" in cols_after_up
        finally:
            engine.dispose()

        # 3. API 创建与编辑校验
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        bad_dates = test_client.post(
            "/tenant/projects",
            json={
                "name": "日期非法项目",
                "planned_start_date": "2026-06-01",
                "planned_completion_date": "2026-05-01",
            },
            headers=hdr_o,
        )
        assert bad_dates.status_code == 422

        created = test_client.post(
            "/tenant/projects",
            json={
                "name": "档案齐全测试项目",
                "short_name": "档案项目",
                "region_province": "广东省",
                "region_city": "广州市",
                "region_district": "天河区",
                "address": "科韵路100号",
                "owner_org_name": "广州某建设有限公司",
                "general_contractor_name": "中建某局",
                "planned_start_date": "2026-01-15",
                "planned_completion_date": "2026-12-30",
            },
            headers=hdr_o,
        )
        assert created.status_code == 200, created.text
        prj = created.json()["data"]
        assert prj["short_name"] == "档案项目"
        assert prj["owner_org_name"] == "广州某建设有限公司"
        assert prj["planned_completion_date"] == "2026-12-30"

        # 跨字段更新校验：新 planned_completion_date 早于库中 planned_start_date -> 400/422
        bad_upd = test_client.put(
            f"/tenant/projects/{prj['id']}",
            json={"planned_completion_date": "2025-12-31"},
            headers=hdr_o,
        )
        assert bad_upd.status_code in (400, 422)

        ok_upd = test_client.put(
            f"/tenant/projects/{prj['id']}",
            json={"address": "天河软件园B栋", "planned_completion_date": date(2027, 1, 10).isoformat()},
            headers=hdr_o,
        )
        assert ok_upd.status_code == 200
        assert ok_upd.json()["data"]["address"] == "天河软件园B栋"
        assert ok_upd.json()["data"]["planned_completion_date"] == "2027-01-10"

    def test_archive_version_and_void_project_node(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        # 1. 创建草稿与已发布版本 v1
        draft_only = test_client.post(
            "/platform/node-library/versions",
            json={"version_code": f"draft-{uuid.uuid4().hex[:6]}", "name": "草稿版"},
            headers=auth_headers,
        ).json()["data"]
        assert test_client.post(f"/platform/node-library/versions/{draft_only['id']}/archive", headers=auth_headers).status_code == 409

        v1_id, v1_nodes = _publish_baseline(
            f"arch-v1-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="归档前节点",
                )
            ],
        )

        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)
        _, m_sz, hdr_sz = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_sa1, hdr_sa1 = _create_member_and_login(test_client, auth_headers, hdr_o)
        _, m_sa2, hdr_sa2 = _create_member_and_login(test_client, auth_headers, hdr_o)
        _mp_headers(hdr_sa1)

        # 存量项目 P1 锁定 v1 并创建空白节点
        p1 = test_client.post("/tenant/projects", json={"name": "存量锁v1项目", "status": 2}, headers=hdr_o).json()["data"]
        p1_id = p1["id"]
        test_client.post(f"/tenant/projects/{p1_id}/members", json={"member_id": m_sz["id"], "role_code": "SZ"}, headers=hdr_o)
        test_client.post(f"/tenant/projects/{p1_id}/members", json={"member_id": m_sa1["id"], "role_code": "SA"}, headers=hdr_o)
        test_client.post(f"/tenant/projects/{p1_id}/members", json={"member_id": m_sa2["id"], "role_code": "SA"}, headers=hdr_o)
        assert (
            test_client.post(
                f"/tenant/projects/{p1_id}/baseline-lock/relock",
                json={"baseline_version_id": v1_id, "reason": "锁定v1"},
                headers=hdr_o,
            ).status_code
            == 200
        )
        n_void_by_creator = test_client.post(
            f"/tenant/projects/{p1_id}/nodes",
            json={"node_source": "baseline", "standard_node_id": v1_nodes["A-1-1"], "site_part": "东侧空白"},
            headers=hdr_sa1,
        ).json()["data"]
        n_void_by_sz = test_client.post(
            f"/tenant/projects/{p1_id}/nodes",
            json={"node_source": "baseline", "standard_node_id": v1_nodes["A-1-1"], "site_part": "西侧空白"},
            headers=hdr_sa1,
        ).json()["data"]
        n_keep = test_client.post(
            f"/tenant/projects/{p1_id}/nodes",
            json={"node_source": "baseline", "standard_node_id": v1_nodes["A-1-1"], "site_part": "保留提交"},
            headers=hdr_sa1,
        ).json()["data"]

        # 2. 归档 v1 → status=2 且写审计；重复归档 409
        arch = test_client.post(f"/platform/node-library/versions/{v1_id}/archive", headers=auth_headers)
        assert arch.status_code == 200, arch.text
        assert arch.json()["data"]["status"] == 2
        assert test_client.post(f"/platform/node-library/versions/{v1_id}/archive", headers=auth_headers).status_code == 409

        # 已归档版本禁作扩展基准、禁被 relock、不在 available-versions 列表，且新建项目不会自动锁入已归档版本
        p2 = test_client.post("/tenant/projects", json={"name": "归档后新建项目", "status": 0}, headers=hdr_o).json()["data"]
        p2_lock = test_client.get(f"/tenant/projects/{p2['id']}/baseline-lock", headers=hdr_o).json()["data"]["active"]
        assert p2_lock is None or p2_lock["baseline_version_id"] != v1_id

        assert (
            test_client.post(
                "/tenant/node-ext",
                json={
                    "node_code": "A-1-E9",
                    "stage_code": "01",
                    "capture_mode": "P",
                    "process_name": "已归档基准禁建",
                    "base_version_id": v1_id,
                },
                headers=hdr_o,
            ).status_code
            == 409
        )
        avail_ids = {v["id"] for v in test_client.get(f"/tenant/projects/{p1_id}/baseline-lock/available-versions", headers=hdr_o).json()["data"]}
        assert v1_id not in avail_ids
        assert (
            test_client.post(
                f"/tenant/projects/{p1_id}/baseline-lock/relock",
                json={"baseline_version_id": v1_id, "reason": "禁选已归档"},
                headers=hdr_o,
            ).status_code
            == 409
        )

        # 存量 P1 仍可读取 baseline-lock、装配节点、既有项目节点，且可与新版 v2 做 diff
        assert test_client.get(f"/tenant/projects/{p1_id}/baseline-lock", headers=hdr_o).json()["data"]["active"]["baseline_version_id"] == v1_id

        async def _check_assemble() -> None:
            async with async_db_session() as db:
                assembled = await ProjectBaselineLockService(db).assemble_project_nodes(p1["tenant_id"], p1_id)
                assert assembled.baseline_version_id == v1_id and len(assembled.standard_nodes) == 1

        asyncio.run(_check_assemble())

        v2_id, _ = _publish_baseline(
            f"arch-v2-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="V",
                    min_duty_role="SP",
                    process_name="新版节点",
                )
            ],
        )
        diff_res = test_client.get(
            f"/tenant/projects/{p1_id}/baseline-lock/diff",
            params={"target_version_id": v2_id},
            headers=hdr_o,
        )
        assert diff_res.status_code == 200
        assert diff_res.json()["data"]["current_version_id"] == v1_id

        # 3. 空白待留证节点作废门禁（筹备中/在监可作废，停工/竣工禁止，非本人/非SZ 403，非空白/已提交/有批注 409）
        assert (
            test_client.post(
                f"/tenant/projects/{p1_id}/nodes/{n_void_by_creator['id']}/void",
                json={"reason": "他人越权作废"},
                headers=hdr_sa2,
            ).status_code
            == 403
        )
        assert (
            test_client.post(
                f"/tenant/projects/{p1_id}/nodes/{n_void_by_creator['id']}/void",
                json={"reason": "选错了工点", "expected_lock_version": 99},
                headers=hdr_sa1,
            ).status_code
            == 409
        )
        void_ok1 = test_client.post(
            f"/tenant/projects/{p1_id}/nodes/{n_void_by_creator['id']}/void",
            json={"reason": "选错了工点", "expected_lock_version": 0},
            headers=hdr_sa1,
        )
        assert void_ok1.status_code == 200 and void_ok1.json()["data"]["voided"] is True

        # SZ 可作废他人添加的空白待留证节点
        void_ok2 = test_client.post(
            f"/tenant/projects/{p1_id}/nodes/{n_void_by_sz['id']}/void",
            json={"reason": "总监清理重复项"},
            headers=hdr_sz,
        )
        assert void_ok2.status_code == 200 and void_ok2.json()["data"]["voided"] is True

        # 切入 在监(0) 提交 n_keep → 已提交节点禁作废（409 PROJECT_NODE_VOID_FORBIDDEN）
        assert test_client.post(f"/tenant/projects/{p1_id}/status", json={"status": 0}, headers=hdr_o).status_code == 200
        assert (
            test_client.post(
                f"/tenant/projects/{p1_id}/nodes/{n_keep['id']}/submit",
                json={"has_defect": False},
                headers=hdr_sa1,
            ).status_code
            == 200
        )
        void_submitted = test_client.post(
            f"/tenant/projects/{p1_id}/nodes/{n_keep['id']}/void",
            json={"reason": "尝试作废已固化"},
            headers=hdr_sz,
        )
        assert void_submitted.status_code == 409
        assert void_submitted.json().get("error_code") == error_codes.PROJECT_NODE_VOID_FORBIDDEN

        # 有批注（模拟存在关联记录/证据）同样禁止作废
        n_reviewed = test_client.post(
            f"/tenant/projects/{p1_id}/nodes",
            json={"node_source": "baseline", "standard_node_id": v1_nodes["A-1-1"], "site_part": "有批注节点"},
            headers=hdr_sz,
        ).json()["data"]
        assert (
            test_client.post(
                f"/tenant/projects/{p1_id}/nodes/{n_reviewed['id']}/reviews",
                json={"content": "前置批注"},
                headers=hdr_sz,
            ).status_code
            == 200
        )
        void_reviewed = test_client.post(
            f"/tenant/projects/{p1_id}/nodes/{n_reviewed['id']}/void",
            headers=hdr_sz,
        )
        assert void_reviewed.status_code == 409
        assert void_reviewed.json().get("error_code") == error_codes.PROJECT_NODE_VOID_FORBIDDEN

        # 已停工(1) 禁止作废空白待留证节点（409 PROJECT_WRITE_FORBIDDEN_IN_STATUS）
        n_stop_check = test_client.post(
            f"/tenant/projects/{p1_id}/nodes",
            json={"node_source": "baseline", "standard_node_id": v1_nodes["A-1-1"], "site_part": "停工校验"},
            headers=hdr_sz,
        ).json()["data"]
        assert test_client.post(f"/tenant/projects/{p1_id}/status", json={"status": 1}, headers=hdr_o).status_code == 200
        void_stopped = test_client.post(
            f"/tenant/projects/{p1_id}/nodes/{n_stop_check['id']}/void",
            headers=hdr_sz,
        )
        assert void_stopped.status_code == 409
        assert void_stopped.json().get("error_code") == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS

        # 核验审计留痕（baseline_version_archive + project_node_void）
        async def _check_audits() -> None:
            async with async_db_session() as db:
                arch_audit = await db.scalar(
                    sa.select(PlatIdentityAuditModel.id)
                    .where(
                        PlatIdentityAuditModel.event_type == "baseline_version_archive",
                        PlatIdentityAuditModel.source == "platform",
                    )
                    .limit(1)
                )
                void_count = await db.scalar(
                    sa.select(sa.func.count(PlatIdentityAuditModel.id)).where(
                        PlatIdentityAuditModel.event_type == "project_node_void",
                        PlatIdentityAuditModel.tenant_id == p1["tenant_id"],
                    )
                )
                assert arch_audit is not None
                assert int(void_count or 0) == 2

        asyncio.run(_check_audits())
        _ = SimpleNamespace, BizProjectNodeReviewModel
