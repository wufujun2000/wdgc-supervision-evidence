"""T-0032 切片 C：B2 独立修复专项回归测试。

覆盖：跨企业角色占用、角色码空白/大小写、租户审计分页与三筛选/隔离、
description 300 上限、项目列表/详情 director_mobile 默认脱敏、
基线 diff 目标版本错误文案、relock 同版本幂等零新增审计。
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.dialects import mysql, postgresql, sqlite
from test_tenant_platform_api import _login, _mk_user, _provision

from app.common import error_codes
from app.core.base_schema import AuthSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext
from app.modules.platform.member.model import PlatIdentityAuditModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.system.role.service import RoleService
from app.modules.tenant.member.service import TenantMemberService

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]


def _account(*, mobile: str | None = None) -> dict:
    return {
        "username": f"b2_{uuid.uuid4().hex[:8]}",
        "name": "B2回归成员",
        "mobile": mobile,
        "password": "Abc123!x",
    }


def _create_member_and_login(client: TestClient, owner_headers: dict) -> tuple[dict, dict]:
    account = _account()
    resp = client.post("/tenant/members", json={"account": account}, headers=owner_headers)
    assert resp.status_code < 300, resp.text
    return resp.json()["data"], _login(client, account["username"], account["password"])


def _publish_baseline(version_code: str) -> int:
    async def _do() -> int:
        async with async_db_session() as db:
            svc = BaselineService(db)
            draft = await svc.create_draft_version(
                BaselineVersionCreateSchema(version_code=version_code, name=f"基线 {version_code}")
            )
            await svc.import_nodes(
                draft.id,
                [
                    StandardNodeRowSchema(
                        node_code="A-1-1",
                        volume=1,
                        seq=1,
                        category_code="01",
                        stage_code="01",
                        capture_mode="P",
                        min_duty_role="SA",
                        process_name="B2回归节点",
                    )
                ],
            )
            await svc.publish_version(draft.id)
            return draft.id

    return asyncio.run(_do())


class TestRoleDomainIsolation:
    def test_cross_tenant_holder_and_role_code_normalization(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        # 租户 A 的在任成员持有角色
        uid_oa, u_oa, p_oa = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_oa)
        hdr_oa = _login(test_client, u_oa, p_oa)
        member_a, _ = _create_member_and_login(test_client, hdr_oa)

        role_resp = test_client.post(
            "/system/role/create",
            json={"name": f"跨企业占用-{uuid.uuid4().hex[:6]}", "code": f"NOR_{uuid.uuid4().hex[:6]}"},
            headers=auth_headers,
        )
        assert role_resp.json()["success"] is True, role_resp.text
        role_id = role_resp.json()["data"]["id"]
        assert (
            test_client.put(
                f"/system/user/update/{member_a['user_id']}",
                json={"role_ids": [role_id]},
                headers=auth_headers,
            ).status_code
            == 200
        )

        # 另一个租户 B 的上下文下做占用判定：必须跨租户发现租户 A 的持有人，而非被钩子限制在本租户
        uid_ob, u_ob, p_ob = _mk_user(test_client, auth_headers)
        ent_b = _provision(test_client, auth_headers, admin_user_id=uid_ob)

        async def _probe_under_tenant_b() -> None:
            TenantRequestContext.set(TenantRequestContext(tenant_id=ent_b["id"]))
            try:
                async with async_db_session() as db:
                    with pytest.raises(CustomException) as exc_info:
                        await RoleService(AuthSchema(), db)._ensure_no_active_tenant_holder(
                            [role_id], action="隔离测试"
                        )
                    assert exc_info.value.error_code == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN
                    # 清空上下文仅作用于占用查询，不得污染调用方租户上下文
                    assert TenantRequestContext.require_tenant_id() == ent_b["id"]
            finally:
                TenantRequestContext.clear()

        asyncio.run(_probe_under_tenant_b())

        # 平台高权角色码比较统一 strip().upper()：小写/空白包裹均不得绕过
        role_name = role_resp.json()["data"]["name"]
        for candidate in (" sysadmin ", " super_admin "):
            upd = test_client.put(
                f"/system/role/update/{role_id}",
                json={"name": role_name, "code": candidate},
                headers=auth_headers,
            )
            assert upd.status_code == 403, upd.text
            assert upd.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

        # _set_user_roles 分配角色同样按 strip().upper() 匹配平台高权角色码：
        # 小写 sysadmin 角色分配给在任租户成员必须被拦截（旧精确匹配会漏放）
        lower_priv = test_client.post(
            "/system/role/create",
            json={"name": f"小写高权-{uuid.uuid4().hex[:6]}", "code": "sysadmin"},
            headers=auth_headers,
        )
        assert lower_priv.json()["success"] is True, lower_priv.text
        assign_lower = test_client.put(
            f"/system/user/update/{member_a['user_id']}",
            json={"role_ids": [lower_priv.json()["data"]["id"]]},
            headers=auth_headers,
        )
        assert assign_lower.status_code == 403, assign_lower.text
        assert assign_lower.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN


class TestTenantAuditPagination:
    def test_audit_pagination_filters_and_isolation(self, test_client: TestClient, auth_headers: dict) -> None:
        uid_oa, u_oa, p_oa = _mk_user(test_client, auth_headers)
        ent_a = _provision(test_client, auth_headers, admin_user_id=uid_oa)
        hdr_oa = _login(test_client, u_oa, p_oa)

        admin_a, hdr_admin = _create_member_and_login(test_client, hdr_oa)
        grant = test_client.post(
            "/tenant/admins",
            json={"member_id": admin_a["id"], "permissions": ["tenant_audit_view"]},
            headers=hdr_oa,
        )
        assert grant.status_code == 200, grant.text

        pa = test_client.post("/tenant/projects", json={"name": "审计项目A"}, headers=hdr_oa).json()["data"]
        pb = test_client.post("/tenant/projects", json={"name": "审计项目B"}, headers=hdr_oa).json()["data"]
        assert (
            test_client.put(f"/tenant/projects/{pa['id']}", json={"address": "审计路1号"}, headers=hdr_oa).status_code
            == 200
        )

        # 平台域写入一条同租户但 source=platform 的审计，租户日志必须隔离排除
        uid_extra, _, _ = _mk_user(test_client, auth_headers)
        bind = test_client.post(
            f"/platform/enterprise/{ent_a['id']}/members",
            json={"user_id": uid_extra, "reason": "平台补绑隔离验证"},
            headers=auth_headers,
        )
        assert bind.status_code < 300, bind.text

        all_resp = test_client.get("/tenant/audit-logs", params={"page_size": 100}, headers=hdr_admin)
        assert all_resp.status_code == 200, all_resp.text
        all_page = all_resp.json()["data"]
        all_items = all_page["items"]
        assert all_page["page_no"] == 1 and all_page["page_size"] == 100
        assert all_page["total"] == len(all_items) >= 4
        assert all(row["tenant_id"] == ent_a["id"] and row["source"] == "tenant" for row in all_items)
        assert all(row["event_type"] != "member_bind" for row in all_items)

        # 分页：page_size=2，两页结果不重复，has_next 与总数一致
        page1 = test_client.get(
            "/tenant/audit-logs", params={"page_no": 1, "page_size": 2}, headers=hdr_admin
        ).json()["data"]
        page2 = test_client.get(
            "/tenant/audit-logs", params={"page_no": 2, "page_size": 2}, headers=hdr_admin
        ).json()["data"]
        assert len(page1["items"]) == 2 and page1["has_next"] is True
        assert len(page2["items"]) >= 2 and page1["total"] == page2["total"]
        assert {row["id"] for row in page1["items"]}.isdisjoint({row["id"] for row in page2["items"]})

        # 操作人筛选
        by_operator = test_client.get(
            "/tenant/audit-logs",
            params={"operator_user_id": uid_oa, "page_size": 100},
            headers=hdr_admin,
        ).json()["data"]
        assert by_operator["items"]
        assert all(row["operator_user_id"] == uid_oa for row in by_operator["items"])
        other_operator = test_client.get(
            "/tenant/audit-logs",
            params={"operator_user_id": uid_extra, "page_size": 100},
            headers=hdr_admin,
        ).json()["data"]
        assert other_operator["total"] == 0 and other_operator["items"] == []

        # 涉及项目筛选：按 detail.project_id 匹配，且与返回 JSON 明细一致
        expected_project_a = [
            row for row in all_items if json.loads(row["detail"] or "{}").get("project_id") == pa["id"]
        ]
        by_project = test_client.get(
            "/tenant/audit-logs",
            params={"project_id": pa["id"], "page_size": 100},
            headers=hdr_admin,
        ).json()["data"]
        assert expected_project_a and by_project["total"] == len(expected_project_a)
        assert all(
            json.loads(row["detail"] or "{}").get("project_id") == pa["id"] for row in by_project["items"]
        )
        assert all(
            json.loads(row["detail"] or "{}").get("project_id") != pb["id"] for row in by_project["items"]
        )

        # 起止时间筛选
        now = datetime.now(UTC)
        future = (now + timedelta(days=1)).isoformat()
        past = (now - timedelta(days=1)).isoformat()
        future_only = test_client.get(
            "/tenant/audit-logs", params={"start_time": future}, headers=hdr_admin
        ).json()["data"]
        assert future_only["total"] == 0 and future_only["items"] == []
        window = test_client.get(
            "/tenant/audit-logs",
            params={"start_time": past, "end_time": future, "page_size": 100},
            headers=hdr_admin,
        ).json()["data"]
        assert window["total"] == all_page["total"]
        past_end = test_client.get(
            "/tenant/audit-logs", params={"end_time": past}, headers=hdr_admin
        ).json()["data"]
        assert past_end["total"] == 0 and past_end["items"] == []


class TestAuditProjectConditionDialects:
    @staticmethod
    def _service(dialect_name: str) -> TenantMemberService:
        bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect_name))
        db = SimpleNamespace(get_bind=lambda: bind)
        return TenantMemberService(AuthSchema(), db)  # type: ignore[arg-type]

    def test_mysql_where_compiles_json_valid_guard(self) -> None:
        condition = self._service("mysql")._audit_project_condition(42)
        stmt = sa.select(PlatIdentityAuditModel.__table__.c.id).where(condition)
        compiled = " ".join(
            str(stmt.compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})).split()
        )
        where = compiled.split(" WHERE ", 1)[1]
        assert (
            "json_valid(plat_identity_audit.detail) = 1 AND "
            "json_unquote(json_extract(plat_identity_audit.detail, '$.project_id')) = '42'"
        ) in where

    def test_sqlite_and_postgres_branches_unchanged(self) -> None:
        sqlite_condition = self._service("sqlite")._audit_project_condition(7)
        sqlite_sql = " ".join(
            str(sqlite_condition.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True})).split()
        )
        assert sqlite_sql == "json_extract(plat_identity_audit.detail, '$.project_id') = 7"
        assert "json_valid" not in sqlite_sql

        pg_condition = self._service("postgresql")._audit_project_condition(7)
        pg_sql = " ".join(
            str(pg_condition.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})).split()
        )
        assert pg_sql == (
            "json_extract_path_text(CAST(plat_identity_audit.detail AS JSONB), 'project_id') = '7'"
        )
        assert "json_valid" not in pg_sql

    def test_mysql_audit_queries_put_json_valid_in_where(self, monkeypatch: pytest.MonkeyPatch) -> None:
        statements: list[object] = []

        class _AuditResult:
            @staticmethod
            def all() -> list[object]:
                return []

        class _AuditDb:
            @staticmethod
            def get_bind():
                return SimpleNamespace(dialect=SimpleNamespace(name="mysql"))

            async def scalar(self, statement):
                statements.append(statement)
                return 0

            async def scalars(self, statement):
                statements.append(statement)
                return _AuditResult()

        async def _allow(_db, _permission: str) -> None:
            return None

        monkeypatch.setattr("app.modules.tenant.member.service.require_permission", _allow)
        service = TenantMemberService(AuthSchema(), _AuditDb())  # type: ignore[arg-type]
        TenantRequestContext.set(TenantRequestContext(tenant_id=9))
        try:
            page = asyncio.run(service.list_tenant_audit(project_id=42))
        finally:
            TenantRequestContext.clear()

        assert page.total == 0 and page.items == [] and page.has_next is False
        assert len(statements) == 2
        for statement in statements:
            compiled = " ".join(
                str(statement.compile(dialect=mysql.dialect(), compile_kwargs={"literal_binds": True})).split()
            )
            where = compiled.split(" WHERE ", 1)[1]
            assert (
                "json_valid(plat_identity_audit.detail) = 1 AND "
                "json_unquote(json_extract(plat_identity_audit.detail, '$.project_id')) = '42'"
            ) in where


class TestProjectDescriptionAndDirectorMobile:
    def test_description_max_length_300(self, test_client: TestClient, auth_headers: dict) -> None:
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        too_long = "备" * 301
        bad_create = test_client.post(
            "/tenant/projects", json={"name": "备注超长项目", "description": too_long}, headers=hdr_o
        )
        assert bad_create.status_code == 422, bad_create.text

        created = test_client.post(
            "/tenant/projects", json={"name": "备注上限项目", "description": "备" * 300}, headers=hdr_o
        )
        assert created.status_code == 200, created.text
        pid = created.json()["data"]["id"]
        assert len(created.json()["data"]["description"]) == 300

        bad_update = test_client.put(
            f"/tenant/projects/{pid}", json={"description": too_long}, headers=hdr_o
        )
        assert bad_update.status_code == 422, bad_update.text
        ok_update = test_client.put(
            f"/tenant/projects/{pid}", json={"description": "改" * 300}, headers=hdr_o
        )
        assert ok_update.status_code == 200, ok_update.text
        assert ok_update.json()["data"]["description"] == "改" * 300

    def test_director_mobile_masked_in_list_and_detail(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        raw_mobile = "13812340003"
        member_sz, _ = _create_member_and_login(test_client, hdr_o)
        # 用带手机号的成员作为总监；空值路径单列一个无手机号总监项目
        mobile_account = _account(mobile=raw_mobile)
        member_sz_mobile = test_client.post(
            "/tenant/members", json={"account": mobile_account}, headers=hdr_o
        ).json()["data"]

        p_without_sz = test_client.post("/tenant/projects", json={"name": "无总监项目"}, headers=hdr_o).json()["data"]
        p_with_sz = test_client.post("/tenant/projects", json={"name": "有总监项目"}, headers=hdr_o).json()["data"]
        p_sz_no_mobile = test_client.post(
            "/tenant/projects", json={"name": "总监无手机号项目"}, headers=hdr_o
        ).json()["data"]
        assert (
            test_client.post(
                f"/tenant/projects/{p_with_sz['id']}/members",
                json={"member_id": member_sz_mobile["id"], "role_code": "SZ"},
                headers=hdr_o,
            ).status_code
            == 200
        )
        assert (
            test_client.post(
                f"/tenant/projects/{p_sz_no_mobile['id']}/members",
                json={"member_id": member_sz["id"], "role_code": "SZ"},
                headers=hdr_o,
            ).status_code
            == 200
        )

        detail = test_client.get(f"/tenant/projects/{p_with_sz['id']}", headers=hdr_o)
        assert detail.status_code == 200, detail.text
        assert detail.json()["data"]["director_mobile"] == "138****0003"
        assert raw_mobile not in detail.text

        detail_no_sz = test_client.get(f"/tenant/projects/{p_without_sz['id']}", headers=hdr_o).json()["data"]
        assert detail_no_sz["director_mobile"] is None
        detail_no_mobile = test_client.get(
            f"/tenant/projects/{p_sz_no_mobile['id']}", headers=hdr_o
        ).json()["data"]
        assert detail_no_mobile["director_mobile"] is None

        listed = test_client.get("/tenant/projects/list", headers=hdr_o)
        assert listed.status_code == 200, listed.text
        assert raw_mobile not in listed.text
        by_id = {row["id"]: row for row in listed.json()["data"]}
        assert by_id[p_with_sz["id"]]["director_mobile"] == "138****0003"
        assert by_id[p_without_sz["id"]]["director_mobile"] is None

        # 普通成员批量列表路径同样脱敏
        p_sa = test_client.post("/tenant/projects", json={"name": "成员列表项目"}, headers=hdr_o).json()["data"]
        member_sa, hdr_sa = _create_member_and_login(test_client, hdr_o)
        assert (
            test_client.post(
                f"/tenant/projects/{p_sa['id']}/members",
                json={"member_id": member_sa["id"], "role_code": "SA"},
                headers=hdr_o,
            ).status_code
            == 200
        )
        assert (
            test_client.post(
                f"/tenant/projects/{p_with_sz['id']}/members",
                json={"member_id": member_sa["id"], "role_code": "SA"},
                headers=hdr_o,
            ).status_code
            == 200
        )
        member_list = test_client.get("/tenant/projects/list", headers=hdr_sa)
        assert member_list.status_code == 200, member_list.text
        assert raw_mobile not in member_list.text
        assert any(row["id"] == p_with_sz["id"] and row["director_mobile"] == "138****0003" for row in member_list.json()["data"])


class TestBaselineDiffAndRelockAudit:
    def test_diff_message_and_relock_same_version_audit_idempotent(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        v1_id = _publish_baseline(f"b2-v1-{uuid.uuid4().hex[:6]}")
        project = test_client.post("/tenant/projects", json={"name": "换锁幂等项目"}, headers=hdr_o)
        assert project.status_code == 200, project.text
        pid = project.json()["data"]["id"]

        # 草稿目标版本：错误文案必须明确包含“未发布或已归档”
        draft = test_client.post(
            "/platform/node-library/versions",
            json={"version_code": f"b2-draft-{uuid.uuid4().hex[:6]}", "name": "草稿版"},
            headers=auth_headers,
        )
        assert draft.status_code < 300, draft.text
        draft_id = draft.json()["data"]["id"]
        diff_draft = test_client.get(
            f"/tenant/projects/{pid}/baseline-lock/diff",
            params={"target_version_id": draft_id},
            headers=hdr_o,
        )
        assert diff_draft.status_code == 409, diff_draft.text
        assert "未发布或已归档" in diff_draft.json()["msg"]

        async def _count_relock_audits() -> int:
            async with async_db_session() as db:
                return int(
                    (
                        await db.scalar(
                            sa.select(sa.func.count(PlatIdentityAuditModel.id)).where(
                                PlatIdentityAuditModel.tenant_id == ent["id"],
                                PlatIdentityAuditModel.event_type == "project_baseline_relock",
                            )
                        )
                    )
                    or 0
                )

        before = asyncio.run(_count_relock_audits())
        # 未传 expected_lock_version、同版本重复 relock：幂等无新锁、无新审计
        same = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v1_id, "reason": "同版本幂等"},
            headers=hdr_o,
        )
        assert same.status_code == 200, same.text
        assert same.json()["data"]["changed"] is False
        assert asyncio.run(_count_relock_audits()) == before
        summary = test_client.get(f"/tenant/projects/{pid}/baseline-lock", headers=hdr_o).json()["data"]
        assert len(summary["history"]) == 1 and summary["active"]["lock_version"] == 1

        # 真实换锁写一条审计；再次同版本 relock 不追加
        v2_id = _publish_baseline(f"b2-v2-{uuid.uuid4().hex[:6]}")
        switched = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v2_id, "reason": "切换至v2"},
            headers=hdr_o,
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["data"]["changed"] is True
        assert asyncio.run(_count_relock_audits()) == before + 1

        again = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v2_id, "reason": "同版本幂等重发"},
            headers=hdr_o,
        )
        assert again.status_code == 200 and again.json()["data"]["changed"] is False
        assert asyncio.run(_count_relock_audits()) == before + 1

        # 显式 expected_lock_version 当前值且同版本：同样不得追加审计
        explicit_same = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v2_id, "expected_lock_version": 2, "reason": "显式同版本幂等"},
            headers=hdr_o,
        )
        assert explicit_same.status_code == 200 and explicit_same.json()["data"]["changed"] is False
        assert asyncio.run(_count_relock_audits()) == before + 1

        # 已归档目标版本同样给出“未发布或已归档”文案
        archived = test_client.post(f"/platform/node-library/versions/{v2_id}/archive", headers=auth_headers)
        assert archived.status_code == 200, archived.text
        diff_archived = test_client.get(
            f"/tenant/projects/{pid}/baseline-lock/diff",
            params={"target_version_id": v2_id},
            headers=hdr_o,
        )
        assert diff_archived.status_code == 409, diff_archived.text
        assert "未发布或已归档" in diff_archived.json()["msg"]
