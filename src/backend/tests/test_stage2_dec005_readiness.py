"""阶段二 DEC-005 结构就绪与接口闭环回归测试集（D-01 + D-02 + 单头 Alembic 升降级）。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import uuid
from pathlib import Path

import sqlalchemy as sa
from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from test_tenant_platform_api import _login, _mk_user, _provision, _token

from app.common import error_codes
from app.core.base_model import MappedBase
from app.core.database import async_db_session
from app.core.security import decode_access_token
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.system.auth.model import SysUserWxBindingModel
from app.modules.tenant.node_ext.schema import TenantNodeExtCreateSchema
from app.modules.tenant.node_ext.service import ProjectBaselineLockService, TenantNodeExtService

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

REPO_ROOT = Path(__file__).resolve().parents[3]
D0_MIG_PATH = REPO_ROOT / "src" / "backend" / "app" / "alembic" / "versions" / "2026_12_03_1500_e1f2a3b4c5d6.py"


def _mobile() -> str:
    return "139" + str(int(uuid.uuid4().hex[:8], 16)).zfill(10)[:8]


def _mp_headers(headers: dict[str, str]) -> dict[str, str]:
    """将登录会话切换为小程序 channel=mp，供 require_mp_channel 保护的现场提交/销项接口使用。"""
    session_id = decode_access_token(_token(headers)).sub
    key = f"user_session:{session_id}"
    session = json.loads(_mock_redis_store[key])
    session["channel"] = "mp"
    _mock_redis_store[key] = json.dumps(session).encode()
    return headers



class TestStage2Dec005D01:
    def test_emp_no_auto_immutable_and_mobile_only_provision(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        # 仅传手机号一步开通企业：自动沿用手机号作 username，并自动生成 EMP-XXXXXXXX 工号
        mob = _mobile()
        prov = test_client.post(
            "/platform/enterprise/create",
            json={
                "name": f"手机开通-{uuid.uuid4().hex[:6]}",
                "admin_account": {"name": "手机企主", "mobile": mob, "password": "Abc123!x"},
            },
            headers=auth_headers,
        )
        assert prov.status_code < 300, prov.text
        hdr_owner = _login(test_client, mob, "Abc123!x")

        # 租户新增成员传任意 emp_no 均被服务端自动生成 EMP-XXXXXXXX 覆盖，离职复职保持原工号
        uid_m, u_m, p_m = _mk_user(test_client, auth_headers)
        r_m = test_client.post(
            "/tenant/members",
            json={"user_id": uid_m, "emp_no": "MANUAL-OVERRIDE"},
            headers=hdr_owner,
        )
        assert r_m.status_code < 300, r_m.text
        m_data = r_m.json()["data"]
        assert re.match(r"^EMP-[0-9A-F]{8}$", m_data["emp_no"])

        assert test_client.post(f"/tenant/members/{m_data['id']}/disable", headers=hdr_owner).status_code == 200
        reinstate = test_client.post(
            f"/tenant/members/{m_data['id']}/reinstate",
            json={"reason": "回原企业复职", "confirm": True},
            headers=hdr_owner,
        )
        assert reinstate.status_code == 200, reinstate.text
        assert reinstate.json()["data"]["emp_no"] == m_data["emp_no"]

    def test_project_four_state_irreversible_completed_and_write_gates(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_o, o_u, o_p = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)
        hdr_o = _login(test_client, o_u, o_p)

        uid_m, _, _ = _mk_user(test_client, auth_headers)
        m = test_client.post("/tenant/members", json={"user_id": uid_m}, headers=hdr_o).json()["data"]

        # 默认全国通用 project_code PRJ-YYYY-XXXXXXXX，筹备中(2) 启动，允许项目备案号与开工日期
        create = test_client.post(
            "/tenant/projects",
            json={
                "name": "地铁基坑工程",
                "status": 2,
                "project_record_no": "渝建备[2026]001",
                "actual_start_date": "2026-10-01",
            },
            headers=hdr_o,
        )
        assert create.status_code < 300, create.text
        prj = create.json()["data"]
        pid = prj["id"]
        assert re.match(r"^PRJ-\d{4}-[0-9A-F]{8}$", prj["project_code"])
        assert prj["status"] == 2 and prj["project_record_no"] == "渝建备[2026]001"

        # 筹备中(2) 允许编辑与任命
        upd = test_client.put(
            f"/tenant/projects/{pid}",
            json={"name": "地铁基坑工程一期", "project_code": "PRJ-TAMPER-9999"},
            headers=hdr_o,
        )
        assert upd.status_code == 200 and upd.json()["data"]["project_code"] == prj["project_code"]
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/members", json={"member_id": m["id"], "role_code": "SZ"}, headers=hdr_o
            ).status_code
            < 300
        )

        # 转在监(0) -> 转已停工(1) -> 禁止项目任命
        assert test_client.post(f"/tenant/projects/{pid}/status", json={"status": 0}, headers=hdr_o).status_code == 200
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/status", json={"status": 1, "reason": "极端天气停工"}, headers=hdr_o
            ).status_code
            == 200
        )
        uid_sp, _, _ = _mk_user(test_client, auth_headers)
        m_sp = test_client.post("/tenant/members", json={"user_id": uid_sp}, headers=hdr_o).json()["data"]
        blocked_assign = test_client.post(
            f"/tenant/projects/{pid}/members",
            json={"member_id": m_sp["id"], "role_code": "SP", "hazard_codes": ["01"]},
            headers=hdr_o,
        )
        assert blocked_assign.status_code == 409
        assert blocked_assign.json().get("error_code") == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS

        # 复工回在监(0) -> 转已竣工(3)：缺竣工日期或早于开工日被拒，合法日期成功后不可逆
        assert test_client.post(f"/tenant/projects/{pid}/status", json={"status": 0}, headers=hdr_o).status_code == 200
        no_date = test_client.post(f"/tenant/projects/{pid}/status", json={"status": 3}, headers=hdr_o)
        assert no_date.status_code == 400
        early_date = test_client.post(
            f"/tenant/projects/{pid}/status",
            json={"status": 3, "actual_completion_date": "2026-09-01"},
            headers=hdr_o,
        )
        assert early_date.status_code == 400
        done = test_client.post(
            f"/tenant/projects/{pid}/status",
            json={"status": 3, "actual_completion_date": "2026-12-03", "reason": "竣工验收完成"},
            headers=hdr_o,
        )
        assert done.status_code == 200 and done.json()["data"]["status"] == 3

        # 已竣工严禁回退或再次编辑
        rollback = test_client.post(f"/tenant/projects/{pid}/status", json={"status": 0}, headers=hdr_o)
        assert rollback.status_code == 409
        assert rollback.json().get("error_code") == error_codes.PROJECT_COMPLETED_IRREVERSIBLE
        edit_done = test_client.put(f"/tenant/projects/{pid}", json={"name": "改名"}, headers=hdr_o)
        assert edit_done.status_code == 409
        assert edit_done.json().get("error_code") == error_codes.PROJECT_COMPLETED_IRREVERSIBLE

    def test_platform_wx_unbind_mp_only_and_user_status_owner_guard(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        _provision(test_client, auth_headers, admin_user_id=uid_o)

        # 全站停用在任有效企业唯一 TENANT_OWNER -> 409 OWNER_MUST_TRANSFER_FIRST
        r_block_owner = test_client.post(
            f"/platform/user-admin/{uid_o}/status",
            json={"status": 1, "reason": "企图直接停用在任企业主"},
            headers=auth_headers,
        )
        assert r_block_owner.status_code == 409
        assert r_block_owner.json().get("error_code") == error_codes.OWNER_MUST_TRANSFER_FIRST

        # 普通用户：同时持有 PC 与 MP 会话；wx-unbind 仅物理删除绑定＋清退 MP 会话＋保留 PC 会话
        uid_u, u_u, p_u = _mk_user(test_client, auth_headers)
        hdr_pc = _login(test_client, u_u, p_u)
        hdr_mp = _login(test_client, u_u, p_u)
        mp_sid = decode_access_token(_token(hdr_mp)).sub
        mp_sess = json.loads(_mock_redis_store[f"user_session:{mp_sid}"])
        mp_sess["client"] = "mp"
        _mock_redis_store[f"user_session:{mp_sid}"] = json.dumps(mp_sess).encode()

        async def _seed_wx() -> None:
            async with async_db_session() as db:
                db.add(SysUserWxBindingModel(user_id=uid_u, openid=f"wx_openid_{uuid.uuid4().hex[:12]}"))
                await db.commit()

        asyncio.run(_seed_wx())

        unbind = test_client.post(
            f"/platform/user-admin/{uid_u}/wx-unbind",
            json={"reason": "本人线下核验更换微信"},
            headers=auth_headers,
        )
        assert unbind.status_code == 200, unbind.text
        assert unbind.json()["data"]["unbound"] is True and unbind.json()["data"]["mp_sessions_purged"] == 1
        assert test_client.get("/system/user/current/info", headers=hdr_mp).status_code == 401
        assert test_client.get("/system/user/current/info", headers=hdr_pc).status_code == 200

        # 全站停用普通账号：清退 PC 会话并拦截后续操作；再重新启用恢复
        disable_u = test_client.post(
            f"/platform/user-admin/{uid_u}/status",
            json={"status": 1, "reason": "账号安全停用"},
            headers=auth_headers,
        )
        assert disable_u.status_code == 200 and disable_u.json()["data"]["sessions_purged"] >= 1
        assert test_client.get("/system/user/current/info", headers=hdr_pc).status_code == 401
        enable_u = test_client.post(
            f"/platform/user-admin/{uid_u}/status",
            json={"status": 0, "reason": "核验恢复"},
            headers=auth_headers,
        )
        assert enable_u.status_code == 200 and enable_u.json()["data"]["status"] == 0


class TestStage2Dec005D02:
    def test_project_node_duty_role_gate_four_status_and_sz_review(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
        ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
        eid = ent["id"]
        hdr_o = _login(test_client, u_o, p_o)

        # 新建 SZ / SP(01) / SA 三名项目成员
        uid_sz, u_sz, p_sz = _mk_user(test_client, auth_headers)
        uid_sp, u_sp, p_sp = _mk_user(test_client, auth_headers)
        uid_sa, u_sa, p_sa = _mk_user(test_client, auth_headers)
        m_sz = test_client.post("/tenant/members", json={"user_id": uid_sz}, headers=hdr_o).json()["data"]
        m_sp = test_client.post("/tenant/members", json={"user_id": uid_sp}, headers=hdr_o).json()["data"]
        m_sa = test_client.post("/tenant/members", json={"user_id": uid_sa}, headers=hdr_o).json()["data"]

        prj = test_client.post("/tenant/projects", json={"name": "基坑＋起重项目", "status": 0}, headers=hdr_o).json()["data"]
        pid = prj["id"]
        assert test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sz["id"], "role_code": "SZ"}, headers=hdr_o).status_code < 300
        assert test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sp["id"], "role_code": "SP", "hazard_codes": ["01"]}, headers=hdr_o).status_code < 300
        assert test_client.post(f"/tenant/projects/{pid}/members", json={"member_id": m_sa["id"], "role_code": "SA"}, headers=hdr_o).status_code < 300

        hdr_sz = _mp_headers(_login(test_client, u_sz, p_sz))
        hdr_sp = _mp_headers(_login(test_client, u_sp, p_sp))
        hdr_sa = _mp_headers(_login(test_client, u_sa, p_sa))

        # 建立并发布带 min_duty_role (SA/SP/SZ + 未标注) 的标准基线版本，以及租户扩展节点
        async def _seed_library() -> dict[str, int]:
            async with async_db_session() as db:
                svc = BaselineService(db)
                ver = await svc.create_draft_version(
                    BaselineVersionCreateSchema(
                        version_code=f"dec005-{uuid.uuid4().hex[:6]}",
                        name="DEC005测试基线",
                        source_basis="DEC-005",
                    )
                )
                await svc.import_nodes(
                    ver.id,
                    [
                        StandardNodeRowSchema(
                            node_code="A-1-1",
                            volume=1,
                            seq=1,
                            category_code="01",
                            stage_code="02",
                            capture_mode="P",
                            min_duty_role="SA",
                            process_name="基坑日常巡检（SA可拍）",
                        ),
                        StandardNodeRowSchema(
                            node_code="A-1-2",
                            volume=1,
                            seq=2,
                            category_code="01",
                            stage_code="03",
                            capture_mode="P",
                            min_duty_role="SP",
                            process_name="基坑专监验收（SP/SZ）",
                        ),
                        StandardNodeRowSchema(
                            node_code="A-3-1",
                            volume=3,
                            seq=1,
                            category_code="03",
                            stage_code="03",
                            capture_mode="V",
                            min_duty_role="SZ",
                            process_name="起重总监复核（仅SZ）",
                        ),
                        StandardNodeRowSchema(
                            node_code="A-1-99",
                            volume=1,
                            seq=99,
                            category_code="01",
                            stage_code="02",
                            capture_mode="P",
                            min_duty_role=None,
                            process_name="未手标节点",
                        ),
                    ],
                )
                await svc.publish_version(ver.id)
                nodes = await svc.list_nodes(ver.id)
                by_code = {n.node_code: n.id for n in nodes}

                ext = await TenantNodeExtService(db).create_extension(
                    eid,
                    TenantNodeExtCreateSchema(
                        node_code="A-1-E1",
                        stage_code="02",
                        capture_mode="P",
                        min_duty_role="SA",
                        process_name="扩展基坑部位抽检",
                    ),
                    base_version_id=ver.id,
                )
                await ProjectBaselineLockService(db).lock(eid, pid, ver.id)
                return {**by_code, "EXT": ext.id}

        node_ids = asyncio.run(_seed_library())

        # 1. 未手标 min_duty_role -> 409 NODE_DUTY_ROLE_UNLABELED
        unlabeled = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-1-99"], "site_part": "东侧"},
            headers=hdr_sz,
        )
        assert unlabeled.status_code == 409
        assert unlabeled.json().get("error_code") == error_codes.NODE_DUTY_ROLE_UNLABELED

        # 2. 按工点部位多次添加同一标准节点，及扩展节点
        n_sa_1 = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-1-1"], "site_part": "1#基坑东侧"},
            headers=hdr_sa,
        )
        n_sa_2 = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-1-1"], "site_part": "2#基坑西侧"},
            headers=hdr_sa,
        )
        n_ext = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "ext", "tenant_node_ext_id": node_ids["EXT"], "site_part": "3#基坑南侧"},
            headers=hdr_sp,
        )
        assert n_sa_1.status_code < 300 and n_sa_2.status_code < 300 and n_ext.status_code < 300
        nid_sa1 = n_sa_1.json()["data"]["id"]
        nid_sa2 = n_sa_2.json()["data"]["id"]
        assert nid_sa1 != nid_sa2

        # 3. 角色与危大范围双重门禁：SA 禁添 SP 节点；SP 禁添 03 类别/SZ 节点；enterprise Owner 无项目任命禁添
        r_sa_forbid = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-1-2"], "site_part": "东侧"},
            headers=hdr_sa,
        )
        assert r_sa_forbid.status_code == 403 and r_sa_forbid.json().get("error_code") == error_codes.NODE_DUTY_ROLE_FORBIDDEN

        r_sp_forbid = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-3-1"], "site_part": "塔吊1#"},
            headers=hdr_sp,
        )
        assert r_sp_forbid.status_code == 403 and r_sp_forbid.json().get("error_code") == error_codes.NODE_DUTY_ROLE_FORBIDDEN

        assert (
            test_client.post(
                f"/tenant/projects/{pid}/nodes",
                json={"node_source": "baseline", "standard_node_id": node_ids["A-1-2"], "site_part": "基坑验收"},
                headers=hdr_o,
            ).status_code
            == 403
        )

        # SZ 添加 SP 门槛与 SZ 门槛节点 -> 成功；SA 列表不可见 SP/SZ 节点，提交 SP 节点 403
        nid_sp = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-1-2"], "site_part": "基坑验收"},
            headers=hdr_sz,
        ).json()["data"]["id"]
        nid_sz = test_client.post(
            f"/tenant/projects/{pid}/nodes",
            json={"node_source": "baseline", "standard_node_id": node_ids["A-3-1"], "site_part": "1#塔吊"},
            headers=hdr_sz,
        ).json()["data"]["id"]

        sa_list = test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_sa).json()["data"]
        assert all(row["min_duty_role"] == "SA" for row in sa_list)
        assert test_client.post(f"/tenant/projects/{pid}/nodes/{nid_sp}/submit", json={"has_defect": False}, headers=hdr_sa).status_code == 403
        assert test_client.post(f"/tenant/projects/{pid}/nodes/{nid_sz}/submit", json={"has_defect": False}, headers=hdr_sp).status_code == 403

        # 4. 极简四态流转：SA 正常闭环 -> closed_normal；SP 报隐患 -> pending_rectify -> 整改闭合 -> closed_rectified
        s1 = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid_sa1}/submit",
            json={"has_defect": False, "submit_note": "一切正常"},
            headers=hdr_sa,
        )
        assert s1.status_code == 200 and s1.json()["data"]["node_status"] == "closed_normal"

        s2 = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid_sp}/submit",
            json={"has_defect": True, "submit_note": "发现局部渗水，已发纸质整改单"},
            headers=hdr_sp,
        )
        assert s2.status_code == 200 and s2.json()["data"]["node_status"] == "pending_rectify"
        from t0036_media_helpers import seed_rectify_close_media

        seed_rectify_close_media(nid_sp)
        s2_close = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid_sp}/rectify-close",
            json={"rectify_note": "注浆堵漏完成并复查合格"},
            headers=hdr_sz,
        )
        assert s2_close.status_code == 200 and s2_close.json()["data"]["node_status"] == "closed_rectified"

        # 5. SP/SA 禁止写批注；项目转已竣工(3)后，禁止新添节点/提交留证，但 SZ 仍可追加批注且不改写节点四态
        assert test_client.post(f"/tenant/projects/{pid}/nodes/{nid_sa1}/reviews", json={"content": "越权"}, headers=hdr_sp).status_code == 403
        assert (
            test_client.post(
                f"/tenant/projects/{pid}/status",
                json={"status": 3, "actual_completion_date": "2026-12-03"},
                headers=hdr_o,
            ).status_code
            == 200
        )
        # 竣工后禁止提交未闭合节点
        s_after_done = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid_sa2}/submit",
            json={"has_defect": False},
            headers=hdr_sa,
        )
        assert s_after_done.status_code == 409 and s_after_done.json().get("error_code") == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS

        # 竣工后 SZ 追加批注成功，且 nid_sa1 状态仍为 closed_normal
        rev = test_client.post(
            f"/tenant/projects/{pid}/nodes/{nid_sa1}/reviews",
            json={"content": "竣工复核资料完整，同意归档"},
            headers=hdr_sz,
        )
        assert rev.status_code < 300
        rev_data = rev.json()["data"]
        assert rev_data["reviewer_role"] == "SZ" and rev_data["project_status_at_review"] == 3
        revs = test_client.get(f"/tenant/projects/{pid}/nodes/{nid_sa1}/reviews", headers=hdr_sz).json()["data"]
        assert len(revs) == 1
        final_nodes = {row["id"]: row for row in test_client.get(f"/tenant/projects/{pid}/nodes", headers=hdr_sz).json()["data"]}
        assert final_nodes[nid_sa1]["node_status"] == "closed_normal"

    def test_stage2_migration_upgrade_downgrade_cycle(self, tmp_path: Path) -> None:
        """验证 e1f2a3b4c5d6 手写迁移对历史 NULL emp_no 回填、SQLite active_user_guard 重建及完整 downgrade。"""
        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        spec = importlib.util.spec_from_file_location("stage2_mig_under_test", D0_MIG_PATH)
        assert spec and spec.loader
        mig = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mig)

        engine = sa.create_engine(f"sqlite:///{tmp_path}/stage2_mig.db")
        with engine.begin() as conn:
            # 用最新模型建依赖表，再模拟 d0e1f2a3b4c5 状态（拆除 e1f2 新增列与新表）
            new_tables = {"biz_project_node", "biz_project_node_review"}
            deps = [t for t in MappedBase.metadata.sorted_tables if t.name not in new_tables]
            MappedBase.metadata.create_all(conn, tables=deps)
            # 先造前置数据（含历史 NULL emp_no 占位需求通过先降级回 d0e1 再插 NULL 模拟）
            with Operations.context(MigrationContext.configure(conn)):
                # 手动建回两张新表让 downgrade 先回退到 d0e1f2a3b4c5 基准形态
                mig._create_project_node_tables()
                mig.downgrade()

            # 插入企业、用户、带 NULL emp_no 的成员（模拟旧库存量行）
            conn.execute(
                sa.text(
                    "INSERT INTO plat_enterprise (id, uuid, enterprise_code, name, status, is_deleted, created_time, updated_time)"
                    " VALUES (1, 'u-ent', 'ENT-001', '迁移企业', 1, FALSE, '2026-12-01', '2026-12-01')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO sys_user (id, uuid, username, name, password, is_superuser, status, is_deleted, pwd_must_change, created_time, updated_time)"
                    " VALUES (10, 'u-usr', 'miguser', '迁移人', 'x', FALSE, 0, FALSE, FALSE, '2026-12-01', '2026-12-01')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO biz_tenant_member (id, uuid, tenant_id, user_id, emp_no, status, is_deleted, created_time, updated_time)"
                    " VALUES (100, 'u-mem', 1, 10, NULL, 0, FALSE, '2026-12-01', '2026-12-01')"
                )
            )

            with Operations.context(MigrationContext.configure(conn)):
                mig.upgrade()

            emp_no = conn.execute(sa.text("SELECT emp_no, active_user_guard FROM biz_tenant_member WHERE id = 100")).mappings().one()
            assert emp_no["emp_no"] and emp_no["emp_no"].startswith("EMP-")
            assert emp_no["active_user_guard"] == 10

            tables_after_up = set(sa.inspect(conn).get_table_names())
            assert new_tables <= tables_after_up

            with Operations.context(MigrationContext.configure(conn)):
                mig.downgrade()
            tables_after_down = set(sa.inspect(conn).get_table_names())
            assert not (new_tables & tables_after_down)
        engine.dispose()
