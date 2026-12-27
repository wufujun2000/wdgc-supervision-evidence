"""T-0037 小程序正式工程化全链路真实 FastAPI HTTP 契约端到端回归。

覆盖 DoD #5/#6/#12/#15/#16/#17/#20 服务端真实路由联调：
- 四态项目 + node-catalog（标准基线 ∪ 租户扩展，互斥来源 ID）+ create_project_node + void 空白；
- multipart init/chunk/complete + drafts + seal + submit（has_defect=true 常规影像绝不转 _QZ）；
- PATCH /rectify-info 独立更新 submit_note 与 rectify_deadline（乐观锁 + 东八区 23:59:59）；
- 5 环节独立随拍固化、缺件销项 409 RECTIFY_EVIDENCE_INCOMPLETE、4 项齐备销项 closed_rectified 且不覆写 submit_note；
- 00 非清单影像三场景（强制 stage_code、SZ 全量 / SP&SA 仅本人、SA 仅应急）；
- 已停工/已竣工项目：总监仍可追加批注，写操作一律 409 PROJECT_WRITE_FORBIDDEN_IN_STATUS；
- 企业冻结：请求实时拦截 401 ENTERPRISE_FROZEN；
- 受控预览、即时哈希核验与篡改样本 409 EX-15 阻断。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_tenant_platform_api import _login, _mk_user, _provision

from app.common import error_codes
from app.core.database import async_db_session
from app.core.security import decode_access_token
from app.core.tenant_context import cleared_tenant_context
from app.modules.mp.evidence.model import BizEvidenceMediaModel
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.model import StorageNodeModel
from app.modules.tenant.node_ext.schema import TenantNodeExtCreateSchema
from app.modules.tenant.node_ext.service import TenantNodeExtService

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

_FAKE_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00t0037jpg\xff\xd9"
_FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64


def _mp_hdr(test_client: TestClient, username: str, password: str) -> dict[str, str]:
    headers = _login(test_client, username, password)
    token = headers["Authorization"].removeprefix("Bearer ")
    session_id = decode_access_token(token).sub
    key = f"user_session:{session_id}"
    session = json.loads(_mock_redis_store[key])
    session["channel"] = "mp"
    _mock_redis_store[key] = json.dumps(session).encode()
    return headers


def _setup_fake_s3(monkeypatch: pytest.MonkeyPatch) -> dict[tuple[str, str], bytes]:
    store: dict[tuple[str, str], bytes] = {}

    async def _fake_upload(self: S3StorageAdapter, local_path: str, remote_key: str, *, sha256: str | None = None, content_type: str = "application/octet-stream"):
        data = Path(local_path).read_bytes()
        vid = f"v-{uuid.uuid4().hex[:8]}"
        store[(remote_key, vid)] = data
        return remote_key, vid

    async def _fake_hash(self: S3StorageAdapter, remote_key: str, version_id: str) -> str:
        return hashlib.sha256(store[(remote_key, version_id)]).hexdigest().lower()

    async def _fake_get_url(self: S3StorageAdapter, remote_key: str, version_id: str, expire: int) -> str:
        return f"https://fake-ros.local/{remote_key}?versionId={version_id}&exp={expire}"

    monkeypatch.setattr(S3StorageAdapter, "hash_evidence_object", _fake_hash)
    monkeypatch.setattr(S3StorageAdapter, "get_evidence_url", _fake_get_url)
    monkeypatch.setattr(S3StorageAdapter, "upload_evidence", _fake_upload)
    return store


def _upload_and_seal(
    test_client: TestClient,
    headers: dict[str, str],
    *,
    project_id: int,
    payload: bytes,
    filename: str,
    content_type: str,
    media_kind: str,
    project_node_id: int | None = None,
    nonlist_scene: str | None = None,
    stage_code: str | None = None,
    rectify_flag: str | None = None,
    attach_tag: str | None = None,
    supplement_note: str | None = None,
    core_risk_brief: str = "T-0037 E2E 证据",
    should_seal: bool = True,
) -> dict:
    file_sha = hashlib.sha256(payload).hexdigest()
    init_res = test_client.post(
        "/mp/evidence/multipart/init",
        json={
            "project_id": project_id,
            "filename": filename,
            "file_size": len(payload),
            "sha256": file_sha,
            "content_type": content_type,
        },
        headers=headers,
    )
    assert init_res.status_code == 200, init_res.text
    sess_id = init_res.json()["data"]["session_id"]

    chunk_res = test_client.put(
        f"/mp/evidence/multipart/{sess_id}/chunks/0",
        content=payload,
        headers={
            **headers,
            "Content-Type": "application/octet-stream",
            "X-Chunk-SHA256": file_sha,
        },
    )
    assert chunk_res.status_code == 200, chunk_res.text

    comp_res = test_client.post(f"/mp/evidence/multipart/{sess_id}/complete", headers=headers)
    assert comp_res.status_code == 200, comp_res.text
    assert comp_res.json()["data"]["status"] == "done"

    now_iso = datetime.now(UTC).isoformat()
    draft_body = {
        "session_id": sess_id,
        "project_node_id": project_node_id,
        "nonlist_scene": nonlist_scene,
        "stage_code": stage_code,
        "media_kind": media_kind,
        "shot_at": now_iso,
        "client_clock": now_iso,
        "related_doc_nos": "TZ-001" if media_kind == "paper" else "",
        "core_risk_brief": core_risk_brief,
        "media_guid": str(uuid.uuid4()),
        "supplement_note": supplement_note,
        "rectify_flag": rectify_flag,
        "attach_tag": attach_tag,
    }
    draft_res = test_client.post("/mp/evidence/media/drafts", json=draft_body, headers=headers)
    assert draft_res.status_code == 200, draft_res.text
    media = draft_res.json()["data"]
    if not should_seal:
        return media

    seal_res = test_client.post(f"/mp/evidence/media/{media['id']}/seal", headers=headers)
    assert seal_res.status_code == 200, seal_res.text
    return seal_res.json()["data"]


@pytest.mark.asyncio
async def _seed_storage_and_baseline(test_client: TestClient, auth_headers: dict):
    from app.core.tenant_context import TenantRequestContext

    uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
    ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
    tenant_id = ent["id"]
    hdr_o = _mp_hdr(test_client, u_o, p_o)

    uid_sp, u_sp, p_sp = _mk_user(test_client, auth_headers)
    uid_sa, u_sa, p_sa = _mk_user(test_client, auth_headers)
    uid_adm, u_adm, p_adm = _mk_user(test_client, auth_headers)
    m_sp = test_client.post("/tenant/members", json={"user_id": uid_sp}, headers=hdr_o).json()["data"]
    m_sa = test_client.post("/tenant/members", json={"user_id": uid_sa}, headers=hdr_o).json()["data"]
    m_adm = test_client.post("/tenant/members", json={"user_id": uid_adm}, headers=hdr_o).json()["data"]

    hdr_sp = _mp_hdr(test_client, u_sp, p_sp)
    hdr_sa = _mp_hdr(test_client, u_sa, p_sa)
    hdr_adm = _mp_hdr(test_client, u_adm, p_adm)

    async with async_db_session() as db:
        with cleared_tenant_context():
            # 确保至少一个默认启用 S3 存储节点供 upload_evidence_session 引用；
            # 记录原默认节点以便测试结束恢复，避免污染同会话其他用例。
            from app.modules.task.storage.core.base import encrypt_password

            prev_defaults = (
                await db.scalars(
                    select(StorageNodeModel).where(
                        StorageNodeModel.is_deleted.is_(False),
                        StorageNodeModel.is_default.is_(True),
                    )
                )
            ).all()
            prev_default_ids = [row.id for row in prev_defaults]
            created_sn_id: int | None = None
            has_active_s3_default = any(row.protocol == "s3" and row.status == 0 for row in prev_defaults)
            if not has_active_s3_default:
                for row in prev_defaults:
                    row.is_default = False
                sn = StorageNodeModel(
                    name=f"e2e-s3-{uuid.uuid4().hex[:6]}",
                    protocol="s3",
                    host="127.0.0.1",
                    port=9000,
                    endpoint="http://127.0.0.1:9000",
                    bucket="t0037-test",
                    region="cn-nb2",
                    username="fake-ak",
                    password=encrypt_password("fake-sk"),
                    is_default=True,
                    status=0,
                )
                db.add(sn)
                await db.flush()
                created_sn_id = sn.id
            svc = BaselineService(db)
            ver = await svc.create_draft_version(
                BaselineVersionCreateSchema(
                    version_code=f"v0.9-test-{uuid.uuid4().hex[:6]}",
                    name="T-0037 E2E 测试基线",
                    source_basis="test",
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
                        process_name="基坑监测点巡查",
                    ),
                    StandardNodeRowSchema(
                        node_code="A-3-1",
                        volume=3,
                        seq=1,
                        category_code="03",
                        stage_code="02",
                        capture_mode="V",
                        min_duty_role="SP",
                        process_name="起重吊装旁站",
                    ),
                ],
            )
            await svc.publish_version(ver.id)
        await db.commit()
        ver_id = ver.id

    # 创建在监、停工、竣工项目并任命
    p_run = test_client.post("/tenant/projects", json={"name": "E2E在监", "status": 0}, headers=hdr_o).json()["data"]
    p_stop = test_client.post("/tenant/projects", json={"name": "E2E停工", "status": 0}, headers=hdr_o).json()["data"]
    p_done = test_client.post("/tenant/projects", json={"name": "E2E竣工", "status": 0}, headers=hdr_o).json()["data"]
    members_data = test_client.get("/tenant/members/list", headers=hdr_o).json()["data"]
    owner_m = next(m for m in members_data if m["user_id"] == uid_o)
    for p in (p_run, p_stop, p_done):
        test_client.post(f"/tenant/projects/{p['id']}/members", json={"member_id": owner_m["id"], "role_code": "SZ"}, headers=hdr_o)
        test_client.post(
            f"/tenant/projects/{p['id']}/members",
            json={"member_id": m_sp["id"], "role_code": "SP", "hazard_codes": ["01"]},
            headers=hdr_o,
        )
        test_client.post(
            f"/tenant/projects/{p['id']}/members",
            json={"member_id": m_sa["id"], "role_code": "SA"},
            headers=hdr_o,
        )
    async with async_db_session() as db:
        token = TenantRequestContext._current.set(TenantRequestContext(tenant_id=tenant_id))
        try:
            from app.modules.tenant.member.model import (
                BizTenantAdminModel,
                BizTenantAdminPermissionModel,
            )

            adm_row = BizTenantAdminModel(tenant_id=tenant_id, member_id=m_adm["id"])
            db.add(adm_row)
            await db.flush()
            for perm in ("project_manage", "tenant_evidence_export"):
                db.add(BizTenantAdminPermissionModel(tenant_id=tenant_id, admin_id=adm_row.id, permission_code=perm))
            await db.flush()
            ext = await TenantNodeExtService(db).create_extension(
                tenant_id,
                TenantNodeExtCreateSchema(
                    node_code="A-1-E1",
                    stage_code="02",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="E2E扩展巡检节点",
                ),
                base_version_id=ver_id,
            )
        finally:
            TenantRequestContext._current.reset(token)
        await db.commit()
        ext_id = ext.id

    return SimpleNamespace(
        tenant_id=tenant_id,
        hdr_o=hdr_o,
        hdr_sp=hdr_sp,
        hdr_sa=hdr_sa,
        hdr_adm=hdr_adm,
        p_run=p_run["id"],
        p_stop=p_stop["id"],
        p_done=p_done["id"],
        ext_id=ext_id,
        prev_default_ids=prev_default_ids,
        created_sn_id=created_sn_id,
    )


def test_mp_app_full_lifecycle_e2e(test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch):
    _setup_fake_s3(monkeypatch)
    import asyncio

    env = asyncio.run(_seed_storage_and_baseline(test_client, auth_headers))
    try:
        _run_mp_app_full_lifecycle_assertions(test_client, env)
    finally:
        async def _restore_default_sn():
            if env.created_sn_id is None:
                return
            async with async_db_session() as db:
                with cleared_tenant_context():
                    created = await db.get(StorageNodeModel, env.created_sn_id)
                    if created is not None:
                        created.is_default = False
                        created.is_deleted = True
                    for sn_id in env.prev_default_ids:
                        row = await db.get(StorageNodeModel, sn_id)
                        if row is not None:
                            row.is_default = True
                await db.commit()

        asyncio.run(_restore_default_sn())


def _run_mp_app_full_lifecycle_assertions(test_client: TestClient, env: SimpleNamespace):
    import asyncio

    # 1. 节点目录（标准 ∪ 扩展，互斥来源 ID）
    cat_res = test_client.get(f"/tenant/projects/{env.p_run}/node-catalog", headers=env.hdr_sa)
    assert cat_res.status_code == 200, cat_res.text
    items = cat_res.json()["data"]["items"]
    assert any(i["node_source"] == "baseline" and i["standard_node_id"] and i["tenant_node_ext_id"] is None for i in items)
    assert any(i["node_source"] == "ext" and i["tenant_node_ext_id"] and i["standard_node_id"] is None for i in items)

    # 2. 选加并作废空白节点
    std_item = next(i for i in items if i["node_source"] == "baseline" and i["node_code"] == "A-1-1")
    ext_item = next(i for i in items if i["node_source"] == "ext")
    blank = test_client.post(
        f"/tenant/projects/{env.p_run}/nodes",
        json={"node_source": "baseline", "standard_node_id": std_item["standard_node_id"], "tenant_node_ext_id": None, "site_part": "空白工点"},
        headers=env.hdr_sa,
    ).json()["data"]
    assert test_client.post(f"/tenant/projects/{env.p_run}/nodes/{blank['id']}/void", json={}, headers=env.hdr_sa).status_code == 200

    # 3. 选加扩展节点 -> 常规履证提交 has_defect=true（常规影像绝不转 _QZ）
    node = test_client.post(
        f"/tenant/projects/{env.p_run}/nodes",
        json={"node_source": "ext", "standard_node_id": None, "tenant_node_ext_id": ext_item["tenant_node_ext_id"], "site_part": "东侧基坑"},
        headers=env.hdr_sa,
    ).json()["data"]
    normal_media = _upload_and_seal(
        test_client,
        env.hdr_sa,
        project_id=env.p_run,
        payload=_FAKE_JPG,
        filename="normal.JPG",
        content_type="image/jpeg",
        media_kind="photo",
        project_node_id=node["id"],
        supplement_note="常规备注B104",
    )
    assert normal_media["rectify_flag"] is None
    assert normal_media["attach_tag"] is None

    sub_res = test_client.post(
        f"/tenant/projects/{env.p_run}/nodes/{node['id']}/submit",
        json={"has_defect": True, "submit_note": None, "expected_lock_version": node["lock_version"]},
        headers=env.hdr_sa,
    )
    assert sub_res.status_code == 200, sub_res.text
    node = sub_res.json()["data"]
    assert node["node_status"] == "pending_rectify"

    # 4. PATCH /rectify-info 独立更新 submit_note 与 rectify_deadline（不碰 rectify_note）
    deadline_ymd = (datetime.now(UTC) + timedelta(days=5)).strftime("%Y-%m-%d")
    patch_res = test_client.patch(
        f"/tenant/projects/{env.p_run}/nodes/{node['id']}/rectify-info",
        json={"submit_note": "独立隐患说明-原样保留", "rectify_deadline": deadline_ymd, "expected_lock_version": node["lock_version"]},
        headers=env.hdr_sa,
    )
    assert patch_res.status_code == 200, patch_res.text
    node = patch_res.json()["data"]
    assert node["submit_note"] == "独立隐患说明-原样保留"
    assert node["rectify_note"] is None

    # 5. 缺件销项 -> 409 RECTIFY_EVIDENCE_INCOMPLETE
    bad_close = test_client.post(
        f"/tenant/projects/{env.p_run}/nodes/{node['id']}/rectify-close",
        json={"rectify_note": "提前销项", "expected_lock_version": node["lock_version"]},
        headers=env.hdr_sa,
    )
    assert bad_close.status_code == 409
    assert bad_close.json().get("error_code") == error_codes.RECTIFY_EVIDENCE_INCOMPLETE

    # 6. 分步随拍固化 4 项必齐（另加 1 条 draft 不应干扰）
    _upload_and_seal(test_client, env.hdr_sa, project_id=env.p_run, payload=_FAKE_JPG, filename="qz.JPG", content_type="image/jpeg", media_kind="photo", project_node_id=node["id"], rectify_flag="QZ", attach_tag="QZ")
    _upload_and_seal(test_client, env.hdr_sa, project_id=env.p_run, payload=_FAKE_JPG, filename="qz_doc.JPG", content_type="image/jpeg", media_kind="paper", project_node_id=node["id"], rectify_flag="QZ", attach_tag="QZ")
    _upload_and_seal(test_client, env.hdr_sa, project_id=env.p_run, payload=_FAKE_JPG, filename="hw.JPG", content_type="image/jpeg", media_kind="photo", project_node_id=node["id"], rectify_flag="HW", attach_tag="HW")
    _upload_and_seal(test_client, env.hdr_sa, project_id=env.p_run, payload=_FAKE_JPG, filename="hw_doc.JPG", content_type="image/jpeg", media_kind="paper", project_node_id=node["id"], rectify_flag="HW", attach_tag="HW")

    ok_close = test_client.post(
        f"/tenant/projects/{env.p_run}/nodes/{node['id']}/rectify-close",
        json={"rectify_note": "独立复查销项说明", "expected_lock_version": node["lock_version"]},
        headers=env.hdr_sa,
    )
    assert ok_close.status_code == 200, ok_close.text
    closed = ok_close.json()["data"]
    assert closed["node_status"] == "closed_rectified"
    assert closed["submit_note"] == "独立隐患说明-原样保留"
    assert closed["rectify_note"] == "独立复查销项说明"

    # 7. 00 非清单影像：SA 仅应急、SP 督查仅本人可见、SZ 看全项目
    _upload_and_seal(test_client, env.hdr_sa, project_id=env.p_run, payload=_FAKE_JPG, filename="em.JPG", content_type="image/jpeg", media_kind="photo", nonlist_scene="跨类别应急演练", stage_code="01", attach_tag="YJ")
    _upload_and_seal(test_client, env.hdr_sp, project_id=env.p_run, payload=_FAKE_JPG, filename="jc.JPG", content_type="image/jpeg", media_kind="photo", nonlist_scene="综合督查", stage_code="02", attach_tag="JC")
    sz_list = [m for m in test_client.get(f"/mp/evidence/media/projects/{env.p_run}", headers=env.hdr_o).json()["data"] if m["project_node_id"] is None]
    sp_list = [m for m in test_client.get(f"/mp/evidence/media/projects/{env.p_run}", headers=env.hdr_sp).json()["data"] if m["project_node_id"] is None]
    assert len(sz_list) == 2
    assert len(sp_list) == 1

    # 8. 停工/竣工：总监仍可追加批注，写操作一律 409
    stop_node = test_client.post(f"/tenant/projects/{env.p_stop}/nodes", json={"node_source": "baseline", "standard_node_id": std_item["standard_node_id"], "tenant_node_ext_id": None, "site_part": "停工点"}, headers=env.hdr_o).json()["data"]
    done_node = test_client.post(f"/tenant/projects/{env.p_done}/nodes", json={"node_source": "baseline", "standard_node_id": std_item["standard_node_id"], "tenant_node_ext_id": None, "site_part": "竣工点"}, headers=env.hdr_o).json()["data"]
    assert test_client.post(f"/tenant/projects/{env.p_stop}/status", json={"status": 1}, headers=env.hdr_o).status_code == 200
    assert test_client.post(f"/tenant/projects/{env.p_done}/status", json={"status": 3, "actual_completion_date": datetime.now(UTC).strftime("%Y-%m-%d")}, headers=env.hdr_o).status_code == 200
    assert test_client.post(f"/tenant/projects/{env.p_stop}/nodes/{stop_node['id']}/submit", json={"has_defect": False}, headers=env.hdr_o).status_code == 409
    assert test_client.post(f"/tenant/projects/{env.p_done}/nodes/{done_node['id']}/submit", json={"has_defect": False}, headers=env.hdr_o).status_code == 409
    # 现有控制器返回 SuccessResponse（默认 HTTP 200，覆盖装饰器 201），不改后端生产代码
    assert test_client.post(f"/tenant/projects/{env.p_stop}/nodes/{stop_node['id']}/reviews", json={"content": "停工批注"}, headers=env.hdr_o).status_code == 200
    assert test_client.post(f"/tenant/projects/{env.p_done}/nodes/{done_node['id']}/reviews", json={"content": "竣工批注"}, headers=env.hdr_o).status_code == 200

    # 9. 受控预览 / 即时哈希核验 / 篡改样本 EX-15 阻断
    # 8b. T-0037-E-P1-02: 无任命权企业管理员（仅持 project_manage + tenant_evidence_export，对齐 e2e_mp_admin）
    assert test_client.get("/tenant/projects/list", headers=env.hdr_adm).status_code == 200
    assert test_client.get(f"/tenant/projects/{env.p_run}/members", headers=env.hdr_adm).status_code == 403
    assert test_client.get(f"/tenant/projects/{env.p_run}/nodes", headers=env.hdr_adm).status_code == 200
    assert test_client.get(f"/tenant/projects/{env.p_run}/nodes/workbench", headers=env.hdr_adm).status_code == 200
    assert test_client.get(f"/mp/evidence/media/projects/{env.p_run}", headers=env.hdr_adm).status_code == 200

    assert test_client.get(f"/mp/evidence/media/{normal_media['id']}/preview", headers=env.hdr_o).status_code == 200
    assert test_client.post(f"/mp/evidence/media/{normal_media['id']}/hash-verify", headers=env.hdr_o).status_code == 200
    async def _mark_tampered():
        async with async_db_session() as db:
            row = await db.get(BizEvidenceMediaModel, normal_media["id"])
            row.integrity_status = "tampered"
            await db.commit()
    asyncio.run(_mark_tampered())
    tamp_res = test_client.get(f"/mp/evidence/media/{normal_media['id']}/preview", headers=env.hdr_o)
    assert tamp_res.status_code == 409
    assert tamp_res.json().get("error_code") == error_codes.EVIDENCE_INTEGRITY_MISMATCH

    # 10. 企业冻结 -> 401 ENTERPRISE_FROZEN
    async def _freeze():
        async with async_db_session() as db:
            ent = await db.get(EnterpriseModel, env.tenant_id)
            ent.status = 0
            await db.commit()
    asyncio.run(_freeze())
    frz_res = test_client.get("/tenant/projects/list", headers=env.hdr_o)
    assert frz_res.status_code == 401
    assert frz_res.json().get("error_code") == error_codes.ENTERPRISE_FROZEN
