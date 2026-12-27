"""T-0009 专项回归测试：4ef4d93 §5 七项建议、.mp4 上传配置、relock 换锁与 T-0008 M-01~M-03/L-02。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_tenant_platform_api import _login, _mk_user, _provision

from app.common import error_codes
from app.common.enums import RET
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.core.dependencies import websocket_authenticate
from app.core.exceptions import CustomException
from app.core.security import decode_access_token
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.tenant.node_ext.schema import TenantNodeExtCreateSchema
from app.modules.tenant.node_ext.service import TenantNodeExtService
from evidence_contract import AttachTag, MediaEvidenceMeta

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_SCRIPT_PATH = REPO_ROOT / "scripts" / "seed_test_baseline_v09.py"


def _load_seed_module():
    spec = importlib.util.spec_from_file_location("seed_test_baseline_v09_under_test", SEED_SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["seed_test_baseline_v09_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def _mp_headers(headers: dict[str, str]) -> dict[str, str]:
    """将登录会话切换为小程序 channel=mp，供 require_mp_channel 保护的现场提交/销项接口使用。"""
    token = headers["Authorization"].removeprefix("Bearer ")
    session_id = decode_access_token(token).sub
    key = f"user_session:{session_id}"
    session = json.loads(_mock_redis_store[key])
    session["channel"] = "mp"
    _mock_redis_store[key] = json.dumps(session).encode()
    return headers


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


class TestT0009TechDebtAndRelock:
    def test_project_node_optimistic_lock_and_restrict_fk(self, test_client: TestClient, auth_headers: dict) -> None:
        """4ef4d93 #1 & #4：biz_project_node 条件乐观锁防并发重复提交/销项＋外键 RESTRICT。"""
        v1_id, node_map = _publish_baseline(
            f"t09-lock-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="基坑核验",
                ),
            ],
        )

        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)
        uid_sa, u_sa, p_sa = _mk_user(test_client, auth_headers)
        m_sa = test_client.post("/tenant/members", json={"user_id": uid_sa}, headers=hdr_o).json()["data"]
        prj = test_client.post("/tenant/projects", json={"name": "乐观锁测试项目", "status": 0}, headers=hdr_o).json()["data"]
        pid = prj["id"]
        test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": m_sa["id"], "role_code": "SA"}, headers=hdr_o
        )
        hdr_sa = _mp_headers(_login(test_client, u_sa, p_sa))

        # 确保锁定 v1_id
        test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v1_id, "reason": "锁定测试基线"},
            headers=hdr_o,
        )
        created = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_map["A-1-1"], "site_part": "1#基坑"},
            headers=hdr_sa,
        )
        assert created.status_code < 300, created.text
        nid = created.json()["data"]["id"]
        assert created.json()["data"]["lock_version"] == 0

        # 过时 expected_lock_version=99 触发 409，不改变状态且不写重复审计
        stale = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid}/submit",
            json={"has_defect": True, "submit_note": "过时版本", "expected_lock_version": 99},
            headers=hdr_sa,
        )
        assert stale.status_code == 409, stale.text

        # 正确 version=0 提交报隐患 → lock_version=1
        ok_sub = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid}/submit",
            json={"has_defect": True, "submit_note": "发现隐患", "expected_lock_version": 0},
            headers=hdr_sa,
        )
        assert ok_sub.status_code == 200, ok_sub.text
        assert ok_sub.json()["data"]["lock_version"] == 1

        # 过时 version=0 整改销项 → 409（须先补齐 4 项齐件，确保触发乐观锁而非缺件拦截）；version=1 → 成功升至 2
        from t0036_media_helpers import seed_rectify_close_media

        seed_rectify_close_media(nid)
        stale_rect = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid}/rectify-close",
            json={"rectify_note": "过时销项", "expected_lock_version": 0},
            headers=hdr_sa,
        )
        assert stale_rect.status_code == 409, stale_rect.text
        assert stale_rect.json().get("error_code") != error_codes.RECTIFY_EVIDENCE_INCOMPLETE
        ok_rect = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid}/rectify-close",
            json={"rectify_note": "整改完成", "expected_lock_version": 1},
            headers=hdr_sa,
        )
        assert ok_rect.status_code == 200, ok_rect.text
        assert ok_rect.json()["data"]["lock_version"] == 2

        # #4 外键 RESTRICT 检查：模型与数据库中均非 CASCADE
        from app.modules.tenant.project_node.model import BizProjectNodeModel, BizProjectNodeReviewModel

        node_fks = {fk.column.table.name: fk.ondelete for fk in BizProjectNodeModel.__table__.foreign_keys}
        review_fks = {fk.column.table.name: fk.ondelete for fk in BizProjectNodeReviewModel.__table__.foreign_keys}
        assert node_fks["biz_project"] == "RESTRICT"
        assert review_fks["biz_project"] == "RESTRICT"
        assert review_fks["biz_project_node"] == "RESTRICT"

    def test_frozen_enterprise_owner_disabled_blocks_unfreeze(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        """4ef4d93 #2：冻结企业期间若 Owner 账号被全站停用，直接解冻返回 409 ENTERPRISE_OWNER_MISSING。"""
        uid_o, _, _ = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
        eid = ent["id"]

        assert test_client.post(f"/platform/enterprise/freeze/{eid}", headers=auth_headers).status_code == 200
        # 冻结状态下平台允许全站停用 Owner 账号
        disable = test_client.post(
            f"/platform/user-admin/{uid_o}/status",
            json={"status": 1, "reason": "冻结后停用Owner核查"},
            headers=auth_headers,
        )
        assert disable.status_code == 200, disable.text

        unfreeze = test_client.post(f"/platform/enterprise/unfreeze/{eid}", headers=auth_headers)
        assert unfreeze.status_code == 409, unfreeze.text
        assert unfreeze.json().get("error_code") == error_codes.ENTERPRISE_OWNER_MISSING

    def test_b304_strict_timestamp_and_tag_validation(self) -> None:
        """4ef4d93 #3：B304 文件名毫秒必须与 B007 一致，且 B105/attach_tag 漏带文件名标识必须拒收。"""
        shot = datetime(2026, 12, 1, 2, 30, 0, 123000, tzinfo=UTC)  # Asia/Shanghai 20261201103000123
        base = {
            "B001": "PRJ-2026-A1B2C3D4",
            "B002": "01",
            "B003": "02",
            "B004": "A-1-10",
            "B005": "P",
            "B006": "photo",
            "B007": shot,
            "B008": "EMP-A1B2C3D4",
            "B009": "A.0.6",
            "B010": "基坑风险",
            "B011": "123e4567-e89b-42d3-a456-426614174000",
            "B301": "a" * 64,
            "B302": shot,
            "B303": "EMP-B2C3D4E5",
            "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/photo/PRJ-2026-A1B2C3D4_01_02_A-1-10_P_20261201103000123-01_QZ.JPG",
            "B105": "QZ",
        }
        # 合法带防撞序号 -01 与 _QZ 后缀通过
        meta = MediaEvidenceMeta(**base)
        assert meta.rectify_flag == "QZ"

        # 1. 同日但毫秒不一致 → 拒收
        with pytest.raises(ValidationError, match="B007 本地毫秒时间"):
            MediaEvidenceMeta(
                **{
                    **base,
                    "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/photo/PRJ-2026-A1B2C3D4_01_02_A-1-10_P_20261201103000999_QZ.JPG",
                }
            )

        # 2. B105="QZ" 但文件名漏带 _QZ → 拒收
        with pytest.raises(ValidationError, match="B105"):
            MediaEvidenceMeta(
                **{
                    **base,
                    "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/photo/PRJ-2026-A1B2C3D4_01_02_A-1-10_P_20261201103000123.JPG",
                }
            )

        # 3. attach_tag="YJ" 但文件名漏带 _YJ → 拒收
        with pytest.raises(ValidationError, match="attach_tag"):
            MediaEvidenceMeta(
                **{
                    **base,
                    "B105": None,
                    "attach_tag": AttachTag.EMERGENCY,
                    "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/photo/PRJ-2026-A1B2C3D4_01_02_A-1-10_P_20261201103000123.JPG",
                }
            )

    def test_4ef4d93_low_priority_auth_and_ext_soft_delete_tests(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        """4ef4d93 #5：refresh_token 停用返 401 USER_DISABLED、WS 拦 pwd_must_change、改密 5 错锁、扩展节点软删同名 409。"""
        # 1. refresh_token 遇到停用账号返 401 USER_DISABLED 并清退会话
        uid, uname, pwd = _mk_user(test_client, auth_headers)
        login_res = test_client.post("/system/auth/login", data={"username": uname, "password": pwd}).json()["data"]
        refresh_tok = login_res["refresh_token"]
        from app.core.security import decode_access_token

        sid = decode_access_token(login_res["access_token"]).sub

        async def _disable_in_db() -> None:
            async with async_db_session() as db:
                await db.execute(sa.text("UPDATE sys_user SET status = 1 WHERE id = :uid"), {"uid": uid})
                await db.commit()

        asyncio.run(_disable_in_db())
        ref_resp = test_client.post("/system/auth/token/refresh", json=refresh_tok)
        assert ref_resp.status_code == 401, ref_resp.text
        assert ref_resp.json().get("error_code") == error_codes.USER_DISABLED
        assert f"refresh_token:{sid}".encode() not in _mock_redis_store
        assert f"access_token:{sid}".encode() not in _mock_redis_store

        # 2. websocket_authenticate 拦截 pwd_must_change=True
        uid_ws, u_ws, _ = _mk_user(test_client, auth_headers)
        rst = test_client.post(
            f"/platform/user-admin/{uid_ws}/password-reset",
            json={"reason": "WS强改密测试", "confirm": True},
            headers=auth_headers,
        )
        assert rst.status_code == 200
        temp_pwd = rst.json()["data"]["new_password"]
        ws_tok = test_client.post("/system/auth/login", data={"username": u_ws, "password": temp_pwd}).json()["data"]["access_token"]

        class _FakeWS:
            def __init__(self, tok: str) -> None:
                self.query_params = {"token": tok}
                self.headers: dict[str, str] = {}
                self.url = SimpleNamespace(path="/api/v1/ai/chat/ws")
                self.app = test_client.app

        with pytest.raises(CustomException) as exc_ws:
            asyncio.run(websocket_authenticate(_FakeWS(ws_tok)))  # type: ignore[arg-type]
        assert exc_ws.value.code == RET.FORBIDDEN.code
        assert exc_ws.value.error_code == error_codes.PASSWORD_MUST_CHANGE

        # 3. change_password 5 错锁定
        uid_cp, u_cp, p_cp = _mk_user(test_client, auth_headers)
        hdr_cp = _login(test_client, u_cp, p_cp)
        for _ in range(5):
            r = test_client.put(
                "/system/user/password/change",
                json={"old_password": "WrongOldPassword1!", "new_password": "NewPassword99!"},
                headers=hdr_cp,
            )
            assert r.status_code != 200
        locked = test_client.put(
            "/system/user/password/change",
            json={"old_password": p_cp, "new_password": "NewPassword99!"},
            headers=hdr_cp,
        )
        assert locked.status_code == 429, locked.text

        # 4. 租户扩展节点软删同名重建返 409
        uid_o, _, _ = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
        v_id, _ = _publish_baseline(
            f"ext-sd-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="基坑",
                )
            ],
        )

        async def _ext_soft_delete() -> None:
            async with async_db_session() as db:
                svc = TenantNodeExtService(db)
                ext = await svc.create_extension(
                    ent["id"],
                    TenantNodeExtCreateSchema(
                        node_code="A-4-E9",
                        stage_code="02",
                        capture_mode="P",
                        min_duty_role="SA",
                        process_name="软删扩展",
                    ),
                    base_version_id=v_id,
                )
                await db.execute(
                    sa.text("UPDATE biz_tenant_node_ext SET is_deleted = TRUE WHERE id = :eid"),
                    {"eid": ext.id},
                )
                await db.commit()
                with pytest.raises(CustomException) as exc_ext:
                    await svc.create_extension(
                        ent["id"],
                        TenantNodeExtCreateSchema(
                            node_code="A-4-E9",
                            stage_code="02",
                            capture_mode="P",
                            min_duty_role="SA",
                            process_name="重名扩展",
                        ),
                        base_version_id=v_id,
                    )
                assert exc_ext.value.code == RET.DATAEXIST.code

        asyncio.run(_ext_soft_delete())

    def test_relock_api_and_auto_lock_on_project_create(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        """DEC-005 §五：建项自动锁最新已发布基线＋relock 接口＋差异对比＋存量快照不变＋权限/状态门禁。"""
        v1_id, v1_nodes = _publish_baseline(
            f"relock-v1-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="V1基坑核验",
                ),
            ],
        )
        v2_id, v2_nodes = _publish_baseline(
            f"relock-v2-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SP",
                    process_name="V2基坑升级核验",
                ),
                StandardNodeRowSchema(
                    node_code="A-2-1",
                    volume=2,
                    seq=1,
                    category_code="02",
                    stage_code="02",
                    capture_mode="V",
                    min_duty_role="SA",
                    process_name="V2新增模板支撑",
                ),
            ],
        )

        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)
        uid_sz, u_sz, p_sz = _mk_user(test_client, auth_headers)
        m_sz = test_client.post("/tenant/members", json={"user_id": uid_sz}, headers=hdr_o).json()["data"]

        # 新建项目：自动锁定当前最新已发布版本 v2_id
        prj = test_client.post("/tenant/projects", json={"name": "换锁项目", "status": 0}, headers=hdr_o).json()["data"]
        pid = prj["id"]
        test_client.post(
            f"/tenant/projects/{pid}/members", json={"member_id": m_sz["id"], "role_code": "SZ"}, headers=hdr_o
        )
        hdr_sz = _login(test_client, u_sz, p_sz)

        summary1 = test_client.get(f"/tenant/projects/{pid}/baseline-lock", headers=hdr_o).json()["data"]
        assert summary1["active"]["baseline_version_id"] == v2_id
        assert summary1["active"]["lock_version"] == 1

        # 先把项目切换至 v1_id（模拟老项目锁定 v1），并在 v1 下选加 A-1-1
        relock_to_v1 = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v1_id, "expected_lock_version": 1, "reason": "初始对齐v1基线"},
            headers=hdr_o,
        )
        assert relock_to_v1.status_code == 200, relock_to_v1.text
        assert relock_to_v1.json()["data"]["lock"]["lock_version"] == 2

        old_node = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": v1_nodes["A-1-1"], "site_part": "1#基坑"},
            headers=hdr_sz,
        ).json()["data"]
        assert old_node["baseline_version_id"] == v1_id
        assert old_node["min_duty_role"] == "SA"
        assert old_node["process_name"] == "V1基坑核验"

        # 差异对比：v1 -> v2（新增 A-2-1，变更 A-1-1 且影响既有节点 A-1-1）
        diff = test_client.get(
            f"/tenant/projects/{pid}/baseline-lock/diff",
            params={"target_version_id": v2_id},
            headers=hdr_sz,
        ).json()["data"]
        assert [n["node_code"] for n in diff["added_nodes"]] == ["A-2-1"]
        assert [n["node_code"] for n in diff["changed_nodes"]] == ["A-1-1"]
        assert diff["affected_existing_node_codes"] == ["A-1-1"]

        # 无 project_manage 权限的 SZ 尝试换锁 → 403
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/baseline-lock/relock",
                json={"baseline_version_id": v2_id, "reason": "越权换锁"},
                headers=hdr_sz,
            ).status_code
            == 403
        )

        # 过时 expected_lock_version → 409
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/baseline-lock/relock",
                json={"baseline_version_id": v2_id, "expected_lock_version": 1, "reason": "过时版本号"},
                headers=hdr_o,
            ).status_code
            == 409
        )

        # Owner 执行换锁至 v2_id
        relock_to_v2 = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v2_id, "expected_lock_version": 2, "reason": "升级采用最新标准基线"},
            headers=hdr_o,
        )
        assert relock_to_v2.status_code == 200, relock_to_v2.text
        rl_data = relock_to_v2.json()["data"]
        assert rl_data["changed"] is True
        assert rl_data["previous_baseline_version_id"] == v1_id
        assert rl_data["lock"]["lock_version"] == 3
        assert rl_data["existing_node_count"] == 1

        # 核验存量旧节点快照未被改写，新选加节点绑定 v2_id
        new_node = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": v2_nodes["A-2-1"], "site_part": "2#模板"},
            headers=hdr_sz,
        ).json()["data"]
        assert new_node["baseline_version_id"] == v2_id

        nodes_now = {
            row["id"]: row for row in test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_sz).json()["data"]
        }
        assert nodes_now[old_node["id"]]["baseline_version_id"] == v1_id
        assert nodes_now[old_node["id"]]["min_duty_role"] == "SA"
        assert nodes_now[old_node["id"]]["process_name"] == "V1基坑核验"

        # 项目已停工后禁止换锁（409 PROJECT_WRITE_FORBIDDEN_IN_STATUS）
        assert test_client.post(f"/tenant/projects/{pid}/status", json={"status": 1}, headers=hdr_o).status_code == 200
        stopped_relock = test_client.post(
            f"/tenant/projects/{pid}/baseline-lock/relock",
            json={"baseline_version_id": v1_id, "reason": "停工后换锁应拒"},
            headers=hdr_o,
        )
        assert stopped_relock.status_code == 409
        assert stopped_relock.json().get("error_code") == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS

    def test_m01_bidirectional_domain_isolation(self, test_client: TestClient, auth_headers: dict) -> None:
        """7d1261e M-01：双向域隔离——禁止给在任租户成员分配平台角色，且拦截租户账号访问平台节点库。"""
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, u_o, p_o)

        uid_m, u_m, p_m = _mk_user(test_client, auth_headers)
        test_client.post("/tenant/members", json={"user_id": uid_m}, headers=hdr_o)

        # 查找 SYSADMIN 或含 module_platform:node_library:query 菜单的角色
        tree = test_client.get("/system/menu/tree", headers=auth_headers).json()["data"]
        q_ids: list[int] = []

        def _walk(items: list[dict]) -> None:
            for it in items:
                if it.get("permission") == "module_platform:node_library:query":
                    q_ids.append(int(it["id"]))
                _walk(it.get("children") or [])

        _walk(tree)
        assert q_ids
        plat_role = test_client.post(
            "/system/role/create",
            json={"name": f"平台节点读-{uuid.uuid4().hex[:6]}", "code": f"PL_Q_{uuid.uuid4().hex[:6]}"},
            headers=auth_headers,
        ).json()["data"]
        test_client.put(
            "/system/role/permission",
            json={"role_ids": [plat_role["id"]], "menu_ids": q_ids, "data_scope": 3},
            headers=auth_headers,
        )

        # 反向路径：给在任租户成员分配含 module_platform:* 角色被拒 403
        assign_plat = test_client.put(
            f"/system/user/update/{uid_m}",
            json={"role_ids": [plat_role["id"]]},
            headers=auth_headers,
        )
        assert assign_plat.status_code == 403, assign_plat.text
        assert assign_plat.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

        # 租户成员直接调用 /platform/node-library/versions 被领域依赖拦截 403
        hdr_m = _login(test_client, u_m, p_m)
        r_nl = test_client.get("/platform/node-library/versions", headers=hdr_m)
        assert r_nl.status_code == 403
        assert r_nl.json().get("error_code") == error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN

    def test_m02_l02_seed_script_and_keyword_escape(
        self, test_client: TestClient, auth_headers: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """7d1261e M-02 & L-02：seed 脚本锁定 ENVIRONMENT、软删同名拦截、真实角色分布及 keyword % 转义。"""
        seed_mod = _load_seed_module()

        # L-02：软删同名版本阻断 + 真实角色分布汇总
        engine = sa.create_engine(f"sqlite:///{tmp_path}/seed_l02.db")
        try:
            MappedBase.metadata.create_all(
                engine,
                tables=[PlatNodeBaselineVersionModel.__table__, PlatStandardNodeModel.__table__],
            )
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "INSERT INTO plat_node_baseline_version"
                        " (uuid, version_code, name, status, node_count, v_count, p_count, is_deleted, created_time, updated_time)"
                        " VALUES ('u-del', 'v0.9-test-del', '已软删', 1, 0, 0, 0, TRUE, '2026-12-01', '2026-12-01')"
                    )
                )
            rows = seed_mod.load_validated_rows(seed_mod.DEFAULT_JSON_PATH)
            with pytest.raises(seed_mod.SeedError, match="软删"):
                seed_mod.seed_test_baseline_sync(
                    engine, rows, version_code="v0.9-test-del", expected_database=None
                )

            created = seed_mod.seed_test_baseline_sync(
                engine, rows, version_code="v0.9-test-mix", expected_database=None
            )
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "UPDATE plat_standard_node SET min_duty_role = 'SP'"
                        " WHERE version_id = :vid AND node_code = 'A-1-1'"
                    ),
                    {"vid": created["version_id"]},
                )
            again = seed_mod.seed_test_baseline_sync(
                engine, rows, version_code="v0.9-test-mix", expected_database=None
            )
            assert again["status"] == "already_exists"
            assert again["min_duty_role"] == "mixed"
            assert again["duty_role_distribution"] == {"SA": 214, "SP": 1}
        finally:
            engine.dispose()

        # M-02：即使 shell 中 ENVIRONMENT=prod，调用 --env dev --execute 在 _load_backend 前强制覆盖为 dev
        monkeypatch.setenv("ENVIRONMENT", "prod")
        seen_envs: list[str | None] = []

        def _fake_load_backend():
            import os

            seen_envs.append(os.environ.get("ENVIRONMENT"))
            return SimpleNamespace(DATABASE_NAME="wdgc_supervision", DATABASE_TYPE="mysql"), None

        monkeypatch.setattr(seed_mod.inv, "_load_backend", _fake_load_backend)
        rc = seed_mod.main(["--env", "dev", "--execute", "--confirm", "wdgc_supervision_test"])
        assert rc == 2  # 因 fake DATABASE_NAME != wdgc_supervision_test fail-closed 退出
        assert seen_envs == ["dev"]

        # L-02：keyword="%" 转义不得通配匹配全部标准节点
        vid, _ = _publish_baseline(
            f"kw-esc-{uuid.uuid4().hex[:6]}",
            [
                StandardNodeRowSchema(
                    node_code="A-1-1",
                    volume=1,
                    seq=1,
                    category_code="01",
                    stage_code="01",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="不含百分号工序",
                ),
            ],
        )
        res_pct = test_client.get(
            f"/platform/node-library/versions/{vid}/nodes",
            params={"keyword": "%"},
            headers=auth_headers,
        )
        assert res_pct.status_code == 200
        assert res_pct.json()["data"] == []

    def test_upload_settings_mp4_unlocked(self) -> None:
        """验证 setting.py 与 nginx/mp-app 对齐放开 .mp4 与 50MB。"""
        assert ".mp4" in settings.ALLOWED_EXTENSIONS
        assert ".pdf" in settings.ALLOWED_EXTENSIONS
        assert settings.MAX_FILE_SIZE == 50 * 1024 * 1024
        assert settings.EVIDENCE_VIDEO_MAX_SIZE == 50 * 1024 * 1024
