"""T-0032 切片 B 节点与工作台专项回归测试。

覆盖：
1. SP 只读放行 SZ 门槛节点批注、跨类别拒绝、写门禁不变与 SA 原有限制；
2. 列表与工作台共用唯一可见性谓词、SQL 聚合统计（00 非清单媒体不产生节点行，自然不纳入）；
3. submit / rectify-close 强制 mp 渠道（PC 403 EX-11）；
4. add_review / void_project_node 通过节点 lock_version 串行化，避免孤儿批注；
5. _has_linked_evidence 对 draft / sealed 媒体阻止空白作废（软删草稿不阻止）。
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_tenant_platform_api import _login, _mk_user, _provision

from app.common import error_codes
from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.security import decode_access_token
from app.core.tenant_context import TenantRequestContext
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.tenant.node_ext.service import ProjectBaselineLockService
from app.modules.tenant.project_node.model import BizProjectNodeReviewModel
from app.modules.tenant.project_node.schema import ProjectNodeReviewCreateSchema
from app.modules.tenant.project_node.service import TenantProjectNodeService

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

_BASELINE_ROWS = (
    ("A-1-1", 1, 1, "01", "SA"),
    ("A-1-2", 1, 2, "01", "SP"),
    ("A-1-3", 1, 3, "01", "SZ"),
    ("A-3-1", 3, 1, "03", "SZ"),
)


def _mp_headers(headers: dict[str, str]) -> dict[str, str]:
    """将登录会话切换为小程序 channel=mp，供 require_mp_channel 保护的现场提交/销项接口使用。"""
    token = headers["Authorization"].removeprefix("Bearer ")
    session_id = decode_access_token(token).sub
    key = f"user_session:{session_id}"
    session = json.loads(_mock_redis_store[key])
    session["channel"] = "mp"
    _mock_redis_store[key] = json.dumps(session).encode()
    return headers


def _mp_hdr(test_client: TestClient, person: SimpleNamespace) -> dict[str, str]:
    return _mp_headers(_login(test_client, person.username, person.password))


def _publish_baseline(version_code: str, rows: tuple[tuple[str, int, int, str, str], ...]) -> tuple[int, dict[str, int]]:
    async def _do() -> tuple[int, dict[str, int]]:
        async with async_db_session() as db:
            svc = BaselineService(db)
            draft = await svc.create_draft_version(
                BaselineVersionCreateSchema(version_code=version_code, name=f"基线 {version_code}")
            )
            await svc.import_nodes(
                draft.id,
                [
                    StandardNodeRowSchema(
                        node_code=node_code,
                        volume=volume,
                        seq=seq,
                        category_code=category_code,
                        stage_code="02",
                        capture_mode="P",
                        min_duty_role=min_duty_role,
                        process_name=f"{node_code} 节点",
                    )
                    for node_code, volume, seq, category_code, min_duty_role in rows
                ],
            )
            await svc.publish_version(draft.id)
            nodes = await svc.list_nodes(draft.id)
            return draft.id, {n.node_code: n.id for n in nodes}

    return asyncio.run(_do())


def _bootstrap(
    test_client: TestClient,
    auth_headers: dict,
    *,
    status: int = 0,
    rows: tuple[tuple[str, int, int, str, str], ...] = _BASELINE_ROWS,
) -> SimpleNamespace:
    uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
    ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
    hdr_o = _login(test_client, u_o, p_o)

    people: dict[str, SimpleNamespace] = {}
    for key, role_code, hazard_codes in (
        ("sz", "SZ", []),
        ("sp", "SP", ["01"]),
        ("sa1", "SA", []),
        ("sa2", "SA", []),
    ):
        uid, uname, pwd = _mk_user(test_client, auth_headers)
        member = test_client.post("/tenant/members", json={"user_id": uid}, headers=hdr_o).json()["data"]
        people[key] = SimpleNamespace(
            uid=uid,
            username=uname,
            password=pwd,
            member=member,
            role_code=role_code,
            hazard_codes=hazard_codes,
            hdr_pc=_login(test_client, uname, pwd),
        )

    prj = test_client.post(
        "/tenant/projects",
        json={"name": f"节点测试-{uuid.uuid4().hex[:6]}", "status": status},
        headers=hdr_o,
    ).json()["data"]
    pid = prj["id"]
    for person in people.values():
        payload: dict = {"member_id": person.member["id"], "role_code": person.role_code}
        if person.hazard_codes:
            payload["hazard_codes"] = person.hazard_codes
        resp = test_client.post(f"/tenant/projects/{pid}/members", json=payload, headers=hdr_o)
        assert resp.status_code < 300, resp.text

    ver_id, node_map = _publish_baseline(f"t0032b-{uuid.uuid4().hex[:8]}", rows)

    async def _lock() -> None:
        async with async_db_session() as db:
            await ProjectBaselineLockService(db).lock(ent["id"], pid, ver_id)

    asyncio.run(_lock())
    return SimpleNamespace(
        tenant_id=ent["id"],
        owner=SimpleNamespace(username=u_o, password=p_o, hdr_pc=hdr_o),
        project_id=pid,
        project_code=prj["project_code"],
        people=people,
        baseline_version_id=ver_id,
        node_map=node_map,
    )


def _add_node(test_client: TestClient, env: SimpleNamespace, node_code: str, site_part: str, hdr: dict) -> int:
    resp = test_client.post(
        f"/tenant/projects/{env.project_id}/nodes",
        json={
            "node_source": "baseline",
            "standard_node_id": env.node_map[node_code],
            "site_part": site_part,
        },
        headers=hdr,
    )
    assert resp.status_code < 300, resp.text
    return int(resp.json()["data"]["id"])


def _list_nodes(test_client: TestClient, env: SimpleNamespace, hdr: dict) -> dict[int, dict]:
    resp = test_client.get(f"/tenant/projects/{env.project_id}/nodes", headers=hdr)
    assert resp.status_code == 200, resp.text
    return {row["id"]: row for row in resp.json()["data"]}


def _workbench(test_client: TestClient, env: SimpleNamespace, hdr: dict) -> dict:
    resp = test_client.get(f"/tenant/projects/{env.project_id}/nodes/workbench", headers=hdr)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _expected_workbench(rows: list[dict]) -> dict:
    stats = {"pending": 0, "pending_rectify": 0, "closed_normal": 0, "closed_rectified": 0}
    for row in rows:
        stats[row["node_status"]] = stats.get(row["node_status"], 0) + 1
    total = sum(stats.values())
    closed = stats["closed_normal"] + stats["closed_rectified"]
    return {
        "total": total,
        **stats,
        "closed": closed,
        "completion_rate": closed / total if total else 0.0,
    }


def _add_review(test_client: TestClient, env: SimpleNamespace, node_id: int, content: str, hdr: dict):
    return test_client.post(
        f"/tenant/projects/{env.project_id}/nodes/{node_id}/reviews",
        json={"content": content},
        headers=hdr,
    )


class TestProjectNodeReviewReadGate:
    def test_sp_reads_sz_threshold_reviews_but_cross_category_and_write_gate_hold(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=0)
        sz = env.people["sz"]
        sp = env.people["sp"]
        sa1 = env.people["sa1"]
        sa2 = env.people["sa2"]

        n_01_sz = _add_node(test_client, env, "A-1-3", "01类SZ门槛", sz.hdr_pc)
        n_03_sz = _add_node(test_client, env, "A-3-1", "03类SZ门槛", sz.hdr_pc)
        n_01_sa = _add_node(test_client, env, "A-1-1", "01类SA门槛", sz.hdr_pc)
        n_01_sp = _add_node(test_client, env, "A-1-2", "01类SP门槛", sz.hdr_pc)
        n_sa_self = _add_node(test_client, env, "A-1-1", "01类本人提交", sz.hdr_pc)

        for node_id in (n_01_sz, n_03_sz, n_01_sa, n_01_sp, n_sa_self):
            resp = _add_review(test_client, env, node_id, "总监只读批注", sz.hdr_pc)
            assert resp.status_code < 300, resp.text

        # SP(01) 只读放行：01 类即使 min_duty_role=SZ 也可看批注，且期间批注不改节点状态
        r_ok = test_client.get(f"/tenant/projects/{env.project_id}/nodes/{n_01_sz}/reviews", headers=sp.hdr_pc)
        assert r_ok.status_code == 200, r_ok.text
        assert len(r_ok.json()["data"]) == 1

        r_sa_ok = test_client.get(f"/tenant/projects/{env.project_id}/nodes/{n_01_sa}/reviews", headers=sp.hdr_pc)
        assert r_sa_ok.status_code == 200 and len(r_sa_ok.json()["data"]) == 1

        # SP 跨类别（03 不在本人绑定 01）拒绝
        r_cross = test_client.get(f"/tenant/projects/{env.project_id}/nodes/{n_03_sz}/reviews", headers=sp.hdr_pc)
        assert r_cross.status_code == 403
        assert r_cross.json().get("error_code") == error_codes.NODE_DUTY_ROLE_FORBIDDEN

        # 写门禁完全不变：SP 不能对 SZ 门槛节点提交（MP 渠道进入职能门禁而非 EX-11），也不能写批注
        sp_mp = _mp_hdr(test_client, sp)
        r_write = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_01_sz}/submit",
            json={"has_defect": False},
            headers=sp_mp,
        )
        assert r_write.status_code == 403
        assert r_write.json().get("error_code") == error_codes.NODE_DUTY_ROLE_FORBIDDEN

        r_review = _add_review(test_client, env, n_01_sz, "SP 越权批注", sp_mp)
        assert r_review.status_code == 403

        # SP 仍可对本人绑定类别且满足 SP 门槛的节点正常提交
        r_sp_submit = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_01_sp}/submit",
            json={"has_defect": False},
            headers=sp_mp,
        )
        assert r_sp_submit.status_code == 200, r_sp_submit.text
        assert r_sp_submit.json()["data"]["node_status"] == "closed_normal"

        # SA 原有限制不变：SZ 门槛节点 403；本人已提交节点可看；他人已提交节点 403
        sa1_mp = _mp_hdr(test_client, sa1)
        sa2_mp = _mp_hdr(test_client, sa2)
        r_sa_sz = test_client.get(f"/tenant/projects/{env.project_id}/nodes/{n_01_sz}/reviews", headers=sa1.hdr_pc)
        assert r_sa_sz.status_code == 403

        r_sa_submit = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_sa_self}/submit",
            json={"has_defect": False},
            headers=sa1_mp,
        )
        assert r_sa_submit.status_code == 200, r_sa_submit.text
        assert _add_review(test_client, env, n_sa_self, "闭环后批注", sz.hdr_pc).status_code < 300

        r_sa_self = test_client.get(f"/tenant/projects/{env.project_id}/nodes/{n_sa_self}/reviews", headers=sa1.hdr_pc)
        assert r_sa_self.status_code == 200 and len(r_sa_self.json()["data"]) == 2
        r_sa_other = test_client.get(f"/tenant/projects/{env.project_id}/nodes/{n_sa_self}/reviews", headers=sa2_mp)
        assert r_sa_other.status_code == 403

        rows = _list_nodes(test_client, env, sz.hdr_pc)
        assert rows[n_sa_self]["node_status"] == "closed_normal"
        assert rows[n_01_sz]["node_status"] == "pending"


class TestProjectNodeWorkbench:
    def test_workbench_matches_list_predicate_for_sp_sa_and_management(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=0)
        sz = env.people["sz"]
        sp = env.people["sp"]
        sa1 = env.people["sa1"]
        sa2 = env.people["sa2"]
        sz_mp = _mp_hdr(test_client, sz)
        sp_mp = _mp_hdr(test_client, sp)
        sa1_mp = _mp_hdr(test_client, sa1)
        sa2_mp = _mp_hdr(test_client, sa2)

        n_pending_sa = _add_node(test_client, env, "A-1-1", "待留证SA", sz.hdr_pc)
        n_closed_sa_self = _add_node(test_client, env, "A-1-1", "SA1正常闭环", sz.hdr_pc)
        n_pending_rect_sa = _add_node(test_client, env, "A-1-1", "SA1待整改", sz.hdr_pc)
        n_closed_rect_sa = _add_node(test_client, env, "A-1-1", "SA2整改销项", sz.hdr_pc)
        n_closed_sp = _add_node(test_client, env, "A-1-2", "SP正常闭环", sz.hdr_pc)
        n_closed_03 = _add_node(test_client, env, "A-3-1", "03类总监闭环", sz.hdr_pc)

        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_closed_sa_self}/submit",
                json={"has_defect": False},
                headers=sa1_mp,
            ).status_code
            == 200
        )
        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_pending_rect_sa}/submit",
                json={"has_defect": True},
                headers=sa1_mp,
            ).json()["data"]["node_status"]
            == "pending_rectify"
        )
        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_closed_rect_sa}/submit",
                json={"has_defect": True},
                headers=sa2_mp,
            ).status_code
            == 200
        )
        from t0036_media_helpers import seed_rectify_close_media

        seed_rectify_close_media(n_closed_rect_sa)
        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_closed_rect_sa}/rectify-close",
                json={"rectify_note": "整改复查通过"},
                headers=sz_mp,
            ).json()["data"]["node_status"]
            == "closed_rectified"
        )
        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_closed_sp}/submit",
                json={"has_defect": False},
                headers=sp_mp,
            ).status_code
            == 200
        )
        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_closed_03}/submit",
                json={"has_defect": False},
                headers=sz_mp,
            ).status_code
            == 200
        )

        # 可见集合断言
        sp_ids = set(_list_nodes(test_client, env, sp.hdr_pc))
        assert sp_ids == {n_pending_sa, n_closed_sa_self, n_pending_rect_sa, n_closed_rect_sa, n_closed_sp}

        sa1_ids = set(_list_nodes(test_client, env, sa1.hdr_pc))
        assert sa1_ids == {n_pending_sa, n_closed_sa_self, n_pending_rect_sa}

        sa2_ids = set(_list_nodes(test_client, env, sa2.hdr_pc))
        assert sa2_ids == {n_pending_sa, n_closed_rect_sa}

        all_ids = {n_pending_sa, n_closed_sa_self, n_pending_rect_sa, n_closed_rect_sa, n_closed_sp, n_closed_03}
        assert set(_list_nodes(test_client, env, sz.hdr_pc)) == all_ids

        # 工作台与列表共用谓词：所有角色聚合结果与列表逐项一致
        role_hdrs = {"sp": sp.hdr_pc, "sa1": sa1.hdr_pc, "sa2": sa2.hdr_pc, "sz": sz.hdr_pc, "owner": env.owner.hdr_pc}
        for hdr in (sp.hdr_pc, sa1.hdr_pc, sa2.hdr_pc, sz.hdr_pc):
            rows = list(_list_nodes(test_client, env, hdr).values())
            assert _workbench(test_client, env, hdr) == _expected_workbench(rows)

        # 合法的 00 非清单影像（project_node_id=None、B002=00、B004=T-00）不产生节点行，各角色工作台前后不变
        before_nonlist = {key: _workbench(test_client, env, hdr) for key, hdr in role_hdrs.items()}
        _seed_media(env, None, "sealed", nonlist=True)
        for key, hdr in role_hdrs.items():
            after = _workbench(test_client, env, hdr)
            assert after == before_nonlist[key]
            assert after["total"] == after["pending"] + after["pending_rectify"] + after["closed_normal"] + after["closed_rectified"]

        # 关键期望：SZ/TENANT_OWNER 全量一致；完成率 4/6
        sz_wb = _workbench(test_client, env, sz.hdr_pc)
        assert sz_wb == {
            "total": 6,
            "pending": 1,
            "pending_rectify": 1,
            "closed_normal": 3,
            "closed_rectified": 1,
            "closed": 4,
            "completion_rate": 4 / 6,
        }
        assert _workbench(test_client, env, env.owner.hdr_pc) == sz_wb

        sp_wb = _workbench(test_client, env, sp.hdr_pc)
        assert sp_wb["total"] == 5 and sp_wb["completion_rate"] == 3 / 5

        sa2_wb = _workbench(test_client, env, sa2.hdr_pc)
        assert sa2_wb == {
            "total": 2,
            "pending": 1,
            "pending_rectify": 0,
            "closed_normal": 0,
            "closed_rectified": 1,
            "closed": 1,
            "completion_rate": 0.5,
        }

    def test_workbench_empty_project_has_zero_completion_rate(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=0)
        empty = test_client.post(
            "/tenant/projects",
            json={"name": f"空工作台-{uuid.uuid4().hex[:6]}", "status": 0},
            headers=env.owner.hdr_pc,
        ).json()["data"]
        resp = test_client.get(f"/tenant/projects/{empty['id']}/nodes/workbench", headers=env.owner.hdr_pc)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"] == {
            "total": 0,
            "pending": 0,
            "pending_rectify": 0,
            "closed_normal": 0,
            "closed_rectified": 0,
            "closed": 0,
            "completion_rate": 0.0,
        }


class TestProjectNodeMpChannel:
    def test_submit_and_rectify_close_require_mp_channel(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=0)
        sa1 = env.people["sa1"]
        sz = env.people["sz"]
        sa1_mp = _mp_hdr(test_client, sa1)

        n_submit = _add_node(test_client, env, "A-1-1", "PC禁提交", sz.hdr_pc)
        r_pc = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_submit}/submit",
            json={"has_defect": False},
            headers=sa1.hdr_pc,
        )
        assert r_pc.status_code == 403
        assert r_pc.json().get("error_code") == error_codes.CAPTURE_CHANNEL_FORBIDDEN
        assert _list_nodes(test_client, env, sz.hdr_pc)[n_submit]["node_status"] == "pending"

        r_mp = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_submit}/submit",
            json={"has_defect": False},
            headers=sa1_mp,
        )
        assert r_mp.status_code == 200, r_mp.text
        assert r_mp.json()["data"]["node_status"] == "closed_normal"

        n_rect = _add_node(test_client, env, "A-1-1", "PC禁销项", sz.hdr_pc)
        assert (
            test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{n_rect}/submit",
                json={"has_defect": True},
                headers=sa1_mp,
            ).json()["data"]["node_status"]
            == "pending_rectify"
        )
        r_rect_pc = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_rect}/rectify-close",
            json={"rectify_note": "PC 销项"},
            headers=sa1.hdr_pc,
        )
        assert r_rect_pc.status_code == 403
        assert r_rect_pc.json().get("error_code") == error_codes.CAPTURE_CHANNEL_FORBIDDEN
        assert _list_nodes(test_client, env, sz.hdr_pc)[n_rect]["node_status"] == "pending_rectify"

        from t0036_media_helpers import seed_rectify_close_media

        seed_rectify_close_media(n_rect)
        r_rect_mp = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_rect}/rectify-close",
            json={"rectify_note": "整改复查通过"},
            headers=sa1_mp,
        )
        assert r_rect_mp.status_code == 200, r_rect_mp.text
        assert r_rect_mp.json()["data"]["node_status"] == "closed_rectified"


def _review_count(node_id: int) -> int:
    async def _count() -> int:
        async with async_db_session() as db:
            return int(
                await db.scalar(
                    select(func.count(BizProjectNodeReviewModel.id)).where(
                        BizProjectNodeReviewModel.project_node_id == node_id
                    )
                )
                or 0
            )

    return asyncio.run(_count())


def _call_add_review_with_stale_snapshot(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, node_id: int, stale_version: int
) -> CustomException:
    sz = env.people["sz"]

    async def _stale_require_node(self, project_id: int, node_id: int):
        return SimpleNamespace(id=node_id, lock_version=stale_version)

    async def _do() -> CustomException:
        TenantRequestContext.set(
            TenantRequestContext(tenant_id=env.tenant_id, member_id=sz.member["id"])
        )
        try:
            async with async_db_session() as db:
                svc = TenantProjectNodeService(AuthSchema(user=CoreUserSchema(id=sz.uid)), db)
                with pytest.raises(CustomException) as exc:
                    await svc.add_review(env.project_id, node_id, ProjectNodeReviewCreateSchema(content="并发批注"))
                return exc.value
        finally:
            TenantRequestContext.clear()

    with monkeypatch.context() as m:
        m.setattr(TenantProjectNodeService, "_require_node", _stale_require_node)
        return asyncio.run(_do())


class TestProjectNodeConcurrency:
    def test_void_first_blocks_review_insert_via_atomic_lock_version(
        self, test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=2)
        sz = env.people["sz"]
        node_id = _add_node(test_client, env, "A-1-1", "并发作废先", sz.hdr_pc)
        assert _list_nodes(test_client, env, sz.hdr_pc)[node_id]["lock_version"] == 0

        void_resp = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{node_id}/void",
            json={"reason": "并发作废先手", "expected_lock_version": 0},
            headers=sz.hdr_pc,
        )
        assert void_resp.status_code == 200, void_resp.text

        # 模拟 add_review 在作废提交前已读到旧快照：条件更新未删节点/版本必须失败，禁止落孤儿批注
        exc = _call_add_review_with_stale_snapshot(env, monkeypatch, node_id, stale_version=0)
        assert exc.code == RET.CONFLICT.code
        assert _review_count(node_id) == 0

    def test_review_first_blocks_void_and_stale_review_conflicts_without_orphan(
        self, test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=2)
        sz = env.people["sz"]

        node_id = _add_node(test_client, env, "A-1-1", "并发批注先", sz.hdr_pc)
        first_review = _add_review(test_client, env, node_id, "首条批注", sz.hdr_pc)
        assert first_review.status_code < 300, first_review.text
        assert _list_nodes(test_client, env, sz.hdr_pc)[node_id]["lock_version"] == 1

        void_resp = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{node_id}/void",
            json={"reason": "已有批注不可作废", "expected_lock_version": 0},
            headers=sz.hdr_pc,
        )
        assert void_resp.status_code == 409
        assert node_id in _list_nodes(test_client, env, sz.hdr_pc)

        # 已存在的节点版本再次被推进时，旧快照 add_review 必须 409 且不追加批注
        exc = _call_add_review_with_stale_snapshot(env, monkeypatch, node_id, stale_version=0)
        assert exc.code == RET.CONFLICT.code
        assert _review_count(node_id) == 1


def _seed_media(
    env: SimpleNamespace,
    node_id: int | None,
    status: str,
    *,
    is_deleted: bool = False,
    nonlist: bool = False,
) -> int:
    """直接构造证据媒体行（依赖切片 A 的 BizEvidenceMediaModel 共享契约；nonlist=True 构造合法 00 影像）。"""
    from app.modules.mp.evidence.model import BizEvidenceMediaModel, BizEvidenceUploadSessionModel
    from app.modules.task.storage.node.model import StorageNodeModel

    async def _do() -> int:
        suffix = uuid.uuid4().hex
        now = datetime.now(UTC)
        async with async_db_session() as db, db.begin():
            storage = StorageNodeModel(
                name=f"t0032-s3-{suffix[:12]}",
                protocol="s3",
                port=443,
                bucket="evidence-test",
                endpoint="https://example.invalid",
                is_default=False,
                status=0,
            )
            db.add(storage)
            await db.flush()
            upload_session = BizEvidenceUploadSessionModel(
                tenant_id=env.tenant_id,
                project_id=env.project_id,
                storage_node_id=storage.id,
                filename="scene.jpg",
                normalized_ext=".jpg",
                file_size=64,
                sha256="0" * 64,
                content_type="image/jpeg",
                chunk_size=2 * 1024 * 1024,
                total_chunks=1,
                temp_path=f"/tmp/t0032-{suffix}.part",
                status="done",
                expires_at=now,
                remote_key=f"evidence/{env.tenant_id}/{env.project_id}/{suffix}.jpg",
                legal_hold_status="pending",
                lock_version=1,
            )
            db.add(upload_session)
            await db.flush()
            media = BizEvidenceMediaModel(
                tenant_id=env.tenant_id,
                project_id=env.project_id,
                project_node_id=None if nonlist else node_id,
                upload_session_id=upload_session.id,
                project_code=env.project_code,
                category_code="00" if nonlist else "01",
                stage_code="02",
                node_code="T-00" if nonlist else "A-1-1",
                capture_mode="P",
                media_kind="photo",
                shot_at=now,
                shooter_emp_no="EMP-00000001",
                related_doc_nos="",
                core_risk_brief="测试媒体",
                media_guid=suffix,
                gps=None,
                bim_component_code=None,
                site_location_desc="东侧",
                supplement_note=None,
                rectify_flag=None,
                supervision_inspect_no=None,
                ai_risk_labels=None,
                ai_confidence=None,
                ai_snapshot_ref=None,
                sha256="0" * 64,
                attested_at=now if status == "sealed" else None,
                uploader_emp_no="EMP-00000001",
                storage_path=(
                    f"{env.project_code}/00_非清单影像/跨类别应急演练/20261224/photo/{suffix}.jpg"
                    if nonlist
                    else f"{env.project_code}/01/02/A-1-1/photo/{suffix}.jpg"
                ),
                object_key=f"evidence/{env.tenant_id}/{env.project_id}/{suffix}.jpg",
                version_id="v1",
                client_clock_drift_ms=0,
                chain_tx_hash=None,
                status=status,
                integrity_status="unchecked",
                lock_status="pending",
                nonlist_scene="跨类别应急演练" if nonlist else None,
                attach_tag="YJ" if nonlist else None,
                is_accident=False,
                min_duty_role=None if nonlist else "SA",
                is_deleted=is_deleted,
            )
            db.add(media)
            await db.flush()
            media_id = media.id
        return int(media_id)

    return asyncio.run(_do())


class TestProjectNodeMediaGuard:
    def test_draft_and_sealed_media_block_void_but_soft_deleted_draft_does_not(
        self, test_client: TestClient, auth_headers: dict
    ) -> None:
        env = _bootstrap(test_client, auth_headers, status=2)
        sz = env.people["sz"]

        n_draft = _add_node(test_client, env, "A-1-1", "草稿媒体", sz.hdr_pc)
        n_sealed = _add_node(test_client, env, "A-1-1", "已固化媒体", sz.hdr_pc)
        n_soft_deleted = _add_node(test_client, env, "A-1-1", "软删草稿媒体", sz.hdr_pc)

        _seed_media(env, n_draft, "draft")
        _seed_media(env, n_sealed, "sealed")
        _seed_media(env, n_soft_deleted, "draft", is_deleted=True)

        for node_id in (n_draft, n_sealed):
            resp = test_client.post(
                f"/tenant/projects/{env.project_id}/nodes/{node_id}/void",
                json={"reason": "存在媒体证据"},
                headers=sz.hdr_pc,
            )
            assert resp.status_code == 409, resp.text
            assert resp.json().get("error_code") == error_codes.PROJECT_NODE_VOID_FORBIDDEN
            assert _list_nodes(test_client, env, sz.hdr_pc)[node_id]["node_status"] == "pending"

        resp_ok = test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_soft_deleted}/void",
            json={"reason": "仅剩软删草稿"},
            headers=sz.hdr_pc,
        )
        assert resp_ok.status_code == 200, resp_ok.text
        assert resp_ok.json()["data"]["voided"] is True
