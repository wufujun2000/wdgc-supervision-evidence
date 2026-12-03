"""第一段身份闭环验收（DEC-002 / 评审 T-01~T-04、T-08）。

- T-01：四入口在职单企业 409＋稳定机器错误码、账号行锁并发仅一成、数据库生成列兜底、
  开通冲突整体回滚；冻结普通成员释放 / 有成员 Owner 拦截（方案 A）/ 光杆 Owner 特例释放（方案 B）、
  无主禁直接解冻、原子「补设拥有者并解冻」（含幂等、复用停用成员行、单企业校验）。
- T-02：停用（含冻结释放）同事务撤销 Admin/权限、卸任全部在任任命并保留快照、清退会话；
  复职仅恢复普通成员，绝不恢复 Owner/Admin/权限/任命；历史履职归属不改写。
- T-03：规范化手机号全平台唯一；微信未注册禁止自动建号、高权禁止接管、openid 双向唯一
  冲突状态机；平台超管受控重置密码（必填原因、一次性强密、no-store、强改密、解锁、清会话、审计）。
- T-04：登录与移交密码复核共用 5 错锁 15 分钟；按端 Token 配置；渐进再哈希；
  初始密码响应禁缓存；首次改密旧会话失效。
- T-08：每项目单在任 SZ、同人同项目单有效角色、换任/调岗原子流（快照保留）、
  并发仅一成、重复请求幂等、任命与停用并发安全、跨项目互不影响。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from test_tenant_platform_api import _login, _mk_user, _provision, _snapshot, _token

from app.common import error_codes
from app.core.base_schema import AuthSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.modules.platform.member.crud import MemberCRUD
from app.modules.platform.member.service import MemberService, execute_owner_transfer
from app.modules.tenant.project.schema import ProjectAssignSchema
from app.modules.tenant.project.service import TenantProjectService

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

ADMIN_PWD = "admin123"
USER_PWD = "Abc123!x"


def _account(**overrides) -> dict:
    payload = {"username": f"ic_{uuid.uuid4().hex[:8]}", "name": "闭环成员", "password": USER_PWD}
    payload.update(overrides)
    return payload


def _create_member(client: TestClient, headers: dict, *, account: dict | None = None, user_id: int | None = None) -> dict:
    payload: dict = {}
    if account is not None:
        payload["account"] = account
    if user_id is not None:
        payload["user_id"] = user_id
    resp = client.post("/tenant/members", json=payload, headers=headers)
    assert resp.status_code < 300, resp.text
    return resp.json()["data"]


def _platform_bind(client: TestClient, headers: dict, tenant_id: int, user_id: int, reason: str = "闭环补绑"):
    return client.post(f"/platform/enterprise/{tenant_id}/members", json={"user_id": user_id, "reason": reason}, headers=headers)


def _platform_disable(client: TestClient, headers: dict, member_id: int, reason: str = "闭环停用"):
    return client.post(
        f"/platform/enterprise/members/{member_id}/disable", json={"reason": reason, "confirm": True}, headers=headers
    )


def _member_of(client: TestClient, headers: dict, tenant_id: int, *, user_id: int | None = None, member_id: int | None = None) -> dict:
    members = client.get(f"/platform/enterprise/{tenant_id}/members", headers=headers).json()["data"]
    for row in members:
        if user_id is not None and row["user_id"] == user_id:
            return row
        if member_id is not None and row["id"] == member_id:
            return row
    raise AssertionError(f"成员不存在 user_id={user_id} member_id={member_id}")


async def _identity_audits(event_type: str, *, tenant_id: int | None = None, user_id: int | None = None) -> list[dict]:
    from sqlalchemy import text

    clauses = ""
    params: dict = {"et": event_type}
    if tenant_id is not None:
        clauses += " AND tenant_id = :tid"
        params["tid"] = tenant_id
    if user_id is not None:
        clauses += " AND user_id = :uid"
        params["uid"] = user_id
    async with async_db_session() as session:
        rows = (
            (
                await session.execute(
                    text(
                        "SELECT event_type, source, tenant_id, member_id, user_id, reason, result, detail"
                        f" FROM plat_identity_audit WHERE event_type = :et{clauses} ORDER BY id"
                    ),
                    params,
                )
            )
            .mappings()
            .all()
        )
    return [dict(row) for row in rows]


# ── T-01 四入口在职单企业 ───────────────────────────────────────
class TestSingleActiveEnterprise:
    def test_provision_conflict_rolls_back_enterprise(self, test_client: TestClient, auth_headers: dict) -> None:
        """入口①：开通绑定他企业在职账号 → 409＋机器错误码，企业行整体回滚。"""
        uid, _, _ = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid)
        name = f"冲突回滚企业-{uuid.uuid4().hex[:8]}"
        resp = test_client.post("/platform/enterprise/create", json={"name": name, "admin_user_id": uid}, headers=auth_headers)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT
        page = test_client.get(
            "/platform/enterprise/list", params={"name": name, "page_no": 1, "page_size": 10}, headers=auth_headers
        ).json()["data"]
        assert page["total"] == 0, "冲突开通必须整体回滚，不得落库"

    def test_platform_bind_and_tenant_create_conflict(self, test_client: TestClient, auth_headers: dict) -> None:
        """入口②③：平台补绑与租户新增绑定他企业在职账号 → 409。"""
        uid, _, _ = _mk_user(test_client, auth_headers)
        ent1 = _provision(test_client, auth_headers, admin_user_id=uid)
        ent2 = _provision(test_client, auth_headers)

        resp = _platform_bind(test_client, auth_headers, ent2["id"], uid)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT

        ent2_owner_headers = _login(test_client, ent2["admin_username"], USER_PWD)
        resp = test_client.post("/tenant/members", json={"user_id": uid}, headers=ent2_owner_headers)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT
        # ent1 成员关系不受影响
        assert _member_of(test_client, auth_headers, ent1["id"], user_id=uid)["status"] == 0

    def test_reinstate_conflict_with_other_enterprise(self, test_client: TestClient, auth_headers: dict) -> None:
        """入口④：复职时账号仍在他企业在职 → 409；退出后可复职。"""
        uid, username, password = _mk_user(test_client, auth_headers)
        ent1 = _provision(test_client, auth_headers)
        ent1_owner = _login(test_client, ent1["admin_username"], USER_PWD)
        member = _create_member(test_client, ent1_owner, user_id=uid)
        assert test_client.post(f"/tenant/members/{member['id']}/disable", headers=ent1_owner).json()["success"] is True

        ent2 = _provision(test_client, auth_headers, admin_user_id=uid)  # 入职新企业（Owner）
        resp = test_client.post(f"/tenant/members/{member['id']}/reinstate", json={}, headers=ent1_owner)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT

        # 从新企业停用释放（先移交 Owner 再停用）后复职成功
        ent2_members = test_client.get(f"/platform/enterprise/{ent2['id']}/members", headers=auth_headers).json()["data"]
        uid2, _, _ = _mk_user(test_client, auth_headers)
        assert _platform_bind(test_client, auth_headers, ent2["id"], uid2).status_code < 300
        successor = _member_of(test_client, auth_headers, ent2["id"], user_id=uid2)
        owner_row = next(m for m in ent2_members if m["is_owner"])
        resp = test_client.post(
            f"/platform/enterprise/{ent2['id']}/owner/transfer",
            json={"target_member_id": successor["id"], "reason": "离职移交", "confirm": True, "password": ADMIN_PWD},
            headers=auth_headers,
        )
        assert resp.status_code < 300, resp.text
        assert _platform_disable(test_client, auth_headers, owner_row["id"], "离职停用").status_code < 300

        resp = test_client.post(f"/tenant/members/{member['id']}/reinstate", json={"reason": "回归复职"}, headers=ent1_owner)
        assert resp.status_code < 300, resp.text
        assert resp.json()["data"]["status"] == 0
        assert resp.json()["data"]["is_owner"] is False and resp.json()["data"]["is_admin"] is False

    async def test_db_guard_backstop_rejects_second_active_row(self, test_client: TestClient) -> None:
        """数据库兜底：绕过服务层直接写第二条在职成员行 → 唯一约束拒绝。"""
        from sqlalchemy import text

        # 先提交种子（企业/账号/首条在职成员）：若与冲突写入同事务回滚，
        # 会留下「成员行指向已回滚的 tenant/user id」的孤儿数据，污染后续用例。
        async with async_db_session() as session, session.begin():
            ent = await _seed_enterprise(session, "守卫企业A")
            ent2 = await _seed_enterprise(session, "守卫企业B")
            user = await _seed_user(session, f"guard_{uuid.uuid4().hex[:8]}")
            await MemberCRUD(AuthSchema(), session).create({"tenant_id": ent, "user_id": user, "status": 0})

        async with async_db_session() as conflict, conflict.begin():
            with pytest.raises(Exception, match="uq_biz_tenant_member_active_user_guard|UNIQUE"):
                await MemberCRUD(AuthSchema(), conflict).create({"tenant_id": ent2, "user_id": user, "status": 0})
                await conflict.flush()

        # 停用后可再插入（守卫释放槽位）
        async with async_db_session() as s2, s2.begin():
            await s2.execute(text("UPDATE biz_tenant_member SET status = 1 WHERE user_id = :uid"), {"uid": user})
            await MemberCRUD(AuthSchema(), s2).create({"tenant_id": ent2, "user_id": user, "status": 0})

        # 清理本用例写入，保持会话级测试库干净
        async with async_db_session() as cleanup, cleanup.begin():
            await cleanup.execute(text("DELETE FROM biz_tenant_member WHERE user_id = :uid"), {"uid": user})
            await cleanup.execute(text("DELETE FROM plat_enterprise WHERE id IN (:a, :b)"), {"a": ent, "b": ent2})
            await cleanup.execute(text("DELETE FROM sys_user WHERE id = :uid"), {"uid": user})

    async def test_concurrent_bind_single_winner(self, test_client: TestClient) -> None:
        """并发绑定同一账号到两家企业：账号行锁序列化，仅一成一 409（MySQL/PG）。"""
        from app.core.database import async_engine

        if async_engine.dialect.name not in {"mysql", "postgresql"}:
            pytest.skip("SQLite 无 SELECT FOR UPDATE/行锁语义；真实并发互斥由 test_identity_closure_mysql.py 覆盖")
        async with async_db_session() as seed, seed.begin():
            ent_a = await _seed_enterprise(seed, "并发企业A")
            ent_b = await _seed_enterprise(seed, "并发企业B")
            user = await _seed_user(seed, f"race_{uuid.uuid4().hex[:8]}")
        outcomes: list[str] = []

        async def _bind(tenant_id: int) -> None:
            async with async_db_session() as session, session.begin():
                try:
                    service = MemberService(AuthSchema(user=_superuser_schema()), session)
                    from app.modules.platform.member.schema import MemberBindSchema

                    await service.bind(tenant_id, MemberBindSchema(user_id=user, reason="并发绑定"), _mock_redis())
                    outcomes.append("success")
                except CustomException as exc:
                    outcomes.append(f"conflict:{exc.code}")

        await asyncio.gather(_bind(ent_a), _bind(ent_b))
        assert outcomes.count("success") == 1, outcomes
        assert any(o.startswith("conflict:409") for o in outcomes), outcomes


# ── T-01 冻结闭环 ───────────────────────────────────────────────
class TestFrozenOwnerClosure:
    def _frozen_with_members(self, client: TestClient, auth_headers: dict) -> dict:
        ent = _provision(client, auth_headers)
        uid2, _, _ = _mk_user(client, auth_headers)
        assert _platform_bind(client, auth_headers, ent["id"], uid2).status_code < 300
        assert client.post(f"/platform/enterprise/freeze/{ent['id']}", headers=auth_headers).json()["success"] is True
        return ent

    def test_active_owner_disable_forbidden(self, test_client: TestClient, auth_headers: dict) -> None:
        ent = _provision(test_client, auth_headers)
        owner = _member_of(test_client, auth_headers, ent["id"], user_id=ent["admin_user_id"])
        resp = _platform_disable(test_client, auth_headers, owner["id"])
        assert resp.status_code == 403
        assert resp.json()["error_code"] == error_codes.OWNER_MUST_TRANSFER_FIRST

    def test_frozen_owner_with_active_members_blocked(self, test_client: TestClient, auth_headers: dict) -> None:
        """方案 A：冻结企业仍有其他有效成员 → 拦截直接停用 Owner（409）。"""
        ent = self._frozen_with_members(test_client, auth_headers)
        owner = _member_of(test_client, auth_headers, ent["id"], user_id=ent["admin_user_id"])
        resp = _platform_disable(test_client, auth_headers, owner["id"], "冻结停用Owner")
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.FROZEN_OWNER_RELEASE_REQUIRES_TRANSFER
        # Owner 与成员关系保持不变
        assert _member_of(test_client, auth_headers, ent["id"], member_id=owner["id"])["status"] == 0

    async def test_frozen_release_and_atomic_owner_reinstate(self, test_client: TestClient, auth_headers: dict) -> None:
        """方案 B 全链路：普通成员释放 → 光杆 Owner 特例释放 → 禁直接解冻 → 原子补设并解冻。"""
        ent = self._frozen_with_members(test_client, auth_headers)
        tenant_id = ent["id"]
        owner = _member_of(test_client, auth_headers, tenant_id, user_id=ent["admin_user_id"])
        member = next(m for m in test_client.get(f"/platform/enterprise/{tenant_id}/members", headers=auth_headers).json()["data"] if not m["is_owner"])

        # 普通成员释放（冻结企业）
        resp = _platform_disable(test_client, auth_headers, member["id"], "冻结释放普通成员")
        assert resp.status_code < 300, resp.text
        # 光杆 Owner 特例释放（方案 B）
        resp = _platform_disable(test_client, auth_headers, owner["id"], "冻结光杆Owner释放")
        assert resp.status_code < 300, resp.text
        audits = await _identity_audits("owner_release", tenant_id=tenant_id)
        assert len(audits) == 1 and audits[0]["member_id"] == owner["id"]
        assert json.loads(audits[0]["detail"])["released_owner"] is True

        # 幂等：重复释放不再产生第二条审计
        assert _platform_disable(test_client, auth_headers, owner["id"], "重复释放").status_code < 300
        assert len(await _identity_audits("owner_release", tenant_id=tenant_id)) == 1

        # 无主冻结企业禁止直接解冻
        resp = test_client.post(f"/platform/enterprise/unfreeze/{tenant_id}", headers=auth_headers)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.ENTERPRISE_OWNER_MISSING

        # 原子「补设拥有者并解冻」：复用被释放 Owner 的停用成员行
        resp = test_client.post(
            f"/platform/enterprise/{tenant_id}/owner/reinstate",
            json={"user_id": ent["admin_user_id"], "reason": "补设解冻", "confirm": True},
            headers=auth_headers,
        )
        assert resp.status_code < 300, resp.text
        assert resp.json()["data"]["is_owner"] is True
        detail = test_client.get(f"/platform/enterprise/detail/{tenant_id}", headers=auth_headers).json()["data"]
        assert detail["status"] == 1
        # (tenant_id,user_id) 仍一行：复用停用行而非重复建行
        rows = test_client.get(f"/platform/enterprise/{tenant_id}/members", headers=auth_headers).json()["data"]
        assert sum(1 for m in rows if m["user_id"] == ent["admin_user_id"]) == 1
        # 幂等：同目标重复调用返回现状
        resp = test_client.post(
            f"/platform/enterprise/{tenant_id}/owner/reinstate",
            json={"user_id": ent["admin_user_id"], "reason": "补设解冻", "confirm": True},
            headers=auth_headers,
        )
        assert resp.status_code < 300, resp.text
        assert len(await _identity_audits("owner_reinstate_unfreeze", tenant_id=tenant_id)) == 1
        # Owner 可正常登录并行使所有权
        owner_headers = _login(test_client, ent["admin_username"], USER_PWD)
        assert test_client.get("/tenant/owner-audit", headers=owner_headers).status_code == 200

    def test_reinstate_owner_guards(self, test_client: TestClient, auth_headers: dict) -> None:
        """补设解冻守卫：启用中企业 409；已有 Owner 的冻结企业 409；目标他企业在职 409。"""
        active = _provision(test_client, auth_headers)
        uid, _, _ = _mk_user(test_client, auth_headers)
        resp = test_client.post(
            f"/platform/enterprise/{active['id']}/owner/reinstate",
            json={"user_id": uid, "reason": "误操作", "confirm": True},
            headers=auth_headers,
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.ENTERPRISE_NOT_FROZEN

        frozen_with_owner = self._frozen_with_members(test_client, auth_headers)
        resp = test_client.post(
            f"/platform/enterprise/{frozen_with_owner['id']}/owner/reinstate",
            json={"user_id": uid, "reason": "已有Owner", "confirm": True},
            headers=auth_headers,
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.OWNER_ALREADY_EXISTS

        # 冻结光杆企业 + 目标账号他企业在职 → 409 单企业冲突
        lone = _provision(test_client, auth_headers)
        owner_row = _member_of(test_client, auth_headers, lone["id"], user_id=lone["admin_user_id"])
        assert test_client.post(f"/platform/enterprise/freeze/{lone['id']}", headers=auth_headers).json()["success"] is True
        assert _platform_disable(test_client, auth_headers, owner_row["id"], "释放光杆Owner").status_code < 300
        busy_uid, _, _ = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=busy_uid)
        resp = test_client.post(
            f"/platform/enterprise/{lone['id']}/owner/reinstate",
            json={"user_id": busy_uid, "reason": "冲突补设", "confirm": True},
            headers=auth_headers,
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT
        # 失败整体回滚：企业仍冻结且无 Owner
        detail = test_client.get(f"/platform/enterprise/detail/{lone['id']}", headers=auth_headers).json()["data"]
        assert detail["status"] == 0


# ── T-02 停用/复职语义 ─────────────────────────────────────────
class TestDisableReinstateSemantics:
    def _prepare_granted_member(self, client: TestClient, auth_headers: dict) -> dict:
        ent = _provision(client, auth_headers)
        owner_headers = _login(client, ent["admin_username"], USER_PWD)
        member = _create_member(client, owner_headers, account=_account())
        assert client.post(
            "/tenant/admins",
            json={"member_id": member["id"], "permissions": ["tenant_member_manage", "project_member_assign"]},
            headers=owner_headers,
        ).status_code < 300
        project = client.post("/tenant/projects", json={"name": f"停用项目-{uuid.uuid4().hex[:6]}"}, headers=owner_headers).json()["data"]
        assign = client.post(
            f"/tenant/projects/{project['id']}/members",
            json={"member_id": member["id"], "role_code": "SP", "hazard_codes": ["01", "03"]},
            headers=owner_headers,
        )
        assert assign.status_code < 300, assign.text
        return {"ent": ent, "owner_headers": owner_headers, "member": member, "project": project, "appointment": assign.json()["data"]}

    async def test_disable_strips_admin_and_appointments_atomically(self, test_client: TestClient, auth_headers: dict) -> None:
        env = self._prepare_granted_member(test_client, auth_headers)
        member_headers = _login(test_client, env["member"]["username"], USER_PWD)

        assert test_client.post(f"/tenant/members/{env['member']['id']}/disable", headers=env["owner_headers"]).json()["success"] is True
        # 会话清退
        assert test_client.get("/tenant/members/list", headers=member_headers).status_code == 401
        # Admin 撤销＋任命卸任（同事务）
        row = _member_of(test_client, auth_headers, env["ent"]["id"], member_id=env["member"]["id"])
        assert row["status"] == 1 and row["is_admin"] is False
        from sqlalchemy import text

        async with async_db_session() as session:
            appt = (
                (
                    await session.execute(
                        text("SELECT status, role_code FROM biz_project_member WHERE id = :id"), {"id": env["appointment"]["id"]}
                    )
                )
                .mappings()
                .one()
            )
            hazards = (
                (
                    await session.execute(
                        text("SELECT hazard_code FROM biz_project_member_hazard WHERE project_member_id = :id ORDER BY hazard_code"),
                        {"id": env["appointment"]["id"]},
                    )
                )
                .scalars()
                .all()
            )
        assert appt["status"] == 1 and appt["role_code"] == "SP", "任命卸任但保留角色快照"
        assert list(hazards) == ["01", "03"], "危大范围快照保留"
        audits = await _identity_audits("member_disable", tenant_id=env["ent"]["id"], user_id=env["member"]["user_id"])
        assert len(audits) == 1
        detail = json.loads(audits[0]["detail"])
        assert detail["revoked_admin"] is True
        assert detail["retired_appointments"][0]["role_code"] == "SP"

    async def test_reinstate_restores_ordinary_member_only(self, test_client: TestClient, auth_headers: dict) -> None:
        env = self._prepare_granted_member(test_client, auth_headers)
        assert test_client.post(f"/tenant/members/{env['member']['id']}/disable", headers=env["owner_headers"]).json()["success"] is True

        resp = test_client.post(f"/tenant/members/{env['member']['id']}/reinstate", json={"reason": "复职"}, headers=env["owner_headers"])
        assert resp.status_code < 300, resp.text
        data = resp.json()["data"]
        assert data["status"] == 0 and data["is_admin"] is False and data["is_owner"] is False
        # 不恢复项目任命：历史行仍是卸任
        from sqlalchemy import text

        async with async_db_session() as session:
            active = (
                await session.execute(
                    text("SELECT COUNT(*) FROM biz_project_member WHERE member_id = :mid AND status = 0 AND is_deleted = FALSE"),
                    {"mid": env["member"]["id"]},
                )
            ).scalar_one()
        assert active == 0, "复职绝不恢复历史任命"
        audits = await _identity_audits("member_reinstate", tenant_id=env["ent"]["id"], user_id=env["member"]["user_id"])
        assert len(audits) == 1 and audits[0]["source"] == "tenant"
        # 幂等：再次复职直接返回现状，不重复审计
        assert test_client.post(f"/tenant/members/{env['member']['id']}/reinstate", json={}, headers=env["owner_headers"]).status_code < 300
        assert len(await _identity_audits("member_reinstate", tenant_id=env["ent"]["id"], user_id=env["member"]["user_id"])) == 1
        # 复职后可重新登录（携带 tenant_id），B-01 拦截普通成员读取全员列表；管理员权限不复活
        member_headers = _login(test_client, env["member"]["username"], USER_PWD)
        assert test_client.get("/system/user/current/info", headers=member_headers).json()["data"]["tenant_id"] == env["ent"]["id"]
        assert test_client.get("/tenant/members/list", headers=member_headers).status_code == 403
        assert test_client.post("/tenant/members", json={"account": _account()}, headers=member_headers).status_code == 403

    def test_platform_reinstate_fallback_and_reason_required(self, test_client: TestClient, auth_headers: dict) -> None:
        """T-07：平台超管对正常企业受控复职兜底；必填原因；普通账号无权。"""
        env = self._prepare_granted_member(test_client, auth_headers)
        assert test_client.post(f"/tenant/members/{env['member']['id']}/disable", headers=env["owner_headers"]).json()["success"] is True

        # 缺原因 422
        assert test_client.post(
            f"/platform/enterprise/members/{env['member']['id']}/reinstate", json={}, headers=auth_headers
        ).status_code == 422
        # 非超管 403
        _, username, password = _mk_user(test_client, auth_headers)
        outsider = _login(test_client, username, password)
        assert test_client.post(
            f"/platform/enterprise/members/{env['member']['id']}/reinstate", json={"reason": "越权"}, headers=outsider
        ).status_code == 403
        # 超管兜底复职成功
        resp = test_client.post(
            f"/platform/enterprise/members/{env['member']['id']}/reinstate", json={"reason": "平台兜底复职"}, headers=auth_headers
        )
        assert resp.status_code < 300, resp.text
        assert resp.json()["data"]["status"] == 0

        # M3：冻结企业执行常规复职 → 409 ENTERPRISE_NOT_ACTIVE（而非 ENTERPRISE_NOT_FROZEN）
        assert test_client.post(f"/tenant/members/{env['member']['id']}/disable", headers=env["owner_headers"]).json()["success"] is True
        assert test_client.post(f"/platform/enterprise/freeze/{env['ent']['id']}", headers=auth_headers).json()["success"] is True
        frozen_resp = test_client.post(
            f"/platform/enterprise/members/{env['member']['id']}/reinstate",
            json={"reason": "冻结企业误复职"},
            headers=auth_headers,
        )
        assert frozen_resp.status_code == 409
        assert frozen_resp.json()["error_code"] == error_codes.ENTERPRISE_NOT_ACTIVE

    def test_reinstate_defensively_revokes_legacy_residual_grants(self, test_client: TestClient, auth_headers: dict) -> None:
        """M4：复职核心防御性调用 revoke_member_current_grants，兜底清洗迁移前已停用成员残留的 Admin/项目任命。"""
        from sqlalchemy import text

        env = self._prepare_granted_member(test_client, auth_headers)
        mid = env["member"]["id"]
        tid = env["ent"]["id"]
        pid = env["project"]["id"]
        assert test_client.post(f"/tenant/members/{mid}/disable", headers=env["owner_headers"]).json()["success"] is True

        async def _seed_dirty_residuals() -> None:
            async with async_db_session() as session, session.begin():
                admin_id = (
                    await session.execute(
                        text(
                            "INSERT INTO biz_tenant_admin (tenant_id, member_id, uuid, is_deleted, created_time, updated_time)"
                            " VALUES (:tid, :mid, :uuid, FALSE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                        ),
                        {"tid": tid, "mid": mid, "uuid": uuid.uuid4().hex},
                    )
                ).lastrowid
                await session.execute(
                    text(
                        "INSERT INTO biz_tenant_admin_permission (tenant_id, admin_id, permission_code, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:tid, :aid, 'tenant_member_manage', :uuid, FALSE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {"tid": tid, "aid": admin_id, "uuid": uuid.uuid4().hex},
                )
                await session.execute(
                    text("UPDATE biz_project_member SET status = 0 WHERE id = :apid"),
                    {"apid": env["appointment"]["id"]},
                )

        _run(_seed_dirty_residuals())

        resp = test_client.post(f"/tenant/members/{mid}/reinstate", json={"reason": "清洗残留复职"}, headers=env["owner_headers"])
        assert resp.status_code < 300, resp.text
        assert resp.json()["data"]["is_admin"] is False

        async def _check_cleaned() -> tuple[int, int]:
            async with async_db_session() as session:
                admins = (
                    await session.execute(text("SELECT COUNT(*) FROM biz_tenant_admin WHERE member_id = :mid"), {"mid": mid})
                ).scalar_one()
                active_appts = (
                    await session.execute(
                        text("SELECT COUNT(*) FROM biz_project_member WHERE project_id = :pid AND member_id = :mid AND status = 0"),
                        {"pid": pid, "mid": mid},
                    )
                ).scalar_one()
                return int(admins), int(active_appts)

        assert _run(_check_cleaned()) == (0, 0)


# ── T-03 手机号 / 微信 / 受控重置 ───────────────────────────────
class TestMobileWxAndPasswordReset:
    def test_mobile_unique_across_users(self, test_client: TestClient, auth_headers: dict) -> None:
        mobile = f"139{uuid.uuid4().int % 10**8:08d}"
        uid, _, _ = _mk_user(test_client, auth_headers)
        # 第一个账号绑定手机号成功
        assert test_client.put(f"/system/user/update/{uid}", json={"mobile": mobile}, headers=auth_headers).json()["success"] is True
        # 第二个账号使用同号 → 409 稳定错误码
        resp = test_client.post(
            "/system/user/create",
            json={"username": f"dup_{uuid.uuid4().hex[:8]}", "name": "重复手机号", "password": USER_PWD, "mobile": mobile},
            headers=auth_headers,
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.MOBILE_ALREADY_EXISTS
        uid2, _, _ = _mk_user(test_client, auth_headers)
        resp = test_client.put(f"/system/user/update/{uid2}", json={"mobile": mobile}, headers=auth_headers)
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.MOBILE_ALREADY_EXISTS

    def test_wx_phone_login_fail_closed(self, test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch) -> None:
        """C4 选项 A：必须同时核验 openid 已完成账密绑定；禁未注册自动建号、禁高权接管、禁未绑定裸手机号接管 SZ 等账号。"""
        from app.modules.system.auth import wx_mini_service as wx

        async def fake_phone(redis, code):
            return fake_phone.number

        openid_holder = {"openid": f"oid_phone_{uuid.uuid4().hex[:12]}"}

        async def fake_code2session(code: str):
            return {"openid": openid_holder["openid"], "session_key": "s", "unionid": None}

        monkeypatch.setattr(wx, "get_phone_number", fake_phone)
        monkeypatch.setattr(wx, "code2session", fake_code2session)

        # 缺少 login_code（裸手机号直登请求）→ 422
        assert test_client.post("/system/auth/wx-phone-login", json={"code": "x"}).status_code == 422

        # 未注册手机号 → 403 WX_USER_NOT_REGISTERED
        fake_phone.number = f"137{uuid.uuid4().int % 10**8:08d}"
        resp = test_client.post("/system/auth/wx-phone-login", json={"code": "x", "login_code": "l1"})
        assert resp.status_code == 403
        assert resp.json()["error_code"] == error_codes.WX_USER_NOT_REGISTERED

        # 高权：企业 Owner → 403 WX_PRIVILEGED_TAKEOVER_FORBIDDEN
        ent = _provision(test_client, auth_headers)
        owner_uid = ent["admin_user_id"]
        owner_mobile = f"138{uuid.uuid4().int % 10**8:08d}"
        assert test_client.put(f"/system/user/update/{owner_uid}", json={"mobile": owner_mobile}, headers=auth_headers).json()["success"] is True
        fake_phone.number = owner_mobile
        resp = test_client.post("/system/auth/wx-phone-login", json={"code": "x", "login_code": "l1"})
        assert resp.status_code == 403
        assert resp.json()["error_code"] == error_codes.WX_PRIVILEGED_TAKEOVER_FORBIDDEN

        # 未绑定 openid 的普通成员 与 项目总监（SZ）→ 一律 403 WX_OPENID_UNBOUND（堵住裸手机号接管口子）
        owner_headers = _login(test_client, ent["admin_username"], USER_PWD)
        member = _create_member(test_client, owner_headers, account=_account())
        member_mobile = f"136{uuid.uuid4().int % 10**8:08d}"
        assert test_client.put(
            f"/system/user/update/{member['user_id']}", json={"mobile": member_mobile}, headers=auth_headers
        ).json()["success"] is True
        sz_member = _create_member(test_client, owner_headers, account=_account())
        sz_mobile = f"135{uuid.uuid4().int % 10**8:08d}"
        assert test_client.put(
            f"/system/user/update/{sz_member['user_id']}", json={"mobile": sz_mobile}, headers=auth_headers
        ).json()["success"] is True
        project = test_client.post("/tenant/projects", json={"name": f"wx总监-{uuid.uuid4().hex[:6]}"}, headers=owner_headers).json()["data"]
        assert test_client.post(
            f"/tenant/projects/{project['id']}/members", json={"member_id": sz_member["id"], "role_code": "SZ"}, headers=owner_headers
        ).status_code < 300

        for phone in (member_mobile, sz_mobile):
            fake_phone.number = phone
            unbound = test_client.post("/system/auth/wx-phone-login", json={"code": "x", "login_code": "l1"})
            assert unbound.status_code == 403
            assert unbound.json()["error_code"] == error_codes.WX_OPENID_UNBOUND

        # 账密复核完成 wx-bind 后，匹配 openid → 放行并签发移动端会话
        bind_resp = test_client.post(
            "/system/auth/wx-bind",
            json={"code": "l1", "username": member["username"], "password": USER_PWD},
        )
        assert bind_resp.status_code < 300, bind_resp.text

        # openid 已绑定 member，却拿着 SZ 的手机号尝试登录 → 409 WX_OPENID_CONFLICT
        fake_phone.number = sz_mobile
        mismatch = test_client.post("/system/auth/wx-phone-login", json={"code": "x", "login_code": "l1"})
        assert mismatch.status_code == 409
        assert mismatch.json()["error_code"] == error_codes.WX_OPENID_CONFLICT

        # openid 与手机号归属一致 → 200 登录成功
        fake_phone.number = member_mobile
        resp = test_client.post("/system/auth/wx-phone-login", json={"code": "x", "login_code": "l1"})
        assert resp.status_code == 200, resp.text
        session = _snapshot(resp.json()["data"]["access_token"])
        assert session["login_type"] == "wx_mini_phone" and session["client"] == "mp"
        assert session["refresh_ttl"] == 14 * 24 * 3600

    def test_wx_bind_and_login_state_machine(self, test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch) -> None:
        """openid 绑定状态机：密码复核、双向唯一、幂等、高权禁绑、停用拒绝。"""
        from app.modules.system.auth import wx_mini_service as wx

        openid_holder = {"openid": f"openid_{uuid.uuid4().hex[:16]}"}

        async def fake_code2session(code: str):
            return {"openid": openid_holder["openid"], "session_key": "s", "unionid": None}

        monkeypatch.setattr(wx, "code2session", fake_code2session)

        ent = _provision(test_client, auth_headers)
        owner_headers = _login(test_client, ent["admin_username"], USER_PWD)
        member = _create_member(test_client, owner_headers, account=_account())
        username = member["username"]

        # 未绑定 openid 直接登录 → 403
        resp = test_client.post("/system/auth/wx-login", json={"code": "x"})
        assert resp.status_code == 403
        assert resp.json()["error_code"] == error_codes.WX_OPENID_UNBOUND

        # 密码错误 → 403；正确 → 绑定成功
        assert test_client.post(
            "/system/auth/wx-bind", json={"code": "x", "username": username, "password": "WrongPwd1"}
        ).status_code == 403
        resp = test_client.post("/system/auth/wx-bind", json={"code": "x", "username": username, "password": USER_PWD})
        assert resp.status_code < 300, resp.text
        # 幂等：重复绑定同一 openid
        assert test_client.post("/system/auth/wx-bind", json={"code": "x", "username": username, "password": USER_PWD}).status_code < 300

        # openid 登录成功
        resp = test_client.post("/system/auth/wx-login", json={"code": "x"})
        assert resp.status_code == 200, resp.text

        # openid 已被绑定：他人绑定 → 409 冲突
        member2 = _create_member(test_client, owner_headers, account=_account())
        resp = test_client.post("/system/auth/wx-bind", json={"code": "x", "username": member2["username"], "password": USER_PWD})
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.WX_OPENID_CONFLICT

        # 账号已绑定其他 openid → 409
        openid_holder["openid"] = f"openid_{uuid.uuid4().hex[:16]}"
        resp = test_client.post("/system/auth/wx-bind", json={"code": "x", "username": username, "password": USER_PWD})
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.WX_USER_ALREADY_BOUND

        # 高权（Owner）禁止绑定
        resp = test_client.post(
            "/system/auth/wx-bind", json={"code": "x", "username": ent["admin_username"], "password": USER_PWD}
        )
        assert resp.status_code == 403
        assert resp.json()["error_code"] == error_codes.WX_PRIVILEGED_TAKEOVER_FORBIDDEN

        # 停用成员：会话清退；随后停用登录账号（sys_user）：openid 登录 fail closed
        assert test_client.post(f"/tenant/members/{member['id']}/disable", headers=owner_headers).json()["success"] is True
        assert test_client.patch(
            "/system/user/status/batch", json={"ids": [member["user_id"]], "status": 1}, headers=auth_headers
        ).json()["success"] is True
        from sqlalchemy import text as _text

        async def _load_openid():
            async with async_db_session() as session:
                return (
                    await session.execute(_text("SELECT openid FROM sys_user_wx_binding WHERE user_id = :uid"), {"uid": member["user_id"]})
                ).scalar_one()

        bound_openid = _run(_load_openid())

        async def fake_code2session_disabled(code: str):
            return {"openid": bound_openid, "session_key": "s", "unionid": None}

        monkeypatch.setattr(wx, "code2session", fake_code2session_disabled)
        resp = test_client.post("/system/auth/wx-login", json={"code": "x"})
        assert resp.status_code in (401, 403), resp.text

    def test_controlled_password_reset_full_chain(self, test_client: TestClient, auth_headers: dict) -> None:
        """受控重置：必填原因→一次性强密(no-store)→强改密→解锁→清会话→审计；秘密不入审计。"""
        uid, username, password = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid)
        user_headers = _login(test_client, username, password)

        # 触发锁定：连续 5 次错误密码
        for _ in range(5):
            assert test_client.post("/system/auth/login", data={"username": username, "password": "WrongPwd1"}).status_code in (400, 401)
        locked = test_client.post("/system/auth/login", data={"username": username, "password": password})
        assert locked.status_code == 429
        assert locked.json()["error_code"] == error_codes.PASSWORD_ATTEMPTS_LOCKED

        # 必填原因
        assert test_client.post(f"/platform/user-admin/{uid}/password-reset", json={"confirm": True}, headers=auth_headers).status_code == 422
        # 非超管禁止
        _, u2, p2 = _mk_user(test_client, auth_headers)
        assert test_client.post(
            f"/platform/user-admin/{uid}/password-reset", json={"reason": "越权", "confirm": True}, headers=_login(test_client, u2, p2)
        ).status_code == 403

        resp = test_client.post(
            f"/platform/user-admin/{uid}/password-reset", json={"reason": "员工忘密核验重置", "confirm": True}, headers=auth_headers
        )
        assert resp.status_code < 300, resp.text
        assert resp.headers.get("Cache-Control") == "no-store"
        new_password = resp.json()["data"]["new_password"]
        assert len(new_password) == 12
        # 旧会话清退
        assert test_client.get("/system/user/current/info", headers=user_headers).status_code == 401
        # 锁定解除：新密码可登录；登录响应标记强改密
        login = test_client.post("/system/auth/login", data={"username": username, "password": new_password})
        assert login.status_code == 200, login.text
        assert login.json()["data"]["user_info"]["must_change_password"] is True
        temp_headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
        # 强改密门：改密/自查外的请求 403
        blocked = test_client.get("/tenant/members/list", headers=temp_headers)
        assert blocked.status_code == 403
        assert blocked.json()["error_code"] == error_codes.PASSWORD_MUST_CHANGE
        # 改密成功 → 旧会话（含本次）失效 → 新密码重新登录恢复
        final_password = "Final#Pass9"
        change = test_client.put(
            "/system/user/password/change", json={"old_password": new_password, "new_password": final_password}, headers=temp_headers
        )
        assert change.status_code < 300, change.text
        assert test_client.get("/system/user/current/info", headers=temp_headers).status_code == 401
        renewed = _login(test_client, username, final_password)
        assert test_client.get("/tenant/members/list", headers=renewed).status_code == 200
        # 审计留痕且不包含秘密
        async def _audits():
            return await _identity_audits("password_reset", user_id=uid)

        rows = _run(_audits())
        assert len(rows) == 1 and rows[0]["reason"] == "员工忘密核验重置"
        assert new_password not in (rows[0]["detail"] or "") and final_password not in (rows[0]["detail"] or "")
        # 超管账号不可作为目标
        admin_id = test_client.get("/system/user/current/info", headers=auth_headers).json()["data"]["id"]
        assert test_client.post(
            f"/platform/user-admin/{admin_id}/password-reset", json={"reason": "超管目标", "confirm": True}, headers=auth_headers
        ).status_code == 403

    def test_legacy_system_user_password_reset_aligned(self, test_client: TestClient, auth_headers: dict) -> None:
        """S-02：旧接口 PUT /system/user/password/reset/{id} 已停用返回 403，强制走受控重置入口。"""
        uid, username, password = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid)
        old_headers = _login(test_client, username, password)

        # 触发锁定
        for _ in range(5):
            test_client.post("/system/auth/login", data={"username": username, "password": "WrongPwd1"})
        assert test_client.post("/system/auth/login", data={"username": username, "password": password}).status_code == 429

        reset_pwd = "ResetAlign#9"
        resp = test_client.put(
            f"/system/user/password/reset/{uid}", json={"password": reset_pwd}, headers=auth_headers
        )
        assert resp.status_code == 403, resp.text
        # S-02 改用平台受控重置入口完成强改密＋清旧会话＋解锁＋审计
        ctrl = test_client.post(
            f"/platform/user-admin/{uid}/password-reset",
            json={"reason": "S-02受控重置替代", "confirm": True},
            headers=auth_headers,
        )
        assert ctrl.status_code == 200, ctrl.text
        new_pwd = ctrl.json()["data"]["new_password"]
        assert test_client.get("/system/user/current/info", headers=old_headers).status_code == 401
        login = test_client.post("/system/auth/login", data={"username": username, "password": new_pwd})
        assert login.status_code == 200, login.text
        assert login.json()["data"]["user_info"]["must_change_password"] is True
        audits = _run(_identity_audits("password_reset", user_id=uid))
        assert len(audits) == 1 and new_pwd not in (audits[0]["detail"] or "")


# ── T-04 密码与会话策略 ─────────────────────────────────────────
class TestPasswordAndSessionPolicy:
    def test_transfer_password_recheck_shares_lockout(self, test_client: TestClient, auth_headers: dict) -> None:
        """移交密码复核：错误 403 稳定码；与登录共用计数，5 错后锁定（429）。"""
        ent = _provision(test_client, auth_headers)
        owner_headers = _login(test_client, ent["admin_username"], USER_PWD)
        target = _create_member(test_client, owner_headers, account=_account())

        resp = test_client.post(
            "/tenant/owner/transfer",
            json={"target_member_id": target["id"], "reason": "复核失败", "confirm": True, "password": "WrongPwd1"},
            headers=owner_headers,
        )
        assert resp.status_code == 403
        assert resp.json()["error_code"] == error_codes.PASSWORD_REVERIFY_FAILED
        # 再错 4 次（与登录共用账号级计数）→ 锁定
        for _ in range(4):
            test_client.post(
                "/tenant/owner/transfer",
                json={"target_member_id": target["id"], "reason": "复核失败", "confirm": True, "password": "WrongPwd1"},
                headers=owner_headers,
            )
        locked = test_client.post(
            "/tenant/owner/transfer",
            json={"target_member_id": target["id"], "reason": "锁定期", "confirm": True, "password": USER_PWD},
            headers=owner_headers,
        )
        assert locked.status_code == 429
        assert locked.json()["error_code"] == error_codes.PASSWORD_ATTEMPTS_LOCKED
        # 登录同样被锁（共用计数）
        login = test_client.post("/system/auth/login", data={"username": ent["admin_username"], "password": USER_PWD})
        assert login.status_code == 429

    def test_pc_token_profile_and_refresh_rotation(self, test_client: TestClient, auth_headers: dict) -> None:
        uid, username, password = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid)
        headers = _login(test_client, username, password)
        session = _snapshot(_token(headers))
        assert session["client"] == "pc"
        assert session["access_ttl"] == 2 * 3600
        assert session["refresh_ttl"] == 7 * 24 * 3600
        assert session["max_lifetime"] == 7 * 24 * 3600

        # Refresh 轮换：必须返回不同令牌；旧 refresh 重放 → 会话撤销（401 语义）
        login = test_client.post("/system/auth/login", data={"username": username, "password": password}).json()["data"]
        rotated = test_client.post("/system/auth/token/refresh", json=login["refresh_token"])
        assert rotated.status_code == 200, rotated.text
        rotated_data = rotated.json()["data"]
        assert rotated_data["refresh_token"] != login["refresh_token"]
        assert rotated_data["access_token"] != login["access_token"]
        replay = test_client.post("/system/auth/token/refresh", json=login["refresh_token"])
        assert replay.status_code in (400, 401)
        # 会话被撤销：新 access 也失效
        assert test_client.get(
            "/system/user/current/info", headers={"Authorization": f"Bearer {rotated_data['access_token']}"}
        ).status_code == 401

    def test_refresh_token_same_second_and_cross_time_rotation(self, test_client: TestClient, auth_headers: dict) -> None:
        """C3：PC 端（refresh_ttl==max_lifetime==7d）及 MP 后 14 天窗口同秒/跨时间刷新 new != old，重放必撤销。"""
        from datetime import UTC, datetime, timedelta

        from conftest import _mock_redis_store

        from app.core.security import decode_access_token

        uid, username, password = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid)

        # S-05：/system/auth/login 强制签发 pc 档位（即便传 wx_mini 仍按 pc 7天上限）；MP 30天会话由微信端路径签发
        spoofed = test_client.post("/system/auth/login", data={"username": username, "password": password, "login_type": "wx_mini"})
        assert spoofed.status_code == 200, spoofed.text
        assert _snapshot(spoofed.json()["data"]["access_token"])["client"] == "pc"

        from starlette.requests import Request as StarletteRequest
        from conftest import _mock_redis
        from app.modules.system.auth.service import LoginService
        from app.modules.system.user.model import UserModel

        async def _issue_mp_tokens() -> dict[str, str]:
            async with async_db_session() as session:
                user_obj = await session.get(UserModel, uid)
                fake_req = StarletteRequest({"type": "http", "headers": [], "client": ("127.0.0.1", 0)})
                jwt_out = await LoginService.create_token(fake_req, _mock_redis, user_obj, "wx_mini", "内网IP", session)
                return {"access_token": jwt_out.access_token, "refresh_token": jwt_out.refresh_token}

        for mode, offset_seconds in (("pc", 0), ("pc", 2 * 3600), ("pc", 24 * 3600), ("mp", 20 * 24 * 3600)):
            if mode == "pc":
                login_resp = test_client.post(
                    "/system/auth/login",
                    data={"username": username, "password": password, "login_type": "PC端"},
                )
                assert login_resp.status_code == 200, login_resp.text
                tokens = login_resp.json()["data"]
            else:
                tokens = _run(_issue_mp_tokens())
            old_refresh = tokens["refresh_token"]
            sid = decode_access_token(tokens["access_token"]).sub
            if offset_seconds:
                session_key = f"user_session:{sid}".encode()
                raw = _mock_redis_store.get(session_key) or _mock_redis_store.get(f"user_session:{sid}")  # type: ignore[arg-type]
                if raw is None:
                    session_key = f"user_session:{sid}"  # type: ignore[assignment]
                    raw = _mock_redis_store[session_key]  # type: ignore[index]
                payload = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
                payload["created_at"] = (datetime.now(UTC) - timedelta(seconds=offset_seconds)).isoformat()
                encoded = json.dumps(payload, ensure_ascii=False)
                _mock_redis_store[session_key] = encoded.encode() if isinstance(raw, bytes) else encoded  # type: ignore[index]

            # 同一秒内连续刷新，jti 随机性保证 new_refresh != old_refresh
            refreshed = test_client.post("/system/auth/token/refresh", json=old_refresh)
            assert refreshed.status_code == 200, refreshed.text
            new_tokens = refreshed.json()["data"]
            assert new_tokens["refresh_token"] != old_refresh
            assert decode_access_token(new_tokens["refresh_token"]).jti != decode_access_token(old_refresh).jti

            # 重放旧令牌 → 撤销整个会话，新 access 立即 401
            replay = test_client.post("/system/auth/token/refresh", json=old_refresh)
            assert replay.status_code in (400, 401)
            assert test_client.get(
                "/system/user/current/info", headers={"Authorization": f"Bearer {new_tokens['access_token']}"}
            ).status_code == 401

    def test_progressive_rehash_on_login(self, test_client: TestClient, auth_headers: dict) -> None:
        """存量低迭代 PBKDF2 哈希：登录成功后按当前 600k 策略再哈希。"""
        uid, username, _ = _mk_user(test_client, auth_headers)
        legacy_password = "Legacy#Pass1"
        salt = b"legacy-salt-16b"
        dk = hashlib.pbkdf2_hmac("sha256", legacy_password.encode(), salt, 1000)
        legacy_hash = f"$pbkdf2-sha256$1000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"

        async def _set_legacy():
            from sqlalchemy import text

            async with async_db_session() as session, session.begin():
                await session.execute(text("UPDATE sys_user SET password = :h WHERE id = :id"), {"h": legacy_hash, "id": uid})

        _run(_set_legacy())
        resp = test_client.post("/system/auth/login", data={"username": username, "password": legacy_password})
        assert resp.status_code == 200, resp.text

        async def _load_hash():
            from sqlalchemy import text

            async with async_db_session() as session:
                return (await session.execute(text("SELECT password FROM sys_user WHERE id = :id"), {"id": uid})).scalar_one()

        upgraded = _run(_load_hash())
        assert upgraded.startswith("$pbkdf2-sha256$600000$"), "登录成功后必须按当前策略再哈希"

    def test_initial_password_response_no_store_and_must_change(
        self, test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """一步开通生成初始密码：no-store＋首次强改密门；租户新建成员同样返回一次性密码；操作日志脱敏。"""
        from app.config.setting import settings
        from app.core.router_class import _redact_sensitive

        redacted = _redact_sensitive(
            {
                "data": {
                    "admin_initial_password": "Secret1!",
                    "initial_password": "Secret2!",
                    "new_password": "Secret3!",
                }
            }
        )
        assert redacted == {
            "data": {
                "admin_initial_password": "******",
                "initial_password": "******",
                "new_password": "******",
            }
        }

        monkeypatch.setattr(settings, "OPERATION_RECORD_METHOD", ["POST", "PUT", "PATCH", "DELETE"])
        username = f"icp_{uuid.uuid4().hex[:8]}"
        resp = test_client.post(
            "/platform/enterprise/create",
            json={"name": f"初始密码企业-{uuid.uuid4().hex[:6]}", "admin_account": {"username": username, "name": "管理员"}},
            headers=auth_headers,
        )
        assert resp.status_code < 300, resp.text
        assert resp.headers.get("Cache-Control") == "no-store"
        initial = resp.json()["data"]["admin_initial_password"]
        assert initial

        monkeypatch.setattr(settings, "OPERATION_RECORD_METHOD", [])
        login = test_client.post("/system/auth/login", data={"username": username, "password": initial}).json()["data"]
        assert login["user_info"]["must_change_password"] is True

        # 租户侧新建账号成员：一次性密码返回＋no-store
        ent2 = _provision(test_client, auth_headers)
        owner_headers = _login(test_client, ent2["admin_username"], USER_PWD)

        monkeypatch.setattr(settings, "OPERATION_RECORD_METHOD", ["POST", "PUT", "PATCH", "DELETE"])
        member_resp = test_client.post("/tenant/members", json={"account": _account(password=None)}, headers=owner_headers)
        assert member_resp.status_code < 300, member_resp.text
        assert member_resp.headers.get("Cache-Control") == "no-store"
        member_initial = member_resp.json()["data"]["initial_password"]
        assert member_initial

        # C2：操作日志脱敏断言 — initial_password / admin_initial_password / new_password 必须落库为 ******
        reset_resp = test_client.post(
            f"/platform/user-admin/{member_resp.json()['data']['user_id']}/password-reset",
            json={"reason": "日志脱敏验证", "confirm": True},
            headers=auth_headers,
        )
        assert reset_resp.status_code < 300, reset_resp.text
        reset_pwd = reset_resp.json()["data"]["new_password"]

        from sqlalchemy import text

        async def _load_op_logs() -> list[tuple[str, str, str]]:
            async with async_db_session() as session:
                rows = (
                    await session.execute(
                        text(
                            "SELECT request_path, request_payload, response_json FROM sys_operation_log"
                            " WHERE request_path LIKE '%/platform/enterprise/create'"
                            " OR request_path LIKE '%/tenant/members'"
                            " OR request_path LIKE '%/password-reset'"
                            " ORDER BY id"
                        )
                    )
                ).all()
                return [(r[0], r[1] or "", r[2] or "") for r in rows]

        logs = _run(_load_op_logs())
        by_suffix = {
            "enterprise": [r for r in logs if r[0].endswith("/platform/enterprise/create")],
            "member": [r for r in logs if r[0].endswith("/tenant/members")],
            "reset": [r for r in logs if r[0].endswith("/password-reset")],
        }
        assert by_suffix["enterprise"] and by_suffix["member"] and by_suffix["reset"]
        for secret in (initial, member_initial, reset_pwd):
            for _, req_p, resp_j in logs:
                assert secret not in req_p and secret not in resp_j, "明文初始/重置密码绝不能落入操作日志"
        assert '"admin_initial_password": "******"' in by_suffix["enterprise"][-1][2]
        assert '"initial_password": "******"' in by_suffix["member"][-1][2]
        assert '"new_password": "******"' in by_suffix["reset"][-1][2]


# ── T-08 项目任命约束 ───────────────────────────────────────────
class TestProjectAppointmentConstraints:
    def _env(self, client: TestClient, auth_headers: dict) -> dict:
        ent = _provision(client, auth_headers)
        owner_headers = _login(client, ent["admin_username"], USER_PWD)
        m1 = _create_member(client, owner_headers, account=_account())
        m2 = _create_member(client, owner_headers, account=_account())
        project = client.post("/tenant/projects", json={"name": f"任命项目-{uuid.uuid4().hex[:6]}"}, headers=owner_headers).json()["data"]
        return {"ent": ent, "owner_headers": owner_headers, "m1": m1, "m2": m2, "project": project}

    def test_single_sz_and_single_role_per_project(self, test_client: TestClient, auth_headers: dict) -> None:
        env = self._env(test_client, auth_headers)
        pid = env["project"]["id"]
        assert test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SZ"}, headers=env["owner_headers"]
        ).status_code < 300
        # 第二人在任 SZ → 409 稳定错误码
        resp = test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m2"]["id"], "role_code": "SZ"}, headers=env["owner_headers"]
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.PROJECT_SZ_ALREADY_ACTIVE
        # 同成员同项目第二个有效角色 → 409
        resp = test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SA"}, headers=env["owner_headers"]
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == error_codes.PROJECT_APPOINTMENT_ACTIVE_EXISTS
        # 幂等：同成员同角色重复提交返回同一任命
        again = test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SZ"}, headers=env["owner_headers"]
        )
        assert again.status_code < 300
        # Owner 未任命不能读项目成员 → 用任命成员读
        m1_headers = _login(test_client, env["m1"]["username"], USER_PWD)
        rows = test_client.get(f"/tenant/projects/{pid}/members", headers=m1_headers).json()["data"]
        active = [r for r in rows if r["status"] == 0]
        assert len(active) == 1 and active[0]["member_id"] == env["m1"]["id"]

    def test_replace_sz_atomic_flow_with_snapshot(self, test_client: TestClient, auth_headers: dict) -> None:
        """专监升总监换任：卸任旧任命（快照保留）＋卸任原总监＋新任命，一事务完成。"""
        env = self._env(test_client, auth_headers)
        pid = env["project"]["id"]
        assert test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SZ"}, headers=env["owner_headers"]
        ).status_code < 300
        sp = test_client.post(
            f"/tenant/projects/{pid}/members",
            json={"member_id": env["m2"]["id"], "role_code": "SP", "hazard_codes": ["02"]},
            headers=env["owner_headers"],
        ).json()["data"]

        # 缺原因/未确认 → 422
        assert test_client.post(
            f"/tenant/projects/{pid}/members/replace",
            json={"member_id": env["m2"]["id"], "role_code": "SZ"},
            headers=env["owner_headers"],
        ).status_code == 422
        resp = test_client.post(
            f"/tenant/projects/{pid}/members/replace",
            json={"member_id": env["m2"]["id"], "role_code": "SZ", "reason": "总监换任", "confirm": True},
            headers=env["owner_headers"],
        )
        assert resp.status_code < 300, resp.text
        assert resp.json()["data"]["role_code"] == "SZ"

        m2_headers = _login(test_client, env["m2"]["username"], USER_PWD)
        rows = test_client.get(f"/tenant/projects/{pid}/members", headers=m2_headers).json()["data"]
        active = [r for r in rows if r["status"] == 0]
        assert len(active) == 1 and active[0]["member_id"] == env["m2"]["id"] and active[0]["role_code"] == "SZ"
        retired = {r["id"]: r for r in rows if r["status"] == 1}
        assert sp["id"] in retired and retired[sp["id"]]["role_code"] == "SP"
        assert retired[sp["id"]]["hazard_codes"] == ["02"], "卸任行保留危大范围快照"
        assert any(r["member_id"] == env["m1"]["id"] and r["role_code"] == "SZ" for r in retired.values())
        # 审计留痕
        audits = _run(_identity_audits("appointment_replace", tenant_id=env["ent"]["id"]))
        assert len(audits) == 1
        detail = json.loads(audits[0]["detail"])
        assert detail["new_role_code"] == "SZ" and len(detail["retired"]) == 2

        # 幂等：目标状态已达成时重复换任直接返回现状
        resp = test_client.post(
            f"/tenant/projects/{pid}/members/replace",
            json={"member_id": env["m2"]["id"], "role_code": "SZ", "reason": "重复提交", "confirm": True},
            headers=env["owner_headers"],
        )
        assert resp.status_code < 300
        assert len(_run(_identity_audits("appointment_replace", tenant_id=env["ent"]["id"]))) == 1

    def test_reappoint_after_retire_and_disable_race_semantics(self, test_client: TestClient, auth_headers: dict) -> None:
        """卸任后再任命产生新行（历史保留）；停用成员不得留有效任命。"""
        env = self._env(test_client, auth_headers)
        pid = env["project"]["id"]
        first = test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SA"}, headers=env["owner_headers"]
        ).json()["data"]
        assert test_client.post(
            f"/tenant/projects/{pid}/members/{first['id']}/disable", headers=env["owner_headers"]
        ).status_code < 300
        # 重复卸任幂等
        assert test_client.post(
            f"/tenant/projects/{pid}/members/{first['id']}/disable", headers=env["owner_headers"]
        ).status_code < 300
        second = test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SP", "hazard_codes": ["05"]},
            headers=env["owner_headers"],
        )
        assert second.status_code < 300, second.text
        assert second.json()["data"]["id"] != first["id"]

        # 成员停用：在任任命同事务卸任；再任命被拒
        assert test_client.post(f"/tenant/members/{env['m1']['id']}/disable", headers=env["owner_headers"]).json()["success"] is True
        resp = test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": env["m1"]["id"], "role_code": "SA"}, headers=env["owner_headers"]
        )
        assert resp.status_code == 403
        # 历史行全部保留（1 条 SA 卸任 + 1 条 SP 卸任）
        from sqlalchemy import text as _text

        async def _count():
            async with async_db_session() as session:
                return (
                    await session.execute(
                        _text("SELECT COUNT(*) FROM biz_project_member WHERE project_id = :pid AND member_id = :mid AND is_deleted = FALSE"),
                        {"pid": pid, "mid": env["m1"]["id"]},
                    )
                ).scalar_one()

        assert _run(_count()) == 2

    def test_hazard_codes_single_source_rejects_obsolete_12(self, test_client: TestClient, auth_headers: dict) -> None:
        """M1：HAZARD_CODES 与 evidence_contract.CATEGORY_CODES 同源（仅 01~11），废止的第 12 类被 403 拒绝。"""
        from app.core.tenant_permission import HAZARD_CODES
        from evidence_contract import CATEGORY_CODES

        assert HAZARD_CODES == frozenset(str(c) for c in CATEGORY_CODES)
        assert "12" not in HAZARD_CODES

        env = self._env(test_client, auth_headers)
        pid = env["project"]["id"]
        rejected = test_client.post(
            f"/tenant/projects/{pid}/members",
            json={"member_id": env["m1"]["id"], "role_code": "SP", "hazard_codes": ["12"]},
            headers=env["owner_headers"],
        )
        assert rejected.status_code == 403

    async def test_concurrent_sz_assign_single_winner(self, test_client: TestClient) -> None:
        """双成员并发任命 SZ：项目行锁序列化，仅一成一 409（MySQL/PG）。"""
        from app.core.base_schema import CoreUserSchema
        from app.core.database import async_engine
        from app.core.tenant_context import TenantRequestContext

        if async_engine.dialect.name not in {"mysql", "postgresql"}:
            pytest.skip("SQLite 无 SELECT FOR UPDATE/行锁语义；真实并发互斥由 test_identity_closure_mysql.py 覆盖")

        async with async_db_session() as seed, seed.begin():
            ent_id = await _seed_enterprise(seed, "并发任命企业")
            owner_user = await _seed_user(seed, f"szrace_o_{uuid.uuid4().hex[:6]}")
            u1 = await _seed_user(seed, f"szrace_a_{uuid.uuid4().hex[:6]}")
            u2 = await _seed_user(seed, f"szrace_b_{uuid.uuid4().hex[:6]}")
            crud = MemberCRUD(AuthSchema(), seed)
            owner_m = await crud.create({"tenant_id": ent_id, "user_id": owner_user, "status": 0})
            m1 = await crud.create({"tenant_id": ent_id, "user_id": u1, "status": 0})
            m2 = await crud.create({"tenant_id": ent_id, "user_id": u2, "status": 0})
            await execute_owner_transfer(
                seed, _mock_redis(), tenant_id=ent_id, target_member_id=owner_m.id, operator_user_id=None, source="platform", reason="初始化"
            )
            from sqlalchemy import text

            project_id = (
                await seed.execute(
                    text(
                        "INSERT INTO biz_project (project_code, name, status, tenant_id, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:code, '并发项目', 0, :tid, :uuid, FALSE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                    ),
                    {"code": f"PRJ-{uuid.uuid4().hex[:8].upper()}", "tid": ent_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
        outcomes: list[str] = []

        async def _assign(member_id: int) -> None:
            async with async_db_session() as session, session.begin():
                TenantRequestContext.set(TenantRequestContext(tenant_id=ent_id, member_id=owner_m.id))
                try:
                    service = TenantProjectService(AuthSchema(user=CoreUserSchema(id=owner_user, is_superuser=False)), session)
                    await service.assign(project_id, ProjectAssignSchema(member_id=member_id, role_code="SZ"))
                    outcomes.append("success")
                except CustomException as exc:
                    outcomes.append(f"conflict:{exc.code}")
                finally:
                    TenantRequestContext.clear()

        await asyncio.gather(_assign(m1.id), _assign(m2.id))
        assert outcomes.count("success") == 1, outcomes
        assert any(o.startswith("conflict:409") for o in outcomes), outcomes

        async with async_db_session() as read_db:
            from sqlalchemy import text

            active_sz = (
                await read_db.execute(
                    text("SELECT COUNT(*) FROM biz_project_member WHERE project_id = :pid AND role_code = 'SZ' AND status = 0"),
                    {"pid": project_id},
                )
            ).scalar_one()
        assert active_sz == 1


# ── 种子与工具 ──────────────────────────────────────────────────
def _run(coro):
    """同步测试内执行协程（独立事件循环，避免与 TestClient 线程纠缠）。"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _mock_redis():
    from conftest import _mock_redis as redis

    return redis


def _superuser_schema():
    from app.core.base_schema import CoreUserSchema

    return CoreUserSchema(id=0, is_superuser=True)


async def _seed_enterprise(db, name: str) -> int:
    from app.modules.platform.enterprise.model import EnterpriseModel

    obj = EnterpriseModel(enterprise_code=f"ENT-{uuid.uuid4().hex[:8].upper()}", name=name, status=1)
    db.add(obj)
    await db.flush()
    return obj.id


async def _seed_user(db, username: str) -> int:
    from app.modules.system.user.model import UserModel

    obj = UserModel(username=username, password="not-a-real-hash", name=username, status=0)
    db.add(obj)
    await db.flush()
    return obj.id
