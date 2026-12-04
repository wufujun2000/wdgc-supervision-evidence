"""B0 平台域开通租户 API 验收：契约验收第 7/8 组。

7. 创建+绑定管理员、分页、冻结/解冻；冻结后该租户用户会话立即失效（H-02）；
   停用用户拒绝＋会话清理；超管禁止绑定；(tenant_id,user_id) 唯一（ADR-001）。
8. 平台域 CRUD 无租户上下文正常工作；sys_* 原生行为不回归。
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock

import pytest
from conftest import _mock_redis, _mock_redis_store
from fastapi.testclient import TestClient

from app.core.security import decode_access_token


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/system/auth/login", data={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


_ROLE_ID_CACHE: dict[str, int] = {}


def _default_role_id(client: TestClient, auth_headers: dict) -> int:
    """复用种子「普通用户」角色（data_scope=1 仅本人）。

    无角色用户会被 Permission 兜底条件限制为「仅本人创建的数据」，
    连 current/info 的自查都不可见（原生数据权限语义，与租户无关）。
    """
    if "default" not in _ROLE_ID_CACHE:
        resp = client.get(
            "/system/role/list",
            params={"page_no": 1, "page_size": 100, "name": "普通用户"},
            headers=auth_headers,
        )
        assert resp.json()["success"] is True, resp.text
        items = resp.json()["data"]["items"]
        assert items, "种子角色「普通用户」缺失"
        _ROLE_ID_CACHE["default"] = items[0]["id"]
    return _ROLE_ID_CACHE["default"]


def _mk_user(client: TestClient, auth_headers: dict) -> tuple[int, str, str]:
    username = f"b0_{uuid.uuid4().hex[:8]}"
    password = "Abc123!x"
    resp = client.post(
        "/system/user/create",
        json={"username": username, "name": username, "password": password, "role_ids": [_default_role_id(client, auth_headers)]},
        headers=auth_headers,
    )
    assert resp.json()["success"] is True, resp.text
    return resp.json()["data"]["id"], username, password


def _provision(client: TestClient, auth_headers: dict, *, admin_user_id: int | None = None) -> dict:
    """ADR-001：开通必须首名成员＋Owner，未指定时新建一个 Owner 账号。"""
    payload: dict = {"name": f"企业-{uuid.uuid4().hex[:8]}"}
    if admin_user_id is None:
        admin_user_id, _, _ = _mk_user(client, auth_headers)
    payload["admin_user_id"] = admin_user_id
    resp = client.post("/platform/enterprise/create", json=payload, headers=auth_headers)
    assert resp.status_code < 300, resp.text
    assert resp.json()["success"] is True, resp.text
    return resp.json()["data"]


def _token(headers: dict[str, str]) -> str:
    return headers["Authorization"].removeprefix("Bearer ")


def _session_keys(token: str) -> list[str]:
    session_id = decode_access_token(token).sub
    return [f"user_session:{session_id}", f"access_token:{session_id}", f"refresh_token:{session_id}"]


def _snapshot(token: str) -> dict:
    session_id = decode_access_token(token).sub
    return json.loads(_mock_redis_store[f"user_session:{session_id}"])


@pytest.fixture
def redis_keys_compat(monkeypatch: pytest.MonkeyPatch):
    """conftest mock redis 的 keys 仅支持 bytes 模式；补齐 str 模式（真实 redis decode_responses=True 行为）。"""

    async def _keys(pattern=None):
        if pattern is None:
            return list(_mock_redis_store.keys())
        text = pattern.decode() if isinstance(pattern, bytes) else str(pattern)
        prefix = text.replace("*", "")
        return [key for key in _mock_redis_store if str(key).startswith(prefix)]

    monkeypatch.setattr(_mock_redis, "keys", AsyncMock(side_effect=_keys))


class TestProvisionLifecycle:
    def test_provision_bind_freeze_unfreeze(self, test_client: TestClient, auth_headers: dict, redis_keys_compat) -> None:
        uid, username, password = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid)
        eid = ent["id"]
        assert ent["status"] == 1
        assert ent["enterprise_code"].startswith("ENT-")

        # 首名成员自动成为唯一 Owner（ADR-001），携带用户账号信息
        bindings = test_client.get(f"/platform/enterprise/{eid}/members", headers=auth_headers).json()["data"]
        assert len(bindings) == 1
        assert bindings[0]["user_id"] == uid
        assert bindings[0]["is_owner"] is True
        assert bindings[0]["is_admin"] is False
        assert bindings[0]["username"] == username

        # 分页 + 名称搜索
        page = test_client.get(
            "/platform/enterprise/list",
            params={"page_no": 1, "page_size": 10, "name": ent["name"]},
            headers=auth_headers,
        ).json()["data"]
        assert page["total"] >= 1
        assert any(item["id"] == eid for item in page["items"])

        # 详情
        detail = test_client.get(f"/platform/enterprise/detail/{eid}", headers=auth_headers).json()["data"]
        assert detail["name"] == ent["name"]

        # 更新：status 不接受直改（只走 freeze/unfreeze）
        resp = test_client.put(f"/platform/enterprise/update/{eid}", json={"name": "改名企业", "status": 0}, headers=auth_headers)
        assert resp.json()["success"] is True, resp.text
        assert resp.json()["data"]["name"] == "改名企业"
        assert resp.json()["data"]["status"] == 1

        # 登录快照写入 tenant_id（经绑定解析）
        user_headers = _login(test_client, username, password)
        assert _snapshot(_token(user_headers))["tenant_id"] == eid
        # current/info 透传认证上下文的 tenant_id（完整模式＋轻量模式两个分支）
        info = test_client.get("/system/user/current/info", headers=user_headers).json()["data"]
        assert info["tenant_id"] == eid
        light = test_client.get("/system/user/current/info", params={"check_data_scope": "false"}, headers=user_headers).json()["data"]
        assert light["tenant_id"] == eid

        # 冻结：status=0，绑定用户会话三键立即清退，请求实时阻断（H-02）
        resp = test_client.post(f"/platform/enterprise/freeze/{eid}", headers=auth_headers)
        assert resp.json()["data"]["status"] == 0
        for key in _session_keys(_token(user_headers)):
            assert key not in _mock_redis_store, key
        assert test_client.get("/system/user/current/info", headers=user_headers).status_code == 401

        # 解冻：status=1，重新登录恢复
        resp = test_client.post(f"/platform/enterprise/unfreeze/{eid}", headers=auth_headers)
        assert resp.json()["data"]["status"] == 1
        renewed = _login(test_client, username, password)
        assert test_client.get("/system/user/current/info", headers=renewed).json()["data"]["tenant_id"] == eid

    def test_freeze_blocks_fresh_sessions(self, test_client: TestClient, auth_headers: dict, redis_keys_compat) -> None:
        """冻结后新登录的会话同样被 H-02 实时阻断并清退（登录流程本身不变）。"""
        uid, username, password = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid)
        assert test_client.post(f"/platform/enterprise/freeze/{ent['id']}", headers=auth_headers).json()["success"] is True

        headers = _login(test_client, username, password)  # 登录不校验企业状态（只加字段，不改登录流程）
        resp = test_client.get("/system/user/current/info", headers=headers)
        assert resp.status_code == 401
        assert "冻结" in resp.json()["msg"]
        for key in _session_keys(_token(headers)):
            assert key not in _mock_redis_store, key

    def test_disabled_user_rejected_and_session_purged(self, test_client: TestClient, auth_headers: dict, redis_keys_compat) -> None:
        uid, username, password = _mk_user(test_client, auth_headers)
        # M-12：现任 Owner 不可直接停用，H-02 用例改用非 Owner 成员
        owner_uid, _, _ = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=owner_uid)
        assert test_client.post(
            f"/platform/enterprise/{ent['id']}/members", json={"user_id": uid, "reason": "H-02 用例补绑"}, headers=auth_headers
        ).status_code < 300
        headers = _login(test_client, username, password)

        # 停用用户（sys_user 原生批量状态接口）
        resp = test_client.patch("/system/user/status/batch", json={"ids": [uid], "status": 1}, headers=auth_headers)
        assert resp.json()["success"] is True, resp.text

        resp = test_client.get("/system/user/current/info", headers=headers)
        assert resp.status_code == 401
        for key in _session_keys(_token(headers)):
            assert key not in _mock_redis_store, key
        blocked_login = test_client.post("/system/auth/login", data={"username": username, "password": password})
        assert blocked_login.status_code == 403
        assert "停用" in blocked_login.json()["msg"]

        # 重新启用后可再次登录（企业仍正常）
        assert test_client.patch("/system/user/status/batch", json={"ids": [uid], "status": 0}, headers=auth_headers).json()["success"] is True
        renewed = _login(test_client, username, password)
        assert test_client.get("/system/user/current/info", headers=renewed).status_code == 200
        assert _snapshot(_token(renewed))["tenant_id"] == ent["id"]


class TestBindingRules:
    def test_superadmin_cannot_bind(self, test_client: TestClient, auth_headers: dict) -> None:
        admin_id = test_client.get("/system/user/current/info", headers=auth_headers).json()["data"]["id"]
        name = f"超管绑定-{uuid.uuid4().hex[:8]}"
        resp = test_client.post("/platform/enterprise/create", json={"name": name, "admin_user_id": admin_id}, headers=auth_headers)
        assert resp.status_code == 403
        # 绑定失败整体回滚：企业不得落库
        page = test_client.get("/platform/enterprise/list", params={"name": name}, headers=auth_headers).json()["data"]
        assert page["total"] == 0

        ent = _provision(test_client, auth_headers)
        resp = test_client.post(
            f"/platform/enterprise/{ent['id']}/members", json={"user_id": admin_id, "reason": "超管绑定拦截"}, headers=auth_headers
        )
        assert resp.status_code == 403
        # 已有 Owner 不被影响，超管未进入成员列表
        members = test_client.get(f"/platform/enterprise/{ent['id']}/members", headers=auth_headers).json()["data"]
        assert len(members) == 1
        assert all(m["user_id"] != admin_id for m in members)

    def test_frozen_enterprise_rejects_binding(self, test_client: TestClient, auth_headers: dict) -> None:
        """评审 Major-1：冻结企业禁止绑定用户。"""
        uid, _, _ = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers)
        assert test_client.post(f"/platform/enterprise/freeze/{ent['id']}", headers=auth_headers).json()["data"]["status"] == 0
        resp = test_client.post(
            f"/platform/enterprise/{ent['id']}/members", json={"user_id": uid, "reason": "冻结绑定拦截"}, headers=auth_headers
        )
        assert resp.status_code == 403
        assert "冻结" in resp.json()["msg"]
        # 冻结绑定被拒绝，既有 Owner 成员不变
        assert len(test_client.get(f"/platform/enterprise/{ent['id']}/members", headers=auth_headers).json()["data"]) == 1

    def test_multi_tenant_membership_and_disable(self, test_client: TestClient, auth_headers: dict) -> None:
        """DEC-002：历史可跨多企业、在职仅限单企业；同租户重复绑定 409；停用释放后可再绑定。"""
        uid, username, password = _mk_user(test_client, auth_headers)
        ent1 = _provision(test_client, auth_headers, admin_user_id=uid)
        ent2 = _provision(test_client, auth_headers)

        # 在职单企业：已是 ent1 Owner 的账号绑定 ent2 → 409 稳定机器错误码；同租户重复绑定 409
        resp = test_client.post(
            f"/platform/enterprise/{ent2['id']}/members", json={"user_id": uid, "reason": "跨企业绑定"}, headers=auth_headers
        )
        assert resp.status_code == 409
        assert resp.json()["error_code"] == "SINGLE_ACTIVE_ENTERPRISE_CONFLICT"
        resp = test_client.post(
            f"/platform/enterprise/{ent1['id']}/members", json={"user_id": uid, "reason": "重复绑定"}, headers=auth_headers
        )
        assert resp.status_code == 409

        headers = _login(test_client, username, password)
        assert _snapshot(_token(headers))["tenant_id"] == ent1["id"]
        # X-Tenant-Id 仅作选择，服务端校验归属：本租户可访问，非成员租户 403
        assert test_client.get("/tenant/members/list", headers={**headers, "X-Tenant-Id": str(ent1["id"])}).status_code == 200
        assert test_client.get("/tenant/members/list", headers={**headers, "X-Tenant-Id": "999999"}).status_code == 403

        # 停用非 Owner 成员：status=1 且旧会话失效；不物理删除，历史成员记录保留
        uid2, username2, password2 = _mk_user(test_client, auth_headers)
        assert test_client.post(
            f"/platform/enterprise/{ent1['id']}/members", json={"user_id": uid2, "reason": "成员补绑"}, headers=auth_headers
        ).status_code < 300
        member2_headers = _login(test_client, username2, password2)
        member2_id = next(m for m in test_client.get(f"/platform/enterprise/{ent1['id']}/members", headers=auth_headers).json()["data"] if m["user_id"] == uid2)["id"]
        resp = test_client.post(
            f"/platform/enterprise/members/{member2_id}/disable",
            json={"reason": "离职停用释放", "confirm": True},
            headers=auth_headers,
        )
        assert resp.json()["success"] is True, resp.text
        target = next(m for m in test_client.get(f"/platform/enterprise/{ent1['id']}/members", headers=auth_headers).json()["data"] if m["id"] == member2_id)
        assert target["status"] == 1
        assert test_client.get("/system/user/current/info", headers=member2_headers).status_code == 401
        # 停用成员重新登录后无有效成员：租户接口 fail-closed 403
        renewed2 = _login(test_client, username2, password2)
        assert test_client.get("/tenant/members/list", headers=renewed2).status_code == 403
        # Owner 不受影响，仍默认 ent1；停用记录仍在，重复绑定同租户 409
        renewed_owner = _login(test_client, username, password)
        assert _snapshot(_token(renewed_owner))["tenant_id"] == ent1["id"]
        resp = test_client.post(
            f"/platform/enterprise/{ent1['id']}/members", json={"user_id": uid2, "reason": "重复绑定"}, headers=auth_headers
        )
        assert resp.status_code == 409
        # 停用释放后账号可加入其他企业（历史可跨多企业）
        resp = test_client.post(
            f"/platform/enterprise/{ent2['id']}/members", json={"user_id": uid2, "reason": "离职后新企业入职"}, headers=auth_headers
        )
        assert resp.status_code < 300, resp.text

    def test_non_superadmin_forbidden(self, test_client: TestClient, auth_headers: dict) -> None:
        _, username, password = _mk_user(test_client, auth_headers)
        headers = _login(test_client, username, password)
        ent = _provision(test_client, auth_headers)

        # m-01：合法 admin_account 载荷也必须先被超管门禁拒绝，企业与账号均不得落库。
        enterprise_name = f"越权合法企业-{uuid.uuid4().hex[:6]}"
        account_username = f"denied_{uuid.uuid4().hex[:8]}"
        denied = test_client.post(
            "/platform/enterprise/create",
            json={
                "name": enterprise_name,
                "admin_account": {"username": account_username, "name": "越权账号", "password": "Abc123!x"},
            },
            headers=headers,
        )
        assert denied.status_code == 403, denied.text
        enterprise_page = test_client.get(
            "/platform/enterprise/list", params={"name": enterprise_name, "page_no": 1, "page_size": 10}, headers=auth_headers
        ).json()["data"]
        assert enterprise_page["total"] == 0
        user_page = test_client.get(
            "/system/user/list", params={"username": account_username, "page_no": 1, "page_size": 10}, headers=auth_headers
        ).json()["data"]
        assert all(row["username"] != account_username for row in user_page["items"])

        # ADR-001：开通必须首名 Owner（schema 校验 422），越权账号同样被拦截
        assert test_client.post("/platform/enterprise/create", json={"name": "越权企业"}, headers=headers).status_code == 422
        assert test_client.get("/platform/enterprise/list", headers=headers).status_code == 403
        assert test_client.get(f"/platform/enterprise/detail/{ent['id']}", headers=headers).status_code == 403
        assert test_client.put(f"/platform/enterprise/update/{ent['id']}", json={"name": "越权改名"}, headers=headers).status_code == 403
        assert test_client.post(f"/platform/enterprise/freeze/{ent['id']}", headers=headers).status_code == 403
        assert test_client.post(f"/platform/enterprise/unfreeze/{ent['id']}", headers=headers).status_code == 403
        assert test_client.get(f"/platform/enterprise/{ent['id']}/members", headers=headers).status_code == 403
        assert test_client.post(
            f"/platform/enterprise/{ent['id']}/members", json={"user_id": 1, "reason": "越权补绑"}, headers=headers
        ).status_code == 403
        assert test_client.post(
            "/platform/enterprise/members/1/disable", json={"reason": "越权停用", "confirm": True}, headers=headers
        ).status_code == 403
        assert test_client.post(
            f"/platform/enterprise/{ent['id']}/owner/transfer",
            json={"target_member_id": 1, "reason": "越权移交", "confirm": True, "password": password},
            headers=headers,
        ).status_code == 403
        assert test_client.get(f"/platform/enterprise/{ent['id']}/owner-audit", headers=headers).status_code == 403

    def test_requires_auth(self, test_client: TestClient) -> None:
        assert test_client.get("/platform/enterprise/list").status_code == 401
        assert test_client.post("/platform/enterprise/create", json={"name": "匿名"}).status_code == 401


class TestPlatformDomainAndSysRegression:
    def test_platform_crud_without_tenant_context(self, test_client: TestClient, auth_headers: dict) -> None:
        """超管无租户绑定：上下文 tenant_id=None，平台域 CRUD 正常。"""
        info = test_client.get("/system/user/current/info", headers=auth_headers).json()["data"]
        assert info["tenant_id"] is None

        ent = _provision(test_client, auth_headers)
        credit_code = f"91{uuid.uuid4().hex[:16].upper()}"
        new_name = f"更新企业-{uuid.uuid4().hex[:6]}"
        resp = test_client.put(
            f"/platform/enterprise/update/{ent['id']}", json={"name": new_name, "credit_code": credit_code}, headers=auth_headers
        )
        assert resp.json()["data"]["credit_code"] == credit_code
        detail = test_client.get(f"/platform/enterprise/detail/{ent['id']}", headers=auth_headers).json()["data"]
        assert detail["name"] == new_name and detail["credit_code"] == credit_code
        page = test_client.get(
            "/platform/enterprise/list", params={"name": new_name, "page_no": 1, "page_size": 10}, headers=auth_headers
        ).json()["data"]
        assert any(row["id"] == ent["id"] and row["name"] == new_name for row in page["items"])

        # 唯一约束：重复信用代码拒绝
        other = _provision(test_client, auth_headers)
        resp = test_client.put(f"/platform/enterprise/update/{other['id']}", json={"credit_code": credit_code}, headers=auth_headers)
        assert resp.status_code == 409

        # 显式 enterprise_code 开通 + 重复编码拒绝（开通必填 Owner）
        uid, _, _ = _mk_user(test_client, auth_headers)
        code = f"ENT-{uuid.uuid4().hex[:8].upper()}"
        resp = test_client.post("/platform/enterprise/create", json={"name": "编码企业", "enterprise_code": code, "admin_user_id": uid}, headers=auth_headers)
        assert resp.status_code < 300
        assert resp.json()["data"]["enterprise_code"] == code
        resp = test_client.post("/platform/enterprise/create", json={"name": "编码重复", "enterprise_code": code, "admin_user_id": uid}, headers=auth_headers)
        assert resp.status_code == 409

    def test_sys_native_behavior_no_regression(self, test_client: TestClient, auth_headers: dict) -> None:
        """sys_* 原生行为不回归：用户分页/详情/当前信息正常。"""
        resp = test_client.get("/system/user/list", params={"page_no": 1, "page_size": 5}, headers=auth_headers)
        assert resp.json()["success"] is True, resp.text
        assert resp.json()["data"]["total"] >= 1

        uid, username, _ = _mk_user(test_client, auth_headers)
        detail = test_client.get(f"/system/user/detail/{uid}", headers=auth_headers).json()["data"]
        assert detail["username"] == username


class TestOneStepProvision:
    """B0.1 一步开通：同事务建管理员账号＋绑定，初始密码线下告知。"""

    def _create(self, test_client: TestClient, auth_headers: dict, account: dict, name: str | None = None):
        return test_client.post(
            "/platform/enterprise/create",
            json={"name": name or f"一步企业-{uuid.uuid4().hex[:8]}", "admin_account": account},
            headers=auth_headers,
        )

    def test_generated_password_returned_once_and_login(self, test_client: TestClient, auth_headers: dict) -> None:
        username = f"b0op_{uuid.uuid4().hex[:8]}"
        resp = self._create(test_client, auth_headers, {"username": username, "name": "企业管理员", "mobile": "13812345678"})
        assert resp.status_code < 300, resp.text
        data = resp.json()["data"]
        assert data["admin_username"] == username
        assert data["admin_user_id"] is not None
        initial_password = data["admin_initial_password"]
        assert initial_password, "未显式指定密码时必须返回一次自动生成密码"
        assert len(initial_password) >= 8

        bindings = test_client.get(f"/platform/enterprise/{data['id']}/members", headers=auth_headers).json()["data"]
        assert len(bindings) == 1
        assert bindings[0]["user_id"] == data["admin_user_id"]
        assert bindings[0]["is_owner"] is True
        assert bindings[0]["is_admin"] is False
        assert bindings[0]["username"] == username

        # 生成密码可直接登录（入库为哈希，PwdUtil 校验通过），会话自动带租户
        user_headers = _login(test_client, username, initial_password)
        assert _snapshot(_token(user_headers))["tenant_id"] == data["id"]
        info = test_client.get("/system/user/current/info", headers=user_headers).json()["data"]
        assert info["tenant_id"] == data["id"]
        assert info["is_superuser"] is False

    def test_supplied_password_never_echoed(self, test_client: TestClient, auth_headers: dict) -> None:
        username = f"b0op_{uuid.uuid4().hex[:8]}"
        resp = self._create(test_client, auth_headers, {"username": username, "name": "企业管理员", "password": "Abc123!x"})
        assert resp.status_code < 300, resp.text
        data = resp.json()["data"]
        assert data["admin_initial_password"] is None, "调用方自带密码绝不回显"
        assert data["admin_username"] == username
        user_headers = _login(test_client, username, "Abc123!x")
        assert _snapshot(_token(user_headers))["tenant_id"] == data["id"]

    def test_duplicate_username_rolls_back_enterprise(self, test_client: TestClient, auth_headers: dict) -> None:
        _, username, _ = _mk_user(test_client, auth_headers)
        ent_name = f"回滚企业-{uuid.uuid4().hex[:8]}"
        resp = self._create(test_client, auth_headers, {"username": username, "name": "重复账号"}, name=ent_name)
        assert resp.json()["success"] is False, resp.text
        # 整体回滚：企业行不落库
        page = test_client.get(
            "/platform/enterprise/list",
            params={"page_no": 1, "page_size": 10, "name": ent_name},
            headers=auth_headers,
        ).json()["data"]
        assert page["total"] == 0

    def test_admin_fields_mutually_exclusive(self, test_client: TestClient, auth_headers: dict) -> None:
        uid, _, _ = _mk_user(test_client, auth_headers)
        resp = test_client.post(
            "/platform/enterprise/create",
            json={"name": "互斥企业", "admin_user_id": uid, "admin_account": {"username": "b0op_both", "name": "互斥"}},
            headers=auth_headers,
        )
        assert resp.json()["success"] is False
        assert "互斥" in resp.text

    def test_admin_user_id_path_unchanged(self, test_client: TestClient, auth_headers: dict) -> None:
        uid, username, _ = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid)
        assert ent["admin_user_id"] == uid
        assert ent["admin_username"] == username
        assert ent["admin_initial_password"] is None


class TestProvisionLogRedaction:
    """操作日志脱敏：嵌套请求密码与一次性响应初始密码均不落明文。"""

    def test_redacts_nested_request_and_response(self) -> None:
        from app.core.router_class import _redact_sensitive

        body = {"name": "企业", "admin_account": {"username": "admin01", "password": "Secret1!"}}
        redacted = _redact_sensitive(body)
        assert redacted["admin_account"]["password"] == "******"
        assert redacted["admin_account"]["username"] == "admin01"
        assert body["admin_account"]["password"] == "Secret1!"  # 原对象不被改写

        response = {"data": {"admin_initial_password": "Generated1!", "admin_username": "admin01"}}
        redacted_resp = _redact_sensitive(response)
        assert redacted_resp["data"]["admin_initial_password"] == "******"
        assert redacted_resp["data"]["admin_username"] == "admin01"


class TestPlatformMenuSeed:
    """菜单双轨之种子轨：空库 init_db 后「平台管理/租户开通」可见且字段与页面契约一致。"""

    def test_platform_menu_seeded(self, test_client: TestClient, auth_headers: dict) -> None:
        resp = test_client.get("/system/menu/tree", headers=auth_headers)
        assert resp.json()["success"] is True, resp.text
        tree = resp.json()["data"]

        def find(nodes, route_name):
            for node in nodes:
                if node.get("route_name") == route_name:
                    return node
                found = find(node.get("children") or [], route_name)
                if found:
                    return found
            return None

        directory = find(tree, "Platform")
        menu = find(tree, "PlatformEnterprise")
        assert directory is not None and menu is not None
        assert directory["redirect"] == "/platform/enterprise"
        assert menu["parent_id"] == directory["id"]
        assert menu["component_path"] == "module_platform/enterprise/index"
        assert menu["permission"] == "module_platform:enterprise:query"
        button_perms = {c["permission"] for c in menu.get("children") or [] if c.get("type") == 3}
        assert button_perms == {f"module_platform:enterprise:{a}" for a in ("create", "detail", "update", "freeze", "unfreeze", "bind", "unbind", "transfer", "audit")}

