"""T-0036 B3-B 合规出证、法定台账导出、归档包与到期销毁及双端前置 3 接口专项回归。

覆盖 DoD #1 ~ #10：
- 迁移单头、MySQL 64 字符标识符上限校验；
- DoD #1：四维检索（B002 01~11+00 / B003 / B005 / 8 类履职标签 / 关键字段 / 分页）、B009↔B011/文件名双向追溯与角色裁剪；
- DoD #2：5-Sheet 法定履约台账 .xlsx 导出（18/9/9/12/11 列、10 项表头补填不改建项表、防公式注入、no-store、审计、SA/无出证权管理员 403、SP 仅导所绑类）；
- DoD #3：异步归档 ZIP（B304 六段目录、99_竣工归档总索引 双总表、hazardClosedCount 按 project_node_id 去重、篡改 SHA256 阻断与高危审计、单件原件合规下载）；
- DoD #4：四档留存判定与 has_defect 风险节点全量永久保底、未竣工/未满期硬拒、受控逻辑销毁（审批单+密码二次校验+脱敏留痕+附件可下载+零云端删除/解锁）；
- DoD #5：隐患销项服务端 4 项齐件校验（缺任意 1 项及草稿/软删返回 409 并明示缺项）；
- DoD #6：pending_rectify 态 PATCH /rectify-info（乐观锁、单字段局部更新、禁碰 rectify_note、角色拦截、东八区 23:59:59 归一化）；
- DoD #7：GET /node-catalog（标准与扩展互斥来源 ID、SZ 全量 / SP 所绑类 / SA 仅 SA / 未任命管理员 403）。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
from conftest import _mock_redis_store
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_tenant_platform_api import _login, _mk_user, _provision

from app.common import error_codes
from app.core.database import async_db_session
from app.core.security import decode_access_token
from app.core.tenant_context import cleared_tenant_context
from app.modules.mp.evidence.model import BizEvidenceMediaModel, BizEvidenceUploadSessionModel
from app.modules.platform.member.model import PlatIdentityAuditModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.system.log.model import OperationLogModel
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.model import StorageNodeModel
from app.modules.tenant.compliance.helpers import _CN_TZ, add_years_safe, sanitize_excel_cell
from app.modules.tenant.compliance.model import BizEvidenceArchiveJobModel, BizEvidenceDisposalRecordModel
from app.modules.tenant.node_ext.schema import TenantNodeExtCreateSchema
from app.modules.tenant.node_ext.service import ProjectBaselineLockService, TenantNodeExtService
from app.modules.tenant.project.model import BizProjectModel

pytest_plugins = ["test_tenant_platform_api", "test_tenant_isolation"]

_FAKE_PDF = b"%PDF-1.4\n%approval-scan-test\n%%EOF\n"
_FAKE_JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00fakejpgdata"


def _mp_hdr(test_client: TestClient, username: str, password: str) -> dict[str, str]:
    headers = _login(test_client, username, password)
    token = headers["Authorization"].removeprefix("Bearer ")
    session_id = decode_access_token(token).sub
    key = f"user_session:{session_id}"
    session = json.loads(_mock_redis_store[key])
    session["channel"] = "mp"
    _mock_redis_store[key] = json.dumps(session).encode()
    return headers


def _setup_fake_s3_store(monkeypatch: pytest.MonkeyPatch) -> tuple[dict[tuple[str, str], bytes], list[str]]:
    """内存模拟 S3 只读拉流，同时记录任何违禁删除/解锁调用。"""
    objects: dict[tuple[str, str], bytes] = {}
    forbidden_calls: list[str] = []

    async def _fake_download(self: S3StorageAdapter, remote_key: str, version_id: str, dest_path: str) -> str:
        payload = objects.get((remote_key, version_id))
        if payload is None:
            raise FileNotFoundError(f"missing fake object: {remote_key}@{version_id}")
        Path(dest_path).write_bytes(payload)
        return hashlib.sha256(payload).hexdigest().lower()

    async def _fake_hash(self: S3StorageAdapter, remote_key: str, version_id: str) -> str:
        payload = objects[(remote_key, version_id)]
        return hashlib.sha256(payload).hexdigest().lower()

    async def _fake_get_url(self: S3StorageAdapter, remote_key: str, version_id: str, expire: int) -> str:
        return f"https://fake-ros.local/{remote_key}?versionId={version_id}&exp={expire}"

    def _forbid_call(name: str):
        def _boom(*_args, **_kwargs):
            forbidden_calls.append(name)
            raise AssertionError(f"T-0036 严禁调用云端高权操作: {name}")

        return _boom

    monkeypatch.setattr(S3StorageAdapter, "download_evidence_object", _fake_download)
    monkeypatch.setattr(S3StorageAdapter, "hash_evidence_object", _fake_hash)
    monkeypatch.setattr(S3StorageAdapter, "get_evidence_url", _fake_get_url)
    monkeypatch.setattr(S3StorageAdapter, "_sync_delete", _forbid_call("_sync_delete"))
    monkeypatch.setattr(S3StorageAdapter, "_sync_delete_dir", _forbid_call("_sync_delete_dir"))
    return objects, forbidden_calls


def _bootstrap_env(test_client: TestClient, auth_headers: dict) -> SimpleNamespace:
    uid_o, u_o, p_o = _mk_user(test_client, auth_headers)
    ent = _provision(test_client, auth_headers, admin_user_id=uid_o)
    hdr_o = _login(test_client, u_o, p_o)

    # 创建两类企业管理员：仅 project_member_assign（无出证权）与获 tenant_evidence_export
    uid_adm_noexp, u_adm_noexp, p_adm_noexp = _mk_user(test_client, auth_headers)
    m_adm_noexp = test_client.post("/tenant/members", json={"user_id": uid_adm_noexp}, headers=hdr_o).json()["data"]
    assert (
        test_client.post(
            "/tenant/admins",
            json={"member_id": m_adm_noexp["id"], "permissions": ["project_member_assign"]},
            headers=hdr_o,
        ).status_code
        < 300
    )

    uid_adm_exp, u_adm_exp, p_adm_exp = _mk_user(test_client, auth_headers)
    m_adm_exp = test_client.post("/tenant/members", json={"user_id": uid_adm_exp}, headers=hdr_o).json()["data"]
    assert (
        test_client.post(
            "/tenant/admins",
            json={"member_id": m_adm_exp["id"], "permissions": ["tenant_evidence_export"]},
            headers=hdr_o,
        ).status_code
        < 300
    )

    people: dict[str, SimpleNamespace] = {}
    for key, role_code, hazards in (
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
            member_id=member["id"],
            emp_no=member["emp_no"],
            role_code=role_code,
            hazards=hazards,
            hdr=_login(test_client, uname, pwd),
            hdr_mp=_mp_hdr(test_client, uname, pwd),
        )

    prj = test_client.post(
        "/tenant/projects",
        json={
            "name": "T0036合规测试工程",
            "status": 0,
            "owner_org_name": "=HYPERLINK(\"http://evil\",\"建设单位\")",
            "general_contractor_name": "+总包单位",
        },
        headers=hdr_o,
    ).json()["data"]
    pid = prj["id"]
    pcode = prj["project_code"]

    for person in people.values():
        payload: dict = {"member_id": person.member_id, "role_code": person.role_code}
        if person.hazards:
            payload["hazard_codes"] = person.hazards
        r = test_client.post(f"/tenant/projects/{pid}/members", json=payload, headers=hdr_o)
        assert r.status_code < 300, r.text

    # 准备基线版本（含 01 准备/02 过程/03 验收、V/P、SA/SP/SZ）+ 1 条扩展节点
    vcode = f"t0036-{uuid.uuid4().hex[:8]}"

    async def _prep_baseline_and_storage() -> tuple[int, dict[str, int], int, int]:
        async with async_db_session() as db:
            svc = BaselineService(db)
            draft = await svc.create_draft_version(BaselineVersionCreateSchema(version_code=vcode, name="T0036 基线"))
            rows = [
                ("A-1-1", 1, 1, "01", "01", "P", "SA", "专项施工方案审查"),
                ("A-1-2", 1, 2, "01", "02", "P", "SA", "深基坑开挖旁站与巡视"),
                ("A-1-3", 1, 3, "01", "02", "V", "SP", "基坑监测预警与应急处置"),
                ("A-1-4", 1, 4, "01", "03", "P", "SZ", "基坑支护工程验收"),
                ("A-3-1", 3, 1, "03", "02", "P", "SP", "起重机械安装材料验收"),
            ]
            await svc.import_nodes(
                draft.id,
                [
                    StandardNodeRowSchema(
                        node_code=nc,
                        volume=vol,
                        seq=seq,
                        category_code=cat,
                        stage_code=stg,
                        capture_mode=cm,
                        min_duty_role=duty,
                        process_name=pname,
                    )
                    for nc, vol, seq, cat, stg, cm, duty, pname in rows
                ],
            )
            await svc.publish_version(draft.id)
            std_nodes = await svc.list_nodes(draft.id)
            std_map = {n.node_code: n.id for n in std_nodes}

            await ProjectBaselineLockService(db).lock(ent["id"], pid, draft.id)

            ext = await TenantNodeExtService(db).create_extension(
                ent["id"],
                TenantNodeExtCreateSchema(
                    node_code="A-1-E1",
                    stage_code="02",
                    capture_mode="P",
                    min_duty_role="SA",
                    process_name="企业自定义基坑人员核验",
                ),
                base_version_id=draft.id,
            )

            # 创建默认 S3 存储节点供下载/归档读取
            from app.modules.task.storage.core.base import encrypt_password

            storage = StorageNodeModel(
                name=f"t0036-s3-{uuid.uuid4().hex[:6]}",
                protocol="s3",
                host="127.0.0.1",
                port=9000,
                endpoint="http://127.0.0.1:9000",
                bucket="t0036-test",
                region="cn-nb2",
                username="fake-ak",
                password=encrypt_password("fake-sk"),
                is_default=True,
                status=0,
            )
            db.add(storage)
            await db.flush()
            await db.commit()
            return draft.id, std_map, ext.id, storage.id

    ver_id, std_map, ext_id, storage_id = asyncio.run(_prep_baseline_and_storage())

    return SimpleNamespace(
        tenant_id=ent["id"],
        project_id=pid,
        project_code=pcode,
        version_id=ver_id,
        std_map=std_map,
        ext_id=ext_id,
        storage_id=storage_id,
        owner=SimpleNamespace(uid=uid_o, username=u_o, password=p_o, hdr=hdr_o),
        adm_noexp=SimpleNamespace(uid=uid_adm_noexp, hdr=_login(test_client, u_adm_noexp, p_adm_noexp)),
        adm_exp=SimpleNamespace(
            uid=uid_adm_exp,
            username=u_adm_exp,
            password=p_adm_exp,
            hdr=_login(test_client, u_adm_exp, p_adm_exp),
        ),
        **people,
    )


def _insert_media(
    *,
    env: SimpleNamespace,
    fake_objects: dict[tuple[str, str], bytes],
    project_node_id: int | None,
    category_code: str,
    stage_code: str,
    node_code: str,
    capture_mode: str,
    media_kind: str,
    creator_uid: int,
    emp_no: str,
    payload: bytes,
    related_doc_nos: str = "",
    core_risk_brief: str = "常规履证",
    site_location_desc: str = "1#基坑东侧",
    rectify_flag: str | None = None,
    attach_tag: str | None = None,
    nonlist_scene: str | None = None,
    is_accident: bool = False,
    supervision_inspect_no: str | None = None,
    status: str = "sealed",
    is_deleted: bool = False,
    seq: int = 1,
) -> SimpleNamespace:
    async def _do() -> SimpleNamespace:
        async with async_db_session() as db:
            sid = uuid.uuid4().hex
            ext = ".mp4" if media_kind == "video" else ".jpg"
            sha = hashlib.sha256(payload).hexdigest().lower()
            ver = f"ver-{sid[:12]}"
            obj_key = f"evidence/{env.tenant_id}/{env.project_id}/{sid}{ext}"
            fake_objects[(obj_key, ver)] = payload
            now = datetime.now(UTC).replace(microsecond=123000)

            session = BizEvidenceUploadSessionModel(
                tenant_id=env.tenant_id,
                project_id=env.project_id,
                storage_node_id=env.storage_id,
                filename=f"raw_{sid[:8]}{ext}",
                normalized_ext=ext,
                file_size=len(payload),
                sha256=sha,
                content_type="video/mp4" if media_kind == "video" else "image/jpeg",
                chunk_size=len(payload),
                total_chunks=1,
                temp_path=f"/tmp/fake_{sid}{ext}",
                status="done",
                expires_at=now + timedelta(hours=24),
                remote_key=obj_key,
                remote_version_id=ver,
                legal_hold_status="pending",
                created_id=creator_uid,
                updated_id=creator_uid,
            )
            db.add(session)
            await db.flush()

            tag_suffix = f"_{attach_tag}" if attach_tag else ""
            if category_code == "00":
                sub_dir = nonlist_scene or "跨类别应急演练"
                filename = f"{env.project_code}_00_{stage_code}_T-00_{capture_mode}_20261226101500123-{seq:02d}{tag_suffix}{ext.upper()}"
                relpath = f"{env.project_code}/00_非清单影像/{sub_dir}/20261226/{media_kind}/{filename}"
            else:
                filename = f"{env.project_code}_{category_code}_{stage_code}_{node_code}_{capture_mode}_20261226101500123-{seq:02d}{tag_suffix}{ext.upper()}"
                relpath = f"{env.project_code}/{category_code}_CAT/{stage_code}_STG/20261226/{media_kind}/{filename}"

            guid = str(uuid.uuid4())
            media = BizEvidenceMediaModel(
                tenant_id=env.tenant_id,
                project_id=env.project_id,
                project_node_id=project_node_id,
                upload_session_id=session.id,
                object_key=obj_key,
                version_id=ver,
                status=status,
                integrity_status="unchecked",
                lock_status="pending",
                project_code=env.project_code,
                category_code=category_code,
                stage_code=stage_code,
                node_code=node_code,
                capture_mode=capture_mode,
                media_kind=media_kind,
                shot_at=now,
                shooter_emp_no=emp_no,
                related_doc_nos=related_doc_nos,
                core_risk_brief=core_risk_brief,
                media_guid=guid,
                site_location_desc=site_location_desc,
                rectify_flag=rectify_flag,
                supervision_inspect_no=supervision_inspect_no,
                sha256=sha,
                attested_at=now if status == "sealed" else None,
                uploader_emp_no=emp_no,
                storage_path=relpath,
                nonlist_scene=nonlist_scene,
                attach_tag=attach_tag,
                is_accident=is_accident,
                created_id=creator_uid,
                updated_id=creator_uid,
                is_deleted=is_deleted,
            )
            db.add(media)
            await db.flush()
            await db.commit()
            return SimpleNamespace(
                id=media.id,
                guid=guid,
                sha256=sha,
                object_key=obj_key,
                version_id=ver,
                storage_path=relpath,
                filename=filename,
            )

    return asyncio.run(_do())


def _add_node(test_client: TestClient, env: SimpleNamespace, hdr: dict, source: str, target_id: int, site_part: str) -> dict:
    payload: dict = {"node_source": source, "site_part": site_part}
    if source == "baseline":
        payload["standard_node_id"] = target_id
    else:
        payload["tenant_node_ext_id"] = target_id
    r = test_client.post(f"/tenant/projects/{env.project_id}/nodes", json=payload, headers=hdr)
    assert r.status_code < 300, r.text
    return r.json()["data"]


def test_t0036_schema_identifiers_and_formula_guard(tmp_path: Path) -> None:
    """新表全部 MySQL 标识符不超过 64 字符、单头迁移往返正常，且公式注入转义覆盖 =,+,-,@,\\t,\\r。"""
    import importlib.util

    import sqlalchemy as sa
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    from app.config.path_conf import BASE_DIR
    from app.core.base_model import MappedBase

    for model in (BizEvidenceArchiveJobModel, BizEvidenceDisposalRecordModel):
        tbl = model.__table__
        assert len(tbl.name) <= 64
        for idx in tbl.indexes:
            assert len(idx.name) <= 64, idx.name
        for c in tbl.constraints:
            if c.name:
                assert len(c.name) <= 64, c.name

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "app" / "alembic"))
    assert ScriptDirectory.from_config(cfg).get_heads() == ["b0c1d2e3f4a5"]

    mig_path = BASE_DIR / "app" / "alembic" / "versions" / "2026_12_26_1000_b0c1d2e3f4a5.py"
    spec = importlib.util.spec_from_file_location("t0036_mig", mig_path)
    assert spec and spec.loader
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    assert mig.revision == "b0c1d2e3f4a5"
    assert mig.down_revision == "a9b0c1d2e3f4"

    engine = sa.create_engine(f"sqlite:///{tmp_path / 't0036_mig.db'}")
    try:
        with engine.begin() as conn:
            deps = [
                t
                for t in MappedBase.metadata.sorted_tables
                if t.name not in {"biz_evidence_archive_job", "biz_evidence_disposal_record"}
            ]
            MappedBase.metadata.create_all(conn, tables=deps)
            with Operations.context(MigrationContext.configure(conn)):
                mig.upgrade()
            names_up = set(sa.inspect(conn).get_table_names())
            assert {"biz_evidence_archive_job", "biz_evidence_disposal_record"} <= names_up
            with Operations.context(MigrationContext.configure(conn)):
                mig.downgrade()
            names_down = set(sa.inspect(conn).get_table_names())
            assert not ({"biz_evidence_archive_job", "biz_evidence_disposal_record"} & names_down)
    finally:
        engine.dispose()

    for raw in ("=SUM(A1:A2)", "+1+1", "-2", "@cmd", "\t=1", "\r=1", "  =1"):
        assert str(sanitize_excel_cell(raw)).startswith("'"), raw
    assert sanitize_excel_cell("正常文本") == "正常文本"
    assert sanitize_excel_cell(42) == 42


def test_t0036_pre_fe_three_apis(test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    """覆盖 DoD #5（4 项齐件校验）、#6（rectify-info 受控更新）与 #7（node-catalog 互斥 ID 与角色裁剪）。"""
    fake_objects, _ = _setup_fake_s3_store(monkeypatch)
    env = _bootstrap_env(test_client, auth_headers)

    # ── DoD #7：node-catalog（标准与扩展互斥 + 角色裁剪 + 未任命管理员 403）──
    assert test_client.get(f"/tenant/projects/{env.project_id}/node-catalog", headers=env.adm_noexp.hdr).status_code == 403
    cat_sz = test_client.get(f"/tenant/projects/{env.project_id}/node-catalog", headers=env.sz.hdr)
    assert cat_sz.status_code == 200, cat_sz.text
    sz_items = cat_sz.json()["data"]["items"]
    baseline_items = [x for x in sz_items if x["node_source"] == "baseline"]
    ext_items = [x for x in sz_items if x["node_source"] == "ext"]
    assert baseline_items and ext_items
    for it in baseline_items:
        assert it["standard_node_id"] is not None and it["tenant_node_ext_id"] is None
    for it in ext_items:
        assert it["tenant_node_ext_id"] is not None and it["standard_node_id"] is None

    sp_items = test_client.get(f"/tenant/projects/{env.project_id}/node-catalog", headers=env.sp.hdr).json()["data"]["items"]
    assert sp_items and all(x["category_code"] == "01" for x in sp_items)
    assert any(x["node_code"] == "A-1-E1" and x["selectable"] is True for x in sp_items)
    assert any(x["node_code"] == "A-1-4" and x["selectable"] is False for x in sp_items)

    sa_items = test_client.get(f"/tenant/projects/{env.project_id}/node-catalog", headers=env.sa1.hdr).json()["data"]["items"]
    assert sa_items and all(x["min_duty_role"] == "SA" for x in sa_items)
    assert {x["node_code"] for x in sa_items} == {"A-1-1", "A-1-2", "A-1-E1"}

    # ── DoD #6：pending_rectify 态 rectify-info 受控更新 ──
    n1 = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-2"], "1#基坑西侧")
    nid = n1["id"]
    # 非 pending_rectify 态拒绝
    assert (
        test_client.patch(
            f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
            json={"submit_note": "提前改", "expected_lock_version": n1["lock_version"]},
            headers=env.sz.hdr,
        ).status_code
        == 409
    )

    sub = test_client.post(
        f"/tenant/projects/{env.project_id}/nodes/{nid}/submit",
        json={"has_defect": True, "submit_note": "初始隐患", "rectify_deadline": "2026-12-28"},
        headers=env.sa1.hdr_mp,
    )
    assert sub.status_code == 200, sub.text
    ver = sub.json()["data"]["lock_version"]

    # 禁传 rectify_note（extra=forbid -> 422）与 >500 字 -> 422
    assert (
        test_client.patch(
            f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
            json={"submit_note": "x", "rectify_note": "越权改", "expected_lock_version": ver},
            headers=env.sa1.hdr,
        ).status_code
        == 422
    )
    assert (
        test_client.patch(
            f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
            json={"submit_note": "x" * 501, "expected_lock_version": ver},
            headers=env.sa1.hdr,
        ).status_code
        == 422
    )
    # 跨人 SA 禁止更新（403）
    assert (
        test_client.patch(
            f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
            json={"submit_note": "越权", "expected_lock_version": ver},
            headers=env.sa2.hdr,
        ).status_code
        == 403
    )
    # 仅改 submit_note，rectify_deadline 不被清空且 rectify_note 仍为空
    u1 = test_client.patch(
        f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
        json={"submit_note": "补充隐患细节", "expected_lock_version": ver},
        headers=env.sa1.hdr,
    )
    assert u1.status_code == 200, u1.text
    d1 = u1.json()["data"]
    assert d1["submit_note"] == "补充隐患细节"
    assert d1["rectify_deadline"] == "2026-12-28 23:59:59"
    assert d1["rectify_note"] is None
    assert d1["lock_version"] == ver + 1

    # 旧 lock_version 冲突 -> 409
    assert (
        test_client.patch(
            f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
            json={"rectify_deadline": "2026-12-30", "expected_lock_version": ver},
            headers=env.sa1.hdr,
        ).status_code
        == 409
    )
    # 仅改 rectify_deadline，YYYY-MM-DD 归一至东八区 23:59:59
    u2 = test_client.patch(
        f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-info",
        json={"rectify_deadline": "2026-12-31", "expected_lock_version": ver + 1},
        headers=env.sp.hdr,
    )
    assert u2.status_code == 200, u2.text
    assert u2.json()["data"]["submit_note"] == "补充隐患细节"
    assert u2.json()["data"]["rectify_deadline"] == "2026-12-31 23:59:59"

    # ── DoD #5：隐患销项服务端 4 项齐件校验 ──
    # 1) 缺全部 4 项 -> 409 RECTIFY_EVIDENCE_INCOMPLETE
    r0 = test_client.post(
        f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-close",
        json={"rectify_note": "尝试直接销项"},
        headers=env.sa1.hdr_mp,
    )
    assert r0.status_code == 409
    assert r0.json()["error_code"] == error_codes.RECTIFY_EVIDENCE_INCOMPLETE

    # 2) draft 或软删不计入；陆续补齐 3 项仍缺第 4 项
    _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=nid, category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="photo", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"draft-qz", rectify_flag="QZ", attach_tag="QZ", status="draft", seq=1,
    )
    _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=nid, category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="photo", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"del-qz", rectify_flag="QZ", attach_tag="QZ", is_deleted=True, seq=2,
    )
    for idx, (kind, flag) in enumerate((("photo", "QZ"), ("paper", "QZ"), ("video", "HW")), start=3):
        _insert_media(
            env=env, fake_objects=fake_objects, project_node_id=nid, category_code="01", stage_code="02",
            node_code="A-1-2", capture_mode="P", media_kind=kind, creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
            payload=f"ok-{idx}".encode(), rectify_flag=flag, attach_tag=flag, seq=idx,
        )
    r_miss = test_client.post(
        f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-close",
        json={"rectify_note": "缺回复单"},
        headers=env.sa1.hdr_mp,
    )
    assert r_miss.status_code == 409
    assert r_miss.json()["error_code"] == error_codes.RECTIFY_EVIDENCE_INCOMPLETE
    assert "paper+HW" in r_miss.json()["msg"]

    # 3) 补齐第 4 项 paper+HW → 放行 closed_rectified 且 submit_note 保持原样
    _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=nid, category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="paper", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"hw-paper", rectify_flag="HW", attach_tag="HW", related_doc_nos="B.0.9-001", seq=6,
    )
    r_ok = test_client.post(
        f"/tenant/projects/{env.project_id}/nodes/{nid}/rectify-close",
        json={"rectify_note": "四项齐备复查销项"},
        headers=env.sa1.hdr_mp,
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["data"]["node_status"] == "closed_rectified"
    assert r_ok.json()["data"]["submit_note"] == "补充隐患细节"
    assert r_ok.json()["data"]["rectify_note"] == "四项齐备复查销项"


def test_t0036_search_trace_and_statutory_excel_export(
    test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """覆盖 DoD #1（四维检索与双向追溯）与 DoD #2（5-Sheet .xlsx 导出、公式防注入、SA 403）。"""
    fake_objects, _ = _setup_fake_s3_store(monkeypatch)
    env = _bootstrap_env(test_client, auth_headers)

    n_01 = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-2"], "1#基坑")
    n_03 = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-3-1"], "1#塔吊")
    m_01 = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_01["id"], category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="paper", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"m01-data", related_doc_nos="A.0.3-001", core_risk_brief="=cmd|' /C calc'!A0", seq=1,
    )
    _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_03["id"], category_code="03", stage_code="02",
        node_code="A-3-1", capture_mode="P", media_kind="photo", creator_uid=env.sa2.uid, emp_no=env.sa2.emp_no,
        payload=b"m03-data", related_doc_nos="B.0.1-009", core_risk_brief="材料进场核验", seq=2,
    )
    m_00_sz = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=None, category_code="00", stage_code="02",
        node_code="T-00", capture_mode="P", media_kind="photo", creator_uid=env.sz.uid, emp_no=env.sz.emp_no,
        payload=b"m00-sz", nonlist_scene="综合督查", attach_tag="JC", supervision_inspect_no="JC-2026-01", seq=3,
    )
    m_00_sp = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=None, category_code="00", stage_code="02",
        node_code="T-00", capture_mode="P", media_kind="photo", creator_uid=env.sp.uid, emp_no=env.sp.emp_no,
        payload=b"m00-sp", nonlist_scene="跨类别应急演练", attach_tag="YJ", seq=4,
    )

    # 权限裁剪：仅持 project_member_assign 管理员 403
    assert test_client.get(f"/tenant/projects/{env.project_id}/compliance/evidence/search", headers=env.adm_noexp.hdr).status_code == 403
    # SZ/Owner/export_admin 看全部 4 份
    sz_all = test_client.get(f"/tenant/projects/{env.project_id}/compliance/evidence/search", headers=env.sz.hdr).json()["data"]
    assert sz_all["total"] == 4
    # SP 看绑类 01 + 自己提交的 00（看不到 03 与 SZ 的 00）
    sp_ids = {
        x["id"]
        for x in test_client.get(f"/tenant/projects/{env.project_id}/compliance/evidence/search", headers=env.sp.hdr).json()["data"]["items"]
    }
    assert sp_ids == {m_01.id, m_00_sp.id}
    assert m_00_sz.id not in sp_ids
    # SA1 仅看本人
    sa1_ids = {
        x["id"]
        for x in test_client.get(f"/tenant/projects/{env.project_id}/compliance/evidence/search", headers=env.sa1.hdr).json()["data"]["items"]
    }
    assert sa1_ids == {m_01.id}

    # 四维标签过滤（材料验收命中 03 节点，应急命中 00）
    tag_mat = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/evidence/search",
        params={"duty_tag": "材料验收"},
        headers=env.adm_exp.hdr,
    ).json()["data"]
    assert tag_mat["total"] == 1 and tag_mat["items"][0]["category_code"] == "03"

    # B009 -> 影像，B011/文件名 -> 反向查单据与工号
    t_doc = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/evidence/trace",
        params={"mode": "doc", "query": "A.0.3-001"},
        headers=env.sz.hdr,
    ).json()["data"]
    assert t_doc["matched_count"] == 1 and t_doc["items"][0]["id"] == m_01.id
    t_media = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/evidence/trace",
        params={"mode": "media", "query": m_01.guid},
        headers=env.sz.hdr,
    ).json()["data"]
    assert t_media["matched_count"] == 1 and t_media["items"][0]["related_doc_nos"] == "A.0.3-001"
    assert t_media["items"][0]["shooter_emp_no"] == env.sa1.emp_no

    # ── DoD #2：5-Sheet Excel 导出权限、列数与公式防注入 ──
    assert test_client.post(f"/tenant/projects/{env.project_id}/compliance/statutory-ledger/export", json={}, headers=env.sa1.hdr).status_code == 403
    assert test_client.post(f"/tenant/projects/{env.project_id}/compliance/statutory-ledger/export", json={}, headers=env.adm_noexp.hdr).status_code == 403

    exp_res = test_client.post(
        f"/tenant/projects/{env.project_id}/compliance/statutory-ledger/export",
        json={"subcontractor_unit": "@测试分包", "director_reg_no": "REG-001"},
        headers=env.owner.hdr,
    )
    assert exp_res.status_code == 200
    assert exp_res.headers.get("cache-control") == "no-store"
    wb = openpyxl.load_workbook(BytesIO(exp_res.content))
    assert len(wb.sheetnames) == 5
    expected_cols = [18, 9, 9, 12, 11]
    for idx, ws in enumerate(wb.worksheets):
        headers = [ws.cell(row=5, column=c).value for c in range(1, expected_cols[idx] + 1)]
        assert all(headers)
        assert ws.cell(row=5, column=expected_cols[idx] + 1).value is None
    # 检查公式注入已被单引号转义
    assert str(wb.worksheets[0].cell(row=2, column=6).value).startswith("'=")  # 建设单位 =HYPERLINK...
    assert str(wb.worksheets[0].cell(row=2, column=8).value).startswith("'+")  # 总包单位 +总包单位
    assert str(wb.worksheets[0].cell(row=2, column=10).value).startswith("'@")  # 补填分包 @测试分包
    assert "SZ" in str(wb.worksheets[3].cell(row=5, column=7).value)

    # 确认补填不会回写第一段 biz_project 表
    async def _check_project_untouched() -> None:
        async with async_db_session() as db:
            with cleared_tenant_context():
                prj = await db.get(BizProjectModel, env.project_id)
                assert prj is not None and prj.owner_org_name.startswith("=HYPERLINK")

    asyncio.run(_check_project_untouched())

    # SP 仅导出自己负责类别 01（不泄露 03）
    sp_exp = test_client.post(f"/tenant/projects/{env.project_id}/compliance/statutory-ledger/export", json={}, headers=env.sp.hdr)
    assert sp_exp.status_code == 200
    wb_sp = openpyxl.load_workbook(BytesIO(sp_exp.content))
    cats = [wb_sp.worksheets[0].cell(row=r, column=3).value for r in range(6, wb_sp.worksheets[0].max_row + 1)]
    assert cats and all(str(c).startswith("01") for c in cats)


def test_t0036_archive_zip_dedup_tamper_and_single_download(
    test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """覆盖 DoD #3：B304 六段目录、99_竣工归档总索引、hazardClosedCount 去重、篡改阻断与单件原件下载。"""
    fake_objects, forbidden = _setup_fake_s3_store(monkeypatch)
    env = _bootstrap_env(test_client, auth_headers)

    n = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-2"], "1#基坑")
    assert (
        test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n['id']}/submit",
            json={"has_defect": True, "submit_note": "隐患整改"},
            headers=env.sa1.hdr_mp,
        ).status_code
        == 200
    )
    media_objs = []
    for idx, (kind, flag) in enumerate((("photo", "QZ"), ("paper", "QZ"), ("photo", "HW"), ("paper", "HW")), start=1):
        media_objs.append(
            _insert_media(
                env=env, fake_objects=fake_objects, project_node_id=n["id"], category_code="01", stage_code="02",
                node_code="A-1-2", capture_mode="P", media_kind=kind, creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
                payload=f"content-{idx}".encode(), rectify_flag=flag, attach_tag=flag,
                core_risk_brief="=SUM(1,2)" if idx == 1 else "正常说明", seq=idx,
            )
        )
    assert (
        test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n['id']}/rectify-close",
            json={"rectify_note": "销项"},
            headers=env.sa1.hdr_mp,
        ).status_code
        == 200
    )

    # 创建异步归档任务（TestClient 会在响应完成时运行 BackgroundTasks）
    r_job = test_client.post(
        f"/tenant/projects/{env.project_id}/compliance/archive-jobs",
        json={"category_scope": "ALL", "include_statutory_tables": True},
        headers=env.sz.hdr,
    )
    assert r_job.status_code == 202, r_job.text
    job_id = r_job.json()["data"]["id"]

    j_detail = test_client.get(f"/tenant/projects/{env.project_id}/compliance/archive-jobs/{job_id}", headers=env.sz.hdr).json()["data"]
    assert j_detail["status"] == "completed"
    assert j_detail["total_objects"] == 4 and j_detail["tampered_count"] == 0
    assert "package_path" not in j_detail

    dl = test_client.get(f"/tenant/projects/{env.project_id}/compliance/archive-jobs/{job_id}/download", headers=env.sz.hdr)
    assert dl.status_code == 200 and dl.headers.get("cache-control") == "no-store"

    with zipfile.ZipFile(BytesIO(dl.content)) as zf:
        names = zf.namelist()
        for m in media_objs:
            assert m.storage_path in names
        special_name = next(x for x in names if "99_竣工归档总索引/" in x and "专项证据分表" in x)
        master_name = next(x for x in names if "99_竣工归档总索引/" in x and "索引总表" in x)
        ws_special = openpyxl.load_workbook(BytesIO(zf.read(special_name))).active
        # 1 个节点挂 4 张媒体：hazardClosedCount 必须去重为 1，严禁累加为 4！
        assert ws_special.cell(row=2, column=6).value == 1
        ws_master = openpyxl.load_workbook(BytesIO(zf.read(master_name))).active
        assert str(ws_master.cell(row=2, column=8).value).startswith("'=")

    # 单件原件下载：正常通过、SA 403
    assert test_client.get(f"/tenant/evidence/media/{media_objs[0].id}/download", headers=env.sa1.hdr).status_code == 403
    single_ok = test_client.get(f"/tenant/evidence/media/{media_objs[0].id}/download", headers=env.sz.hdr)
    assert single_ok.status_code == 200 and single_ok.headers.get("cache-control") == "no-store"
    assert single_ok.content == b"content-1"

    # 模拟云端对象被篡改 → 单件下载 409 EX-15 + 归档打包 blocked_tampered + 最高级别审计
    t_target = media_objs[1]
    fake_objects[(t_target.object_key, t_target.version_id)] = b"CORRUPTED-BYTES"

    single_bad = test_client.get(f"/tenant/evidence/media/{t_target.id}/download", headers=env.sz.hdr)
    assert single_bad.status_code == 409
    assert single_bad.json()["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH
    assert single_bad.headers.get("cache-control") == "no-store"

    r_job2 = test_client.post(
        f"/tenant/projects/{env.project_id}/compliance/archive-jobs",
        json={"category_scope": "ALL", "include_statutory_tables": False},
        headers=env.sz.hdr,
    )
    job2_id = r_job2.json()["data"]["id"]
    j2 = test_client.get(f"/tenant/projects/{env.project_id}/compliance/archive-jobs/{job2_id}", headers=env.sz.hdr).json()["data"]
    assert j2["status"] == "blocked_tampered"
    assert j2["tampered_count"] == 1
    assert j2["tampered_details"][0]["media_id"] == t_target.id
    assert test_client.get(f"/tenant/projects/{env.project_id}/compliance/archive-jobs/{job2_id}/download", headers=env.sz.hdr).status_code == 409
    assert forbidden == []

    async def _check_critical_audit() -> None:
        async with async_db_session() as db:
            rows = list(
                (
                    await db.scalars(
                        select(PlatIdentityAuditModel).where(
                            PlatIdentityAuditModel.tenant_id == env.tenant_id,
                            PlatIdentityAuditModel.event_type == "evidence_tamper_alert",
                        )
                    )
                ).all()
            )
            assert len(rows) >= 2

    asyncio.run(_check_critical_audit())


def test_t0036_retention_floor_and_controlled_disposal(
    test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """覆盖 DoD #4：四档留存、has_defect 风险节点永久保底、密码复核与逻辑脱敏销毁台账。"""
    fake_objects, forbidden = _setup_fake_s3_store(monkeypatch)
    env = _bootstrap_env(test_client, auth_headers)

    n_risk = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-2"], "风险节点")
    assert (
        test_client.post(
            f"/tenant/projects/{env.project_id}/nodes/{n_risk['id']}/submit",
            json={"has_defect": True, "submit_note": "报隐患"},
            headers=env.sa1.hdr_mp,
        ).status_code
        == 200
    )
    # 风险节点下第 1 步无标识常规履证（DEC-005 §六 必须永久保底）
    m_risk_plain = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_risk["id"], category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="photo", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"risk-plain", seq=1,
    )
    n_v = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-3"], "V类节点")
    m_v = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_v["id"], category_code="01", stage_code="02",
        node_code="A-1-3", capture_mode="V", media_kind="video", creator_uid=env.sz.uid, emp_no=env.sz.emp_no,
        payload=b"v-node-video", seq=2,
    )
    n_acc = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-4"], "03验收")
    m_acc = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_acc["id"], category_code="01", stage_code="03",
        node_code="A-1-4", capture_mode="P", media_kind="photo", creator_uid=env.sz.uid, emp_no=env.sz.emp_no,
        payload=b"acc-photo", seq=3,
    )
    n_routine = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-1"], "01普通P")
    m_routine = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_routine["id"], category_code="01", stage_code="01",
        node_code="A-1-1", capture_mode="P", media_kind="photo", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"routine-photo", seq=4,
    )

    def _try_dispose(media_id: int, hdr: dict, pwd: str, file_bytes: bytes = _FAKE_PDF, fname: str = "approval.pdf"):
        return test_client.post(
            f"/tenant/projects/{env.project_id}/compliance/disposals",
            data={
                "media_id": str(media_id),
                "approval_no": "XH-2026-0001",
                "approver_name": "陈总工",
                "signed_date": "2026-12-26",
                "disposal_reason": "到期受控清理测试",
                "operator_password": pwd,
            },
            files={"approval_file": (fname, file_bytes, "application/pdf")},
            headers=hdr,
        )

    # 1) 未竣工项目销毁普通 P -> 409 EX-16
    r_uncomp = _try_dispose(m_routine.id, env.owner.hdr, env.owner.password)
    assert r_uncomp.status_code == 409 and r_uncomp.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN

    # 2) 将项目竣工日期倒填为 4 年前，但样本媒体仍为当日 attested_at（T-0036-E-P0-01 防倒填对抗验证）
    today_cn = datetime.now(_CN_TZ).date()
    four_years_ago = today_cn.replace(year=today_cn.year - 4)
    if four_years_ago.month == 2 and four_years_ago.day == 29:
        four_years_ago = four_years_ago.replace(day=28)
    expected_backfill_retain_until = add_years_safe(today_cn, 3).isoformat()

    assert (
        test_client.post(
            f"/tenant/projects/{env.project_id}/status",
            json={"status": 3, "actual_completion_date": four_years_ago.isoformat()},
            headers=env.owner.hdr,
        ).status_code
        == 200
    )

    ret_backfill = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/retention",
        headers=env.owner.hdr,
    )
    assert ret_backfill.status_code == 200
    ret_map = {item["media_id"]: item for item in ret_backfill.json()["data"]}
    assert ret_map[m_routine.id]["disposal_state"] == "retained_locked"
    assert ret_map[m_routine.id]["disposable"] is False
    assert ret_map[m_routine.id]["actual_completion_date"] == four_years_ago.isoformat()
    assert ret_map[m_routine.id]["retain_until_date"] == expected_backfill_retain_until

    search_backfill = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/evidence/search",
        params={"media_guid": m_routine.guid},
        headers=env.owner.hdr,
    )
    assert search_backfill.status_code == 200
    assert search_backfill.json()["data"]["items"][0]["disposal_state"] == "retained_locked"

    r_backfill_deny = _try_dispose(m_routine.id, env.owner.hdr, env.owner.password)
    assert r_backfill_deny.status_code == 409
    assert r_backfill_deny.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN
    assert "末次存证" in r_backfill_deny.json()["msg"]

    async def _set_project_media_attested_at(target_day: date) -> None:
        target_dt = datetime(target_day.year, target_day.month, target_day.day, 2, 0, tzinfo=UTC)
        async with async_db_session() as db:
            with cleared_tenant_context():
                rows = list(
                    (
                        await db.scalars(
                            select(BizEvidenceMediaModel).where(
                                BizEvidenceMediaModel.project_id == env.project_id,
                                BizEvidenceMediaModel.is_deleted.is_(False),
                            )
                        )
                    ).all()
                )
                for row in rows:
                    row.attested_at = target_dt
                await db.commit()

    # 将项目全部已固化媒体 attested_at 回拨至 4 年前：普通 P 满 3 年可销毁；03 验收未满 5 年硬拒；风险节点与 V 类永久硬拒
    asyncio.run(_set_project_media_attested_at(four_years_ago))

    # 风险节点无标识常规履证 -> 永久保底 403 EX-16
    r_risk = _try_dispose(m_risk_plain.id, env.owner.hdr, env.owner.password)
    assert r_risk.status_code == 403 and r_risk.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN
    # V 类 -> 永久档 403 EX-16
    r_v = _try_dispose(m_v.id, env.owner.hdr, env.owner.password)
    assert r_v.status_code == 403 and r_v.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN
    # 03 验收未满 5 年 -> 409 EX-16
    r_acc = _try_dispose(m_acc.id, env.owner.hdr, env.owner.password)
    assert r_acc.status_code == 409 and r_acc.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN

    # 3) 权限拦截：SZ / SA / 无出证权管理员均禁止销毁（403）
    assert _try_dispose(m_routine.id, env.sz.hdr, env.sz.password).status_code == 403
    assert _try_dispose(m_routine.id, env.sa1.hdr, env.sa1.password).status_code == 403
    assert _try_dispose(m_routine.id, env.adm_noexp.hdr, env.owner.password).status_code == 403

    # 4) 密码错误 -> 403 PASSWORD_REVERIFY_FAILED
    r_bad_pwd = _try_dispose(m_routine.id, env.owner.hdr, "Wrong#Pwd999")
    assert r_bad_pwd.status_code == 403
    assert r_bad_pwd.json()["error_code"] == error_codes.PASSWORD_REVERIFY_FAILED

    # 5) 合法执行销毁：获 tenant_evidence_export 管理员 + 签字审批单 + 正确密码
    r_ok = _try_dispose(m_routine.id, env.adm_exp.hdr, env.adm_exp.password)
    assert r_ok.status_code == 201, r_ok.text
    disp = r_ok.json()["data"]
    assert disp["original_sha256"] == m_routine.sha256
    assert disp["cloud_lock_handoff_status"] == "pending_t0028"
    assert "attachment_storage_path" not in disp

    # 销毁后原对象预览/下载被阻断，审批单附件可受控下载
    assert test_client.get(f"/tenant/evidence/media/{m_routine.id}/preview", headers=env.sz.hdr).status_code == 409
    assert test_client.get(f"/tenant/evidence/media/{m_routine.id}/download", headers=env.sz.hdr).status_code == 409
    att = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/disposals/{disp['id']}/attachment",
        headers=env.sz.hdr,
    )
    assert att.status_code == 200 and att.content == _FAKE_PDF and att.headers.get("cache-control") == "no-store"

    # 6) 03 验收普通 P 满 5 年后可受控处置（仅改竣工日期而末次存证仍在 4 年前时必须仍拦 409 EX-16）
    six_years_ago = today_cn.replace(year=today_cn.year - 6)
    if six_years_ago.month == 2 and six_years_ago.day == 29:
        six_years_ago = six_years_ago.replace(day=28)

    async def _age_completion_and_check_no_pwd_leak() -> None:
        async with async_db_session() as db:
            with cleared_tenant_context():
                prj = await db.get(BizProjectModel, env.project_id)
                assert prj is not None
                prj.actual_completion_date = six_years_ago
                await db.commit()
            audits = list((await db.scalars(select(PlatIdentityAuditModel))).all())
            for a in audits:
                blob = f"{a.reason or ''} {a.detail or ''}"
                assert env.adm_exp.password not in blob
                assert "Wrong#Pwd999" not in blob
            oplogs = list((await db.scalars(select(OperationLogModel))).all())
            for log in oplogs:
                blob = f"{log.request_payload or ''} {log.response_json or ''}"
                assert env.adm_exp.password not in blob
                assert "Wrong#Pwd999" not in blob

    asyncio.run(_age_completion_and_check_no_pwd_leak())
    r_acc_still_locked = _try_dispose(m_acc.id, env.owner.hdr, env.owner.password)
    assert r_acc_still_locked.status_code == 409
    assert r_acc_still_locked.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN

    asyncio.run(_set_project_media_attested_at(six_years_ago))
    r_acc_ok = _try_dispose(m_acc.id, env.owner.hdr, env.owner.password)
    assert r_acc_ok.status_code == 201, r_acc_ok.text
    assert forbidden == []


def test_t0036_remediation_guards_and_cross_tenant_isolation(
    test_client: TestClient, auth_headers: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TR-P1-01/02 与 TR-P2-01/02/03 专项回归：预标 tampered 持续阻断、有界上传、魔数、严格单据号匹配、非在监态 rectify-info 与跨租户隔离。"""
    from app.modules.tenant.compliance.helpers import APPROVAL_MAX_BYTES

    fake_objects, forbidden = _setup_fake_s3_store(monkeypatch)
    env = _bootstrap_env(test_client, auth_headers)

    # 租户 B Owner（无权访问租户 A 任何资源）
    uid_b, u_b, p_b = _mk_user(test_client, auth_headers)
    _provision(test_client, auth_headers, admin_user_id=uid_b)
    hdr_b = _login(test_client, u_b, p_b)

    # 构造数据：A.0.30 单据（不得被查 A.0.3 误命中）、预标 tampered 证据、待整改节点
    n_rect = _add_node(test_client, env, env.sz.hdr, "baseline", env.std_map["A-1-2"], "边界基坑")
    sub = test_client.post(
        f"/tenant/projects/{env.project_id}/nodes/{n_rect['id']}/submit",
        json={"has_defect": True, "submit_note": "初始"},
        headers=env.sa1.hdr_mp,
    )
    assert sub.status_code == 200
    ver = sub.json()["data"]["lock_version"]

    m_doc = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_rect["id"], category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="paper", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"doc-30", related_doc_nos="A.0.30", seq=1,
    )
    m_tampered = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=n_rect["id"], category_code="01", stage_code="02",
        node_code="A-1-2", capture_mode="P", media_kind="photo", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"good-bytes-restored", seq=2,
    )

    # 1) TR-P2-03：仅存在 A.0.30 时查 A.0.3 必须返回 0 条（严禁回退误命中）
    t_exact = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/evidence/trace",
        params={"mode": "doc", "query": "A.0.3"},
        headers=env.sz.hdr,
    )
    assert t_exact.status_code == 200 and t_exact.json()["data"]["matched_count"] == 0
    t_hit = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/evidence/trace",
        params={"mode": "doc", "query": "A.0.30"},
        headers=env.sz.hdr,
    )
    assert t_hit.status_code == 200 and t_hit.json()["data"]["matched_count"] == 1
    assert t_hit.json()["data"]["items"][0]["id"] == m_doc.id

    # 2) TR-P1-01：数据库已标 tampered，即使远端字节恢复一致，单件下载与归档打包仍必须前置阻断
    async def _mark_tampered() -> None:
        async with async_db_session() as db:
            with cleared_tenant_context():
                row = await db.get(BizEvidenceMediaModel, m_tampered.id)
                assert row is not None
                row.integrity_status = "tampered"
                await db.commit()

    asyncio.run(_mark_tampered())

    dl_bad = test_client.get(f"/tenant/evidence/media/{m_tampered.id}/download", headers=env.sz.hdr)
    assert dl_bad.status_code == 409
    assert dl_bad.json()["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH
    assert dl_bad.headers.get("cache-control") == "no-store"

    r_job = test_client.post(
        f"/tenant/projects/{env.project_id}/compliance/archive-jobs",
        json={"category_scope": "ALL", "include_statutory_tables": False},
        headers=env.sz.hdr,
    )
    assert r_job.status_code == 202
    job_id = r_job.json()["data"]["id"]
    j_detail = test_client.get(
        f"/tenant/projects/{env.project_id}/compliance/archive-jobs/{job_id}", headers=env.sz.hdr
    ).json()["data"]
    assert j_detail["status"] == "blocked_tampered"
    assert j_detail["tampered_count"] == 1
    assert j_detail["tampered_details"][0]["media_id"] == m_tampered.id
    assert "tampered" in j_detail["tampered_details"][0]["reason"]

    # 3) 跨租户隔离（租户 B 访问租户 A 全部 T-0036 路由一律 404/403）
    pid = env.project_id
    for method, path, kwargs in (
        ("GET", f"/tenant/projects/{pid}/compliance/evidence/search", {}),
        ("GET", f"/tenant/projects/{pid}/compliance/evidence/trace", {"params": {"mode": "doc", "query": "A.0.30"}}),
        ("GET", f"/tenant/projects/{pid}/compliance/statutory-ledger/preview", {}),
        ("POST", f"/tenant/projects/{pid}/compliance/statutory-ledger/export", {"json": {}}),
        ("GET", f"/tenant/projects/{pid}/compliance/archive-jobs", {}),
        ("GET", f"/tenant/projects/{pid}/compliance/archive-jobs/{job_id}", {}),
        ("GET", f"/tenant/projects/{pid}/compliance/retention", {}),
        ("GET", f"/tenant/projects/{pid}/compliance/disposals", {}),
        ("GET", f"/tenant/evidence/media/{m_doc.id}/download", {}),
        ("GET", f"/tenant/projects/{pid}/node-catalog", {}),
        ("PATCH", f"/tenant/projects/{pid}/nodes/{n_rect['id']}/rectify-info", {"json": {"submit_note": "x", "expected_lock_version": ver}}),
    ):
        resp = test_client.request(method, path, headers=hdr_b, **kwargs)
        assert resp.status_code in {403, 404}, f"{method} {path} -> {resp.status_code}"

    # 4) TR-P1-02 / TR-P2-02：审批单魔数伪造与超 10 MiB 拒绝（均返 422）
    m_old = _insert_media(
        env=env, fake_objects=fake_objects, project_node_id=None, category_code="01", stage_code="01",
        node_code="A-1-1", capture_mode="P", media_kind="photo", creator_uid=env.sa1.uid, emp_no=env.sa1.emp_no,
        payload=b"old-routine", seq=3,
    )
    # 设置项目筹备中态校验 rectify-info -> 409 PROJECT_WRITE_FORBIDDEN_IN_STATUS
    for bad_status, extra in ((2, {}), (1, {}), (3, {"actual_completion_date": "2020-01-01"})):
        r_st = test_client.post(f"/tenant/projects/{pid}/status", json={"status": bad_status, **extra}, headers=env.owner.hdr)
        assert r_st.status_code == 200, r_st.text
        r_ri = test_client.patch(
            f"/tenant/projects/{pid}/nodes/{n_rect['id']}/rectify-info",
            json={"submit_note": "非在监禁改", "expected_lock_version": ver},
            headers=env.sz.hdr,
        )
        assert r_ri.status_code == 409 and r_ri.json()["error_code"] == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS

    # T-0036-E-P0-01：项目竣工日期倒填至 2020-01-01 但证据仍为当日存证时，强拦 409 EX-16
    r_backfill_blocked = test_client.post(
        f"/tenant/projects/{pid}/compliance/disposals",
        data={
            "media_id": str(m_old.id),
            "approval_no": "XH-BACKFILL",
            "approver_name": "陈总工",
            "disposal_reason": "倒填测试",
            "operator_password": env.owner.password,
        },
        files={"approval_file": ("approval.pdf", _FAKE_PDF, "application/pdf")},
        headers=env.owner.hdr,
    )
    assert r_backfill_blocked.status_code == 409
    assert r_backfill_blocked.json()["error_code"] == error_codes.EVIDENCE_DISPOSAL_FORBIDDEN

    # 回拨该项目全部已固化证据 attested_at 至 2020-01-01，以继续覆盖伪造魔数与超 10 MiB 附件校验（422）
    async def _backdate_all_media() -> None:
        old_dt = datetime(2020, 1, 1, 2, 0, tzinfo=UTC)
        async with async_db_session() as db:
            with cleared_tenant_context():
                rows = list(
                    (
                        await db.scalars(
                            select(BizEvidenceMediaModel).where(
                                BizEvidenceMediaModel.project_id == pid,
                                BizEvidenceMediaModel.is_deleted.is_(False),
                            )
                        )
                    ).all()
                )
                for row in rows:
                    row.attested_at = old_dt
                await db.commit()

    asyncio.run(_backdate_all_media())

    # 此时项目竣工与证据存证均已满 6 年：验证伪造魔数和超 10 MiB 审批单均返 422
    r_fake_magic = test_client.post(
        f"/tenant/projects/{pid}/compliance/disposals",
        data={
            "media_id": str(m_old.id),
            "approval_no": "XH-BAD-MAGIC",
            "approver_name": "陈总工",
            "disposal_reason": "魔数测试",
            "operator_password": env.owner.password,
        },
        files={"approval_file": ("fake.pdf", b"not-a-real-pdf-header", "application/pdf")},
        headers=env.owner.hdr,
    )
    assert r_fake_magic.status_code == 422

    r_oversize = test_client.post(
        f"/tenant/projects/{pid}/compliance/disposals",
        data={
            "media_id": str(m_old.id),
            "approval_no": "XH-OVERSIZE",
            "approver_name": "陈总工",
            "disposal_reason": "超限测试",
            "operator_password": env.owner.password,
        },
        files={"approval_file": ("big.pdf", _FAKE_PDF + b"0" * (APPROVAL_MAX_BYTES + 16), "application/pdf")},
        headers=env.owner.hdr,
    )
    assert r_oversize.status_code == 422

    # 5) T-0036-E-P2-01：归档下载异常禁缓存、package_sha256 空值 fail-closed、单件下载提交异常清临时文件
    r_blocked_dl = test_client.get(
        f"/tenant/projects/{pid}/compliance/archive-jobs/{job_id}/download",
        headers=env.sz.hdr,
    )
    assert r_blocked_dl.status_code == 409
    assert r_blocked_dl.json()["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH
    assert r_blocked_dl.headers.get("cache-control") == "no-store"

    # 创建一个 package_sha256 为空的 completed 归档任务，确认 fail-closed 拦截且带 no-store
    from app.modules.tenant.compliance.archive_worker import ARCHIVE_STORAGE_ROOT
    from app.modules.tenant.compliance.helpers import ensure_private_dir

    ensure_private_dir(ARCHIVE_STORAGE_ROOT)
    fake_zip_path = ARCHIVE_STORAGE_ROOT / f"missing_hash_{uuid.uuid4().hex[:8]}.zip"
    fake_zip_path.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    try:
        async def _create_no_hash_job() -> int:
            async with async_db_session() as db:
                with cleared_tenant_context():
                    prj = await db.get(BizProjectModel, pid)
                    assert prj is not None
                    job = BizEvidenceArchiveJobModel(
                        tenant_id=prj.tenant_id,
                        project_id=pid,
                        job_no=f"ARC-NOHASH-{uuid.uuid4().hex[:8]}",
                        category_scope="ALL",
                        include_statutory_tables=False,
                        status="completed",
                        package_filename=fake_zip_path.name,
                        package_path=str(fake_zip_path),
                        package_size=fake_zip_path.stat().st_size,
                        package_sha256="",
                        total_objects=0,
                        verified_objects=0,
                        tampered_count=0,
                        created_id=env.sz.uid,
                        updated_id=env.sz.uid,
                    )
                    db.add(job)
                    await db.commit()
                    return int(job.id)

        no_hash_job_id = asyncio.run(_create_no_hash_job())
        r_no_hash_dl = test_client.get(
            f"/tenant/projects/{pid}/compliance/archive-jobs/{no_hash_job_id}/download",
            headers=env.sz.hdr,
        )
        assert r_no_hash_dl.status_code == 409
        assert r_no_hash_dl.json()["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH
        assert r_no_hash_dl.headers.get("cache-control") == "no-store"
    finally:
        fake_zip_path.unlink(missing_ok=True)

    # 单件下载在 db.commit() 抛异常时自动清理临时文件
    from app.core.base_schema import AuthSchema
    from app.core.tenant_context import TenantRequestContext
    from app.modules.tenant.compliance.service import SINGLE_DOWNLOAD_TEMP_ROOT, TenantComplianceService

    async def _verify_single_download_commit_cleanup() -> None:
        ensure_private_dir(SINGLE_DOWNLOAD_TEMP_ROOT)
        before_files = set(SINGLE_DOWNLOAD_TEMP_ROOT.iterdir())
        async with async_db_session() as db:
            orig_commit = db.commit

            async def _boom_commit() -> None:
                raise RuntimeError("simulated db commit failure")

            db.commit = _boom_commit  # type: ignore[method-assign]
            auth = AuthSchema(
                user=SimpleNamespace(id=env.sz.uid, username="sz", name="sz", is_superuser=False),
                check_data_scope=False,
            )
            TenantRequestContext.set(
                TenantRequestContext(
                    tenant_id=env.tenant_id,
                    member_id=env.sz.member_id,
                    read_only=False,
                )
            )
            try:
                with pytest.raises(RuntimeError, match="simulated db commit failure"):
                    await TenantComplianceService(auth, db).prepare_single_media_download(m_old.id)
            finally:
                TenantRequestContext.clear()
                db.commit = orig_commit  # type: ignore[method-assign]
        after_files = set(SINGLE_DOWNLOAD_TEMP_ROOT.iterdir())
        assert after_files == before_files

    asyncio.run(_verify_single_download_commit_cleanup())
    assert forbidden == []
