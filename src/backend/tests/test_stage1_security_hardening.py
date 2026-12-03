"""阶段一安全封窗加固（S-01~S-05）与租户权限/逻辑修复（B-01~B-05）回归测试集。"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_tenant_platform_api import _login, _mk_user, _provision, _token

from app.common import error_codes
from app.core.base_schema import JWTPayloadSchema
from app.core.database import async_db_session
from app.core.security import create_access_token
from app.modules.system.log.model import OperationLogModel
from app.modules.system.user.model import UserRolesModel
from app.modules.system.user.schema import UserUpdateSchema

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]


def _grant_role(client: TestClient, auth_headers: dict, user_id: int, role_code: str) -> int:
    """读取种子角色或测试用角色 ID 并绑定。"""

    async def _do() -> int:
        from app.modules.system.role.model import RoleModel

        async with async_db_session() as db:
            role = (
                await db.execute(select(RoleModel).where(RoleModel.code == role_code, RoleModel.is_deleted.is_(False)))
            ).scalar_one_or_none()
            if role is None:
                role = RoleModel(name=role_code, code=role_code, status=0, data_scope=4)
                db.add(role)
                await db.flush()
            existing = (
                await db.execute(
                    select(UserRolesModel).where(UserRolesModel.user_id == user_id, UserRolesModel.role_id == role.id)
                )
            ).scalar_one_or_none()
            if existing is None:
                db.add(UserRolesModel(user_id=user_id, role_id=role.id))
            await db.commit()
            return role.id

    return asyncio.run(_do())


class TestStage1SecurityHardening:
    def test_s01_user_update_no_password_field_and_superuser_protected(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        assert "password" not in UserUpdateSchema.model_fields
        # 非超管（即便是 SYSTEM_ADMIN / 普通编辑）禁止修改/停用 superadmin
        uid, uname, pwd = _mk_user(test_client, auth_headers)
        hdr = _login(test_client, uname, pwd)
        # 取 admin ID
        me_admin = test_client.get("/system/user/current/info", headers=auth_headers).json()["data"]
        resp = test_client.put(
            f"/system/user/update/{me_admin['id']}",
            json={"name": "篡改超管", "status": "1"},
            headers=hdr,
        )
        assert resp.status_code in (401, 403), resp.text

    def test_s01_lockout_keyed_by_user_id_survives_username_rename(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid, uname, _pwd = _mk_user(test_client, auth_headers)
        for _ in range(5):
            r = test_client.post("/system/auth/login", data={"username": uname, "password": "WrongPassword99!"})
            assert r.status_code in (400, 401, 403, 429)
        new_uname = f"renamed_{uuid.uuid4().hex[:8]}"
        upd = test_client.put(f"/system/user/update/{uid}", json={"username": new_uname}, headers=auth_headers)
        assert upd.status_code == 200, upd.text
        locked = test_client.post("/system/auth/login", data={"username": new_uname, "password": "Abc123!x"})
        assert locked.status_code == 429 or (locked.json().get("error_code") == error_codes.PASSWORD_ATTEMPTS_LOCKED)

    def test_s02_s03_disabled_legacy_endpoints_and_wx_qrcode_auth(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid, _, _ = _mk_user(test_client, auth_headers)
        # S-02 旧通用重置密码接口已停用
        r_reset = test_client.put(
            f"/system/user/password/reset/{uid}",
            json={"password": "NewPlaintext123!"},
            headers=auth_headers,
        )
        assert r_reset.status_code in (403, 404, 410), r_reset.text

        # S-03 公网注册与 OAuth 已停用；wx-qrcode/generate 匿名被拒
        r_reg = test_client.post(
            "/system/user/register",
            json={"username": f"pub_{uuid.uuid4().hex[:6]}", "name": "x", "password": "Abc123!x"},
        )
        assert r_reg.status_code in (403, 404, 410), r_reg.text
        r_oauth = test_client.get("/system/auth/oauth/github/login", follow_redirects=False)
        assert r_oauth.status_code in (403, 404, 410), r_oauth.text
        r_qr = test_client.post("/system/auth/wx-qrcode/generate", json={"scene": "p=1"})
        assert r_qr.status_code in (401, 403), r_qr.text

    def test_s04_syslog_redacts_refresh_and_logout_jwt(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        _, uname, pwd = _mk_user(test_client, auth_headers)
        login_res = test_client.post("/system/auth/login", data={"username": uname, "password": pwd}).json()["data"]
        refresh_tok = login_res["refresh_token"]
        access_tok = login_res["access_token"]

        ref = test_client.post("/system/auth/token/refresh", json=refresh_tok)
        assert ref.status_code == 200, ref.text
        new_access = ref.json()["data"]["access_token"]
        out = test_client.post(
            "/system/auth/logout",
            json=new_access,
            headers={"Authorization": f"Bearer {new_access}"},
        )
        assert out.status_code == 200, out.text

        async def _check_logs() -> None:
            async with async_db_session() as db:
                logs = (
                    await db.execute(
                        select(OperationLogModel)
                        .where(OperationLogModel.request_path.in_(["/system/auth/token/refresh", "/system/auth/logout"]))
                        .order_by(OperationLogModel.id.desc())
                        .limit(10)
                    )
                ).scalars().all()
                assert logs
                for row in logs:
                    payload = (row.request_payload or "") + (row.response_json or "")
                    assert refresh_tok[:20] not in payload
                    assert access_tok[:20] not in payload
                    assert new_access[:20] not in payload

        asyncio.run(_check_logs())

    def test_s05_access_token_redis_validation_logout_idor_and_client_binding(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_a, ua, pa = _mk_user(test_client, auth_headers)
        uid_b, ub, pb = _mk_user(test_client, auth_headers)
        hdr_a = _login(test_client, ua, pa)
        tok_a = _token(hdr_a)
        hdr_b = _login(test_client, ub, pb)
        tok_b = _token(hdr_b)

        # 伪造端型传 mp 到 PC 登录口：服务端仍按 pc（7天）签发而非 30 天 mp
        pc_spoof = test_client.post("/system/auth/login", data={"username": ua, "password": pa, "login_type": "mp"})
        assert pc_spoof.status_code == 200
        spoof_sid = pc_spoof.json()["data"]["access_token"]
        from app.core.security import decode_access_token

        sid = decode_access_token(spoof_sid).sub
        sess = json.loads(_mock_redis_store[f"user_session:{sid}"])
        assert sess["client"] == "pc"

        # logout IDOR：A 用 B 的 token 当 body 登出不能成功踢掉 B
        idor = test_client.post("/system/auth/logout", json=tok_b, headers=hdr_a)
        assert idor.status_code in (401, 403)
        assert test_client.get("/system/user/current/info", headers=hdr_b).status_code == 200

        # ACCESS_TOKEN Redis 校验：若 ACCESS_TOKEN 键被篡改，原 access token 失效 401
        sid_a = decode_access_token(tok_a).sub
        _mock_redis_store[f"access_token:{sid_a}"] = b"other-token-rotated"
        assert test_client.get("/system/user/current/info", headers=hdr_a).status_code == 401

        # 过期 Access Token 只要 session 与 Redis access_token 键仍在，仍允许正常 logout 清退
        sid_b = decode_access_token(tok_b).sub
        expired_tok_b = create_access_token(
            JWTPayloadSchema(
                sub=sid_b,
                is_refresh=False,
                exp=datetime.now(UTC) - timedelta(minutes=5),
            )
        )
        _mock_redis_store[f"access_token:{sid_b}"] = expired_tok_b.encode()
        out_expired = test_client.post(
            "/system/auth/logout",
            json=expired_tok_b,
            headers={"Authorization": f"Bearer {expired_tok_b}"},
        )
        assert out_expired.status_code == 200, out_expired.text

    def test_b01_b02_b03_b04_tenant_boundaries_and_soft_delete_release(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        # 开通 A、B 两家企业
        uid_oa, oa, pa = _mk_user(test_client, auth_headers)
        ent_a = _provision(test_client, auth_headers, admin_user_id=uid_oa)
        eid_a = ent_a["id"]
        hdr_oa = _login(test_client, oa, pa)

        uid_ob, ob, pb = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_ob)
        hdr_ob = _login(test_client, ob, pb)

        # 新建 SA 成员入 A 并开项目（Owner 自身不在项目中任职）
        uid_sa, u_sa, p_sa = _mk_user(test_client, auth_headers)
        m_sa = test_client.post("/tenant/members", json={"user_id": uid_sa}, headers=hdr_oa).json()["data"]
        prj1 = test_client.post("/tenant/projects", json={"name": "P1"}, headers=hdr_oa).json()["data"]
        prj2 = test_client.post("/tenant/projects", json={"name": "P2"}, headers=hdr_oa).json()["data"]
        test_client.post(
            f"/tenant/projects/{prj1['id']}/members",
            json={"member_id": m_sa["id"], "role_code": "SA"},
            headers=hdr_oa,
        )

        # B-01：SA 不能拉全企业成员名单（403），且项目列表只看到本人任职的 prj1
        hdr_sa = _login(test_client, u_sa, p_sa)
        assert test_client.get("/tenant/members/list", headers=hdr_sa).status_code == 403
        sa_projects = test_client.get("/tenant/projects/list", headers=hdr_sa).json()["data"]
        assert [p["id"] for p in sa_projects] == [prj1["id"]]
        assert prj2["id"] not in {p["id"] for p in sa_projects}
        # B-01：未在 prj1 任职的 Owner 打开项目成员列表（P-TEN-05）放行 200
        assert test_client.get(f"/tenant/projects/{prj1['id']}/members", headers=hdr_oa).status_code == 200

        # B-02：SA 从 A 离职并加入 B 后，冻结 A 不得误踢 SA 在 B 的活跃会话
        assert test_client.post(f"/tenant/members/{m_sa['id']}/disable", headers=hdr_oa).status_code == 200
        assert test_client.post("/tenant/members", json={"user_id": uid_sa}, headers=hdr_ob).status_code < 300
        hdr_sa_in_b = _login(test_client, u_sa, p_sa)
        assert test_client.post(f"/platform/enterprise/freeze/{eid_a}", headers=auth_headers).status_code == 200
        assert test_client.get("/system/user/current/info", headers=hdr_sa_in_b).status_code == 200

        # B-03：低权管理员（仅 tenant_admin_manage）不可撤销高权管理员（EX-02）
        uid_hi, _, _ = _mk_user(test_client, auth_headers)
        uid_lo, u_lo, p_lo = _mk_user(test_client, auth_headers)
        m_hi = test_client.post("/tenant/members", json={"user_id": uid_hi}, headers=hdr_ob).json()["data"]
        m_lo = test_client.post("/tenant/members", json={"user_id": uid_lo}, headers=hdr_ob).json()["data"]
        test_client.post(
            "/tenant/admins",
            json={"member_id": m_hi["id"], "permissions": ["tenant_admin_manage", "project_manage"]},
            headers=hdr_ob,
        )
        test_client.post(
            "/tenant/admins",
            json={"member_id": m_lo["id"], "permissions": ["tenant_admin_manage"]},
            headers=hdr_ob,
        )
        hdr_lo = _login(test_client, u_lo, p_lo)
        r_revoke = test_client.delete(f"/tenant/admins/{m_hi['id']}", headers=hdr_lo)
        assert r_revoke.status_code == 403
        assert r_revoke.json().get("error_code") == error_codes.ADMIN_SCOPE_EXCEEDED

        # B-04：非超管 SYSADMIN 平台角色禁止加入任何企业成员
        uid_sys, _, _ = _mk_user(test_client, auth_headers)
        _grant_role(test_client, auth_headers, uid_sys, "SYSADMIN")
        r_bind_sys = test_client.post("/tenant/members", json={"user_id": uid_sys}, headers=hdr_ob)
        assert r_bind_sys.status_code == 403
        assert r_bind_sys.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

        # B-04：软删用户释放手机号与用户名占用
        mob = f"138{uuid.uuid4().hex[:8]}"
        # 确保纯数字 11 位
        mob = "138" + str(int(uuid.uuid4().hex[:8], 16)).zfill(10)[:8]
        uname_rel = f"sd_{uuid.uuid4().hex[:8]}"
        from app.core.security import decode_access_token as _dec  # noqa: F401

        create_sd = test_client.post(
            "/system/user/create",
            json={"username": uname_rel, "name": "软删释放", "mobile": mob, "password": "Abc123!x", "role_ids": []},
            headers=auth_headers,
        )
        assert create_sd.status_code == 200, create_sd.text
        sd_id = create_sd.json()["data"]["id"]
        assert test_client.request("DELETE", "/system/user/delete", json=[sd_id], headers=auth_headers).status_code == 200
        recreate = test_client.post(
            "/system/user/create",
            json={"username": uname_rel, "name": "重用", "mobile": mob, "password": "Abc123!x", "role_ids": []},
            headers=auth_headers,
        )
        assert recreate.status_code == 200, recreate.text
