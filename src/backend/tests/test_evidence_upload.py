"""T-0018 证据双层分片后端行为测试；全部使用本地 SQLite 与假 S3。"""

from __future__ import annotations

import asyncio
import hashlib
import os
import stat
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from loguru import logger
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request as StarletteRequest

from app.common import error_codes
from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.dependencies import db_getter, require_mp_channel
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext
from app.modules.mp.evidence.model import BizEvidenceUploadChunkModel, BizEvidenceUploadSessionModel
from app.modules.mp.evidence.schema import EvidenceUploadInitSchema, EvidenceUploadSessionOutSchema
from app.modules.mp.evidence.service import REMOTE_UPLOAD_LEASE, EvidenceUploadService
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.system.log.model import OperationLogModel
from app.modules.system.user.model import UserModel
from app.modules.task.storage.core.base import encrypt_password
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.model import StorageNodeModel
from app.modules.task.storage.node.service import StorageNodeService
from app.modules.tenant.member.model import BizTenantMemberModel
from app.modules.tenant.project.model import BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project.schema import ProjectStatus

CHUNK = 2 * 1024 * 1024


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _jpeg(size: int) -> bytes:
    return b"\xff\xd8\xff" + b"x" * (size - 5) + b"\xff\xd9"


def _init(project_id: int, payload: bytes, filename: str = "scene.jpg") -> EvidenceUploadInitSchema:
    content_type = "image/jpeg" if filename.endswith((".jpg", ".jpeg")) else "video/mp4" if filename.endswith(".mp4") else "application/pdf"
    return EvidenceUploadInitSchema(
        project_id=project_id,
        filename=filename,
        file_size=len(payload),
        sha256=_sha(payload),
        content_type=content_type,
    )


async def _stream(payload: bytes):
    # 非对称读取块验证服务端不依赖客户端 stream 的切片边界。
    for offset in range(0, len(payload), 65521):
        yield payload[offset : offset + 65521]


class _FakeS3Adapter(S3StorageAdapter):
    instances: list[_FakeS3Adapter] = []
    failures = 0
    started: asyncio.Event | None = None
    release: asyncio.Event | None = None

    def __init__(self, config) -> None:
        self.config = config
        self.calls: list[tuple[str, str, str, str]] = []
        self.closed = False
        type(self).instances.append(self)

    async def upload_evidence(self, local_path: str, remote_key: str, *, sha256: str, content_type: str) -> tuple[str, str]:
        self.calls.append((local_path, remote_key, sha256, content_type))
        if type(self).started is not None:
            type(self).started.set()
            assert type(self).release is not None
            await type(self).release.wait()
        if type(self).failures:
            type(self).failures -= 1
            raise RuntimeError("secret endpoint must not leak")
        return remote_key, "version-1"

    async def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def _clear_context():
    TenantRequestContext.clear()
    yield
    TenantRequestContext.clear()


@pytest.fixture
async def env(test_client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch):
    del test_client  # 仅用于触发隔离测试库布局
    monkeypatch.setattr("app.modules.mp.evidence.service.EVIDENCE_TEMP_ROOT", tmp_path / "private")
    _FakeS3Adapter.instances = []
    _FakeS3Adapter.failures = 0
    _FakeS3Adapter.started = None
    _FakeS3Adapter.release = None
    monkeypatch.setattr(StorageAdapterFactory, "create", staticmethod(lambda config: _FakeS3Adapter(config)))

    suffix = uuid.uuid4().hex
    async with async_db_session() as db, db.begin():
        enterprise = EnterpriseModel(enterprise_code=f"E-{suffix}"[:32], name="证据测试企业", status=1)
        other_enterprise = EnterpriseModel(enterprise_code=f"X-{suffix}"[:32], name="其他企业", status=1)
        user = UserModel(username=f"u-{suffix}", password="x", name="项目成员")
        outsider = UserModel(username=f"o-{suffix}", password="x", name="非项目成员", is_superuser=True)
        other_user = UserModel(username=f"x-{suffix}", password="x", name="其他租户成员")
        node = StorageNodeModel(
            name=f"s3-{suffix}",
            protocol="s3",
            port=443,
            username="ak",
            password=encrypt_password("sk"),
            bucket="evidence-test",
            endpoint="https://example.invalid",
            multipart_part_size=50,
            multipart_concurrency=6,
            multipart_memory_budget=512,
            is_default=True,
            status=0,
        )
        db.add_all([enterprise, other_enterprise, user, outsider, other_user, node])
        await db.flush()
        member = BizTenantMemberModel(tenant_id=enterprise.id, user_id=user.id, emp_no=f"M-{suffix}"[:32], status=0)
        outsider_member = BizTenantMemberModel(tenant_id=enterprise.id, user_id=outsider.id, emp_no=f"O-{suffix}"[:32], status=0)
        other_member = BizTenantMemberModel(tenant_id=other_enterprise.id, user_id=other_user.id, emp_no=f"X-{suffix}"[:32], status=0)
        db.add_all([member, outsider_member, other_member])
        await db.flush()
        project = BizProjectModel(tenant_id=enterprise.id, project_code=f"P-{suffix}"[:32], name="证据项目", status=0)
        other_project = BizProjectModel(tenant_id=enterprise.id, project_code=f"Q-{suffix}"[:32], name="未任命项目", status=0)
        foreign_project = BizProjectModel(tenant_id=other_enterprise.id, project_code=f"F-{suffix}"[:32], name="外部项目", status=0)
        db.add_all([project, other_project, foreign_project])
        await db.flush()
        db.add_all(
            [
                BizProjectMemberModel(tenant_id=enterprise.id, project_id=project.id, member_id=member.id, role_code="SA", status=0),
                BizProjectMemberModel(tenant_id=other_enterprise.id, project_id=foreign_project.id, member_id=other_member.id, role_code="SA", status=0),
            ]
        )
        ids = SimpleNamespace(
            tenant_id=enterprise.id,
            member_id=member.id,
            other_tenant_id=other_enterprise.id,
            project_id=project.id,
            other_project_id=other_project.id,
            foreign_project_id=foreign_project.id,
            user_id=user.id,
            outsider_id=outsider.id,
            outsider_member_id=outsider_member.id,
            other_user_id=other_user.id,
            other_member_id=other_member.id,
            node_id=node.id,
        )

    async def _active_source(self, source_id: int | None = None):
        if source_id is not None and source_id != ids.node_id:
            raise CustomException(msg="wrong node")
        return await self.db.get(StorageNodeModel, ids.node_id)

    monkeypatch.setattr(StorageNodeService, "get_active_source_for_evidence", _active_source)
    return ids


def _auth(user_id: int, channel: str = "mp") -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=user_id), channel=channel)


def _context(tenant_id: int, member_id: int | None) -> None:
    # member_id 必须由认证链注入；测试中非成员传 None 验证 fail-closed。
    TenantRequestContext.set(TenantRequestContext(tenant_id=tenant_id, member_id=member_id))


def _http_evidence_app(env):
    """覆盖 MP 渠道认证与请求级 DB 会话，实例化真实证据 HTTP 路由。"""
    from conftest import _app

    async def _request_db():
        async with async_db_session() as session, session.begin():
            TenantRequestContext.set(TenantRequestContext(tenant_id=env.tenant_id, member_id=env.member_id))
            try:
                yield session
            finally:
                TenantRequestContext.clear()

    _app.dependency_overrides[require_mp_channel] = lambda: _auth(env.user_id)
    _app.dependency_overrides[db_getter] = _request_db
    return _app


@contextmanager
def _http_evidence(env):
    app = _http_evidence_app(env)
    try:
        yield app
    finally:
        app.dependency_overrides.pop(require_mp_channel, None)
        app.dependency_overrides.pop(db_getter, None)


async def _create(db: AsyncSession, env, payload: bytes, filename: str = "scene.jpg") -> EvidenceUploadSessionOutSchema:
    return await EvidenceUploadService(_auth(env.user_id), db).create(_init(env.project_id, payload, filename))


async def _put_all(db: AsyncSession, env, session_id: str, payload: bytes) -> None:
    service = EvidenceUploadService(_auth(env.user_id), db)
    for index, offset in enumerate(range(0, len(payload), CHUNK)):
        part = payload[offset : offset + CHUNK]
        await service.put_chunk(session_id, index, _sha(part), _stream(part))


async def test_evidence_source_is_shared_with_project_member_but_not_management_crud(test_client: TestClient) -> None:
    """管理员创建的默认源可被项目成员用于证据上传，管理 CRUD 的数据范围不放宽。"""
    del test_client
    suffix = uuid.uuid4().hex
    async with async_db_session() as db, db.begin():
        admin = UserModel(username=f"admin-{suffix}", password="x", name="存储管理员", is_superuser=True)
        member = UserModel(username=f"member-{suffix}", password="x", name="项目成员")
        db.add_all([admin, member])
        await db.flush()
        await db.execute(update(StorageNodeModel).values(is_default=False))
        node = StorageNodeModel(
            name=f"shared-s3-{suffix}",
            protocol="s3",
            port=443,
            bucket="evidence-test",
            endpoint="https://example.invalid",
            multipart_part_size=50,
            multipart_concurrency=6,
            multipart_memory_budget=512,
            is_default=True,
            status=0,
            created_id=admin.id,
        )
        db.add(node)
        await db.flush()

        service = StorageNodeService(_auth(member.id), db)
        with pytest.raises(CustomException, match="未配置可用的存储源"):
            await service.get_active_source()

        assert (await service.get_active_source_for_evidence()).id == node.id
        assert (await service.get_active_source_for_evidence(node.id)).id == node.id


async def test_chunk_sizes_out_of_order_idempotency_and_private_response(env) -> None:
    payload = _jpeg(CHUNK + 123)
    _context(env.tenant_id, None)
    async with async_db_session() as db, db.begin():
        with pytest.raises(CustomException) as denied:
            await _create(db, env, payload)
        assert denied.value.code == RET.FORBIDDEN.code

    # 用真实成员上下文重新执行；上一条失败事务已回滚。
    async with async_db_session() as seed, seed.begin():
        member_id = await seed.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        session = await _create(db, env, payload)
        assert session.chunk_size == CHUNK
        assert session.total_chunks == 2
        assert "remote_key" not in session.model_dump() and "remote_version_id" not in session.model_dump()
        assert "temp_path" not in session.model_dump() and "storage_node_id" not in session.model_dump()
        stored = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert stored is not None and stored.file_size == len(payload) and stored.lock_version == 1
        assert stored.remote_key.startswith(f"evidence/{env.tenant_id}/{env.project_id}/")
        assert stored.remote_key.endswith(f"/{session.session_id}.jpg")
        assert stored.storage_node_id == env.node_id
        assert stored.tenant_id == env.tenant_id and stored.project_id == env.project_id and stored.created_id == env.user_id
        assert stored.sha256 == _sha(payload) and stored.content_type == "image/jpeg"

        last = payload[CHUNK:]
        with pytest.raises(CustomException, match="大小错误"):
            await service.put_chunk(session.session_id, 0, _sha(payload[:CHUNK]), _stream(payload[: CHUNK - 1]))
        with pytest.raises(CustomException, match="SHA256"):
            await service.put_chunk(session.session_id, 0, "0" * 64, _stream(payload[:CHUNK]))
        with pytest.raises(CustomException, match="超过"):
            await service.put_chunk(session.session_id, 0, _sha(payload[:CHUNK]), _stream(payload[: CHUNK + 1]))
        with pytest.raises(CustomException, match="大小错误"):
            await service.put_chunk(session.session_id, 0, _sha(last), _stream(last))

        result = await service.put_chunk(session.session_id, 1, _sha(last), _stream(last))
        assert result.received_chunks == [1]
        result = await service.put_chunk(session.session_id, 0, _sha(payload[:CHUNK]), _stream(payload[:CHUNK]))
        assert result.received_chunks == [0, 1]
        # 相同序号、大小与哈希无需覆盖文件即可幂等成功。
        result = await service.put_chunk(session.session_id, 0, _sha(payload[:CHUNK]), _stream(b""))
        assert result.received_chunks == [0, 1]
        with pytest.raises(CustomException, match="不同内容"):
            await service.put_chunk(session.session_id, 0, _sha(b"different"), _stream(b"different"))

        model = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert model is not None
        assert Path(model.temp_path).read_bytes() == payload
        chunks = list(await db.scalars(select(BizEvidenceUploadChunkModel).where(BizEvidenceUploadChunkModel.session_id == model.id)))
        assert sorted((c.chunk_index, c.chunk_size) for c in chunks) == [(0, CHUNK), (1, 123)]


async def test_complete_success_idempotent_and_s3_overrides(env) -> None:
    payload = _jpeg(CHUNK + 17)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, session.session_id, payload)
        await db.commit()
        done = await service.complete(session.session_id)
        assert done.status == "done" and done.legal_hold_status == "pending"
        assert "remote_key" not in done.model_dump() and "remote_version_id" not in done.model_dump()
        assert done.error_message is None
        adapter = _FakeS3Adapter.instances[-1]
        assert adapter.config.multipart_part_size == 5
        assert adapter.config.multipart_concurrency == 2
        assert adapter.config.multipart_memory_budget == 32
        assert adapter._multipart_settings()[:2] == (5 * 1024 * 1024, 2)
        assert adapter.closed
        stored = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert stored is not None and not Path(stored.temp_path).exists()
        assert stored.remote_version_id == "version-1" and stored.legal_hold_status == "pending"
        again = await service.complete(session.session_id)
        assert again == done and len(_FakeS3Adapter.instances) == 1
        with pytest.raises(CustomException, match="不可终止"):
            await service.abort(session.session_id)


async def test_missing_hash_signature_and_remote_failure_retry(env) -> None:
    payload = _jpeg(CHUNK + 31)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        missing = await _create(db, env, payload)
        await db.commit()
        with pytest.raises(CustomException, match="不完整"):
            await service.complete(missing.session_id)

        session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, session.session_id, payload)
        await db.commit()
        _FakeS3Adapter.failures = 1
        with pytest.raises(CustomException) as failed:
            await service.complete(session.session_id)
        assert failed.value.code == RET.BAD_GATEWAY.code
        assert "secret" not in str(failed.value)
        failed_view = await service.get(session.session_id)
        assert failed_view.status == "failed" and "secret" not in (failed_view.error_message or "")
        stored = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert stored is not None and Path(stored.temp_path).exists()
        done = await service.complete(session.session_id)
        assert done.status == "done"
        await db.refresh(stored)
        assert stored.remote_version_id == "version-1"

        bad_hash = _init(env.project_id, payload)
        bad_hash.sha256 = "0" * 64
        bad_session = await EvidenceUploadService(_auth(env.user_id), db).create(bad_hash)
        await db.commit()
        await _put_all(db, env, bad_session.session_id, payload)
        await db.commit()
        with pytest.raises(CustomException, match="完整文件 SHA256"):
            await service.complete(bad_session.session_id)

        fake_jpeg = b"not-a-jpeg"
        bad_signature = await _create(db, env, fake_jpeg)
        await db.commit()
        await _put_all(db, env, bad_signature.session_id, fake_jpeg)
        await db.commit()
        with pytest.raises(CustomException, match="文件签名"):
            await service.complete(bad_signature.session_id)


async def test_concurrent_complete_conflicts_while_remote_uploading(env) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, session.session_id, payload)
        await db.commit()

    _FakeS3Adapter.started = asyncio.Event()
    _FakeS3Adapter.release = asyncio.Event()

    async def _first() -> None:
        async with async_db_session() as first_db:
            result = await EvidenceUploadService(_auth(env.user_id), first_db).complete(session.session_id)
            assert result.status == "done"

    task = asyncio.create_task(_first())
    await asyncio.wait_for(_FakeS3Adapter.started.wait(), timeout=2)
    async with async_db_session() as second_db:
        with pytest.raises(CustomException) as conflict:
            await EvidenceUploadService(_auth(env.user_id), second_db).complete(session.session_id)
        assert conflict.value.code == RET.CONFLICT.code
        with pytest.raises(CustomException, match="不可终止"):
            await EvidenceUploadService(_auth(env.user_id), second_db).abort(session.session_id)
    _FakeS3Adapter.release.set()
    await asyncio.wait_for(task, timeout=2)
    assert len(_FakeS3Adapter.instances) == 1


async def test_limits_expiry_abort_and_cleanup(env) -> None:
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        for size in (5 * 1024 * 1024 - 1, 5 * 1024 * 1024, 5 * 1024 * 1024 + 1):
            data = EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="large.pdf",
                file_size=size,
                sha256="1" * 64,
                content_type="application/pdf",
            )
            created = await service.create(data)
            assert created.total_chunks == (size + CHUNK - 1) // CHUNK
            aborted = await service.abort(created.session_id)
            assert aborted.status == "aborted"
            with pytest.raises(CustomException, match="禁止写入"):
                await service.put_chunk(created.session_id, 0, "0" * 64, _stream(b"x"))

        with pytest.raises(CustomException, match="10 MiB"):
            await service.create(
                EvidenceUploadInitSchema(
                    project_id=env.project_id,
                    filename="too-big.jpg",
                    file_size=10 * 1024 * 1024 + 1,
                    sha256="2" * 64,
                    content_type="image/jpeg",
                )
            )
        exact_photo = await service.create(
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="exact.jpg",
                file_size=10 * 1024 * 1024,
                sha256="2" * 64,
                content_type="image/jpeg",
            )
        )
        await service.abort(exact_photo.session_id)
        exact_pdf = await service.create(
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="exact.pdf",
                file_size=10 * 1024 * 1024,
                sha256="2" * 64,
                content_type="application/pdf",
            )
        )
        await service.abort(exact_pdf.session_id)
        with pytest.raises(CustomException, match="10 MiB"):
            await service.create(
                EvidenceUploadInitSchema(
                    project_id=env.project_id,
                    filename="too-big.pdf",
                    file_size=10 * 1024 * 1024 + 1,
                    sha256="2" * 64,
                    content_type="application/pdf",
                )
            )
        with pytest.raises(ValueError):
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="too-big.mp4",
                file_size=50 * 1024 * 1024 + 1,
                sha256="2" * 64,
                content_type="video/mp4",
            )
        with pytest.raises(ValueError):
            EvidenceUploadInitSchema.model_validate(
                {
                    "project_id": env.project_id,
                    "filename": "node.jpg",
                    "file_size": 64,
                    "sha256": "2" * 64,
                    "content_type": "image/jpeg",
                    "storage_node_id": env.node_id,
                }
            )

        expired = await _create(db, env, _jpeg(64))
        await db.commit()
        stored = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == expired.session_id))
        assert stored is not None
        temp_path = stored.temp_path
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await db.commit()
        await _create(db, env, _jpeg(65))
        await db.commit()
        await db.refresh(stored)
        assert stored.status == "expired" and not Path(temp_path).exists()
        with pytest.raises(CustomException, match="禁止写入"):
            await service.put_chunk(expired.session_id, 0, "0" * 64, _stream(b"x"))


async def test_cleanup_reclaims_remote_uploading_after_expiry_and_lease(env) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    now = datetime.now(UTC)
    async with async_db_session() as db:
        stale = await _create(db, env, payload)
        active_lease = await _create(db, env, payload)
        not_expired = await _create(db, env, payload)
        session_ids = [stale.session_id, active_lease.session_id, not_expired.session_id]
        rows = {
            row.uuid: row
            for row in await db.scalars(
                select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid.in_(session_ids))
            )
        }
        stale_row = rows[stale.session_id]
        active_row = rows[active_lease.session_id]
        pending_row = rows[not_expired.session_id]
        paths = {uuid: Path(row.temp_path) for uuid, row in rows.items()}
        stale_row.status = "remote_uploading"
        stale_row.remote_started_at = now - REMOTE_UPLOAD_LEASE - timedelta(seconds=1)
        stale_row.expires_at = now - timedelta(seconds=1)
        stale_row.finalization_token = "stale-token"
        stale_row.lock_version = 4
        active_row.status = "remote_uploading"
        active_row.remote_started_at = now - timedelta(minutes=1)
        active_row.expires_at = now - timedelta(seconds=1)
        active_row.finalization_token = "active-token"
        active_row.lock_version = 5
        pending_row.status = "remote_uploading"
        pending_row.remote_started_at = now - REMOTE_UPLOAD_LEASE - timedelta(minutes=1)
        pending_row.expires_at = now + timedelta(hours=1)
        pending_row.finalization_token = "pending-token"
        pending_row.lock_version = 6
        await db.commit()
        assert all(path.exists() for path in paths.values())

        await EvidenceUploadService(_auth(env.user_id), db)._cleanup_expired(env.tenant_id)
        await db.commit()

    async with async_db_session() as verify_db:
        stored = {
            row.uuid: row
            for row in await verify_db.scalars(
                select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid.in_(session_ids))
            )
        }
        reclaimed = stored[stale.session_id]
        assert reclaimed.status == "expired" and reclaimed.error_message == "上传会话已过期"
        assert reclaimed.lock_version == 5
        assert not paths[stale.session_id].exists()
        for session_id, version, token in (
            (active_lease.session_id, 5, "active-token"),
            (not_expired.session_id, 6, "pending-token"),
        ):
            kept = stored[session_id]
            assert kept.status == "remote_uploading"
            assert kept.lock_version == version and kept.finalization_token == token
            assert paths[session_id].exists()


async def test_expired_get_put_complete_and_failed_recovery(env) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        get_session = await _create(db, env, payload)
        put_session = await _create(db, env, payload)
        complete_session = await _create(db, env, payload)
        failed_session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, complete_session.session_id, payload)
        await _put_all(db, env, failed_session.session_id, payload)
        await db.commit()

        _FakeS3Adapter.failures = 1
        with pytest.raises(CustomException, match="远端固化失败"):
            await service.complete(failed_session.session_id)
        assert (await service.get(failed_session.session_id)).status == "failed"

        session_ids = [get_session.session_id, put_session.session_id, complete_session.session_id, failed_session.session_id]
        stored_sessions = list(
            await db.scalars(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid.in_(session_ids)))
        )
        temp_paths = {item.uuid: Path(item.temp_path) for item in stored_sessions}
        for item in stored_sessions:
            item.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await db.commit()

        for session_id in (get_session.session_id, failed_session.session_id):
            expired = await service.get(session_id)
            assert expired.status == "expired" and expired.error_message == "上传会话已过期"
            assert not temp_paths[session_id].exists()
        with pytest.raises(CustomException) as put_conflict:
            await service.put_chunk(put_session.session_id, 0, _sha(payload), _stream(payload))
        assert put_conflict.value.code == RET.CONFLICT.code
        with pytest.raises(CustomException) as complete_conflict:
            await service.complete(complete_session.session_id)
        assert complete_conflict.value.code == RET.CONFLICT.code

    async with async_db_session() as verify_db:
        persisted = list(
            await verify_db.scalars(
                select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid.in_(session_ids))
            )
        )
        assert len(persisted) == 4
        assert {item.status for item in persisted} == {"expired"}
        assert all(not Path(item.temp_path).exists() for item in persisted)


async def test_missing_temp_file_expires_session_for_client_reinit(env) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        get_session = await _create(db, env, payload)
        put_session = await _create(db, env, payload)
        complete_session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, complete_session.session_id, payload)
        await db.commit()
        stored_sessions = list(
            await db.scalars(
                select(BizEvidenceUploadSessionModel).where(
                    BizEvidenceUploadSessionModel.uuid.in_([get_session.session_id, put_session.session_id, complete_session.session_id])
                )
            )
        )
        for stored in stored_sessions:
            Path(stored.temp_path).unlink()

        expired = await service.get(get_session.session_id)
        assert expired.status == "expired"
        assert expired.error_message == "聚合临时文件不可用，请重新创建上传会话"
        with pytest.raises(CustomException, match="聚合临时文件不可用"):
            await service.put_chunk(put_session.session_id, 0, _sha(payload), _stream(payload))
        with pytest.raises(CustomException, match="聚合临时文件不可用"):
            await service.complete(complete_session.session_id)

        for session_id in (put_session.session_id, complete_session.session_id):
            assert (await service.get(session_id)).status == "expired"


async def test_stale_remote_uploading_recovers_after_done_commit_failure(env, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, session.session_id, payload)
        await db.commit()

        original_commit = AsyncSession.commit
        commit_calls = 0

        async def _fail_done_commit(current_db: AsyncSession) -> None:
            nonlocal commit_calls
            commit_calls += 1
            if commit_calls == 2:
                await current_db.rollback()
                raise RuntimeError("simulated DONE commit failure")
            await original_commit(current_db)

        monkeypatch.setattr(AsyncSession, "commit", _fail_done_commit)
        with pytest.raises(RuntimeError, match="DONE commit failure"):
            await service.complete(session.session_id)
        monkeypatch.setattr(AsyncSession, "commit", original_commit)

        stored = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert stored is not None and stored.status == "remote_uploading"
        first_token = stored.finalization_token
        assert first_token is not None and stored.remote_started_at is not None
        # 模拟旧迁移/重启留下的空租约；本地聚合文件仍在，重认领必须先复核全文件后复用。
        assert Path(stored.temp_path).exists()
        stored.remote_started_at = None
        await db.commit()

        recovered = await service.complete(session.session_id)
        assert recovered.status == "done" and recovered.legal_hold_status == "pending"
        assert "remote_key" not in recovered.model_dump() and "remote_version_id" not in recovered.model_dump()
        await db.refresh(stored)
        assert stored.remote_version_id == "version-1"
        assert stored.finalization_token is not None and stored.finalization_token != first_token
        assert stored.remote_started_at is not None
        assert not Path(stored.temp_path).exists()
        expected_key = f"evidence/{env.tenant_id}/{env.project_id}/{session.session_id}.jpg"
        assert stored.remote_key == expected_key
        assert len(_FakeS3Adapter.instances) == 2
        assert all(call[1:] == (expected_key, _sha(payload), "image/jpeg") for call in (a.calls[0] for a in _FakeS3Adapter.instances))


async def test_late_old_finalization_token_cannot_replace_new_done_result(env, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, session.session_id, payload)
        await db.commit()

    first_started = asyncio.Event()
    release_first = asyncio.Event()
    upload_calls = 0

    async def _controlled_upload(self, local_path: str, remote_key: str, *, sha256: str, content_type: str) -> tuple[str, str]:
        nonlocal upload_calls
        upload_calls += 1
        self.calls.append((local_path, remote_key, sha256, content_type))
        if upload_calls == 1:
            first_started.set()
            await release_first.wait()
            return remote_key, "version-old"
        return remote_key, "version-new"

    monkeypatch.setattr(_FakeS3Adapter, "upload_evidence", _controlled_upload)

    async def _first_complete() -> None:
        async with async_db_session() as first_db:
            await EvidenceUploadService(_auth(env.user_id), first_db).complete(session.session_id)

    first_task = asyncio.create_task(_first_complete())
    await asyncio.wait_for(first_started.wait(), timeout=2)
    async with async_db_session() as stale_db:
        stale = await stale_db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert stale is not None and stale.status == "remote_uploading"
        first_token = stale.finalization_token
        stale.remote_started_at = datetime.now(UTC) - REMOTE_UPLOAD_LEASE - timedelta(seconds=1)
        await stale_db.commit()

    async with async_db_session() as second_db:
        recovered = await EvidenceUploadService(_auth(env.user_id), second_db).complete(session.session_id)
        assert recovered.status == "done" and recovered.legal_hold_status == "pending"
        assert "remote_version_id" not in recovered.model_dump()

    release_first.set()
    with pytest.raises(CustomException, match="禁止覆盖新结果") as stale_done:
        await asyncio.wait_for(first_task, timeout=2)
    assert stale_done.value.code == RET.CONFLICT.code

    async with async_db_session() as verify_db:
        final = await verify_db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert final is not None and final.status == "done" and final.remote_version_id == "version-new"
        assert final.finalization_token is not None and final.finalization_token != first_token
        assert not Path(final.temp_path).exists()
    expected_key = f"evidence/{env.tenant_id}/{env.project_id}/{session.session_id}.jpg"
    assert len(_FakeS3Adapter.instances) == 2
    assert all(call[1:] == (expected_key, _sha(payload), "image/jpeg") for call in (a.calls[0] for a in _FakeS3Adapter.instances))


@pytest.mark.skipif(os.name != "posix", reason="POSIX 权限位仅适用于 POSIX")
async def test_private_temp_permissions_and_anomalies_fail_closed(env, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        previous_umask = os.umask(0o777)
        try:
            session = await _create(db, env, payload)
        finally:
            os.umask(previous_umask)
        await db.commit()
        stored = await db.scalar(select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id))
        assert stored is not None
        temp_path = Path(stored.temp_path)
        temp_root = temp_path.parent
        assert stat.S_IMODE(temp_root.stat().st_mode) == 0o700
        assert stat.S_IMODE(temp_path.stat().st_mode) == 0o600

        temp_path.chmod(0o644)
        with pytest.raises(PermissionError, match="0600"):
            await service.put_chunk(session.session_id, 0, _sha(payload), _stream(payload))
        temp_path.chmod(0o600)

        temp_root.chmod(0o755)
        with pytest.raises(PermissionError, match="0700"):
            await _create(db, env, payload)
        temp_root.chmod(0o700)

        conflicting_path = temp_root / "existing-session.part"
        conflicting_path.write_bytes(b"do-not-overwrite")
        conflicting_path.chmod(0o600)
        monkeypatch.setattr("app.modules.mp.evidence.service.uuid4_str", lambda: "existing-session")
        with pytest.raises(CustomException, match="临时文件冲突") as conflict:
            await _create(db, env, payload)
        assert conflict.value.code == RET.CONFLICT.code
        assert conflicting_path.read_bytes() == b"do-not-overwrite"


async def test_cross_tenant_project_user_and_mp_channel_guard(env) -> None:
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        session = await _create(db, env, _jpeg(64))
        await db.commit()
        with pytest.raises(CustomException) as wrong_project:
            await EvidenceUploadService(_auth(env.user_id), db).create(_init(env.other_project_id, _jpeg(64)))
        assert wrong_project.value.code == RET.FORBIDDEN.code

    _context(env.tenant_id, env.outsider_member_id)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as outsider:
            await EvidenceUploadService(_auth(env.outsider_id), db).get(session.session_id)
        assert outsider.value.code in {RET.NOT_FOUND.code, RET.FORBIDDEN.code}

    _context(env.other_tenant_id, env.other_member_id)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as foreign:
            await EvidenceUploadService(_auth(env.other_user_id), db).get(session.session_id)
        assert foreign.value.code == RET.NOT_FOUND.code

    assert await require_mp_channel(_auth(env.user_id, "mp"))
    with pytest.raises(CustomException) as pc:
        await require_mp_channel(_auth(env.user_id, "pc"))
    assert pc.value.code == RET.FORBIDDEN.code


async def test_five_routes_success_envelope_and_raw_body(env, test_client: TestClient) -> None:
    from conftest import _app

    async def _request_db():
        async with async_db_session() as session, session.begin():
            TenantRequestContext.set(TenantRequestContext(tenant_id=env.tenant_id, member_id=env.member_id))
            try:
                yield session
            finally:
                TenantRequestContext.clear()

    _app.dependency_overrides[require_mp_channel] = lambda: _auth(env.user_id)
    _app.dependency_overrides[db_getter] = _request_db
    try:
        payload = _jpeg(CHUNK + 5)
        response = test_client.post(
            "/mp/evidence/multipart/init",
            json={
                "project_id": env.project_id,
                "filename": "route.jpg",
                "file_size": len(payload),
                "sha256": _sha(payload),
                "content_type": "image/jpeg",
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["success"] is True and body["data"]["chunk_size"] == CHUNK
        session_id = body["data"]["session_id"]
        assert set(body["data"]) == {
            "session_id", "status", "chunk_size", "total_chunks", "received_chunks", "expires_at",
            "legal_hold_status", "error_message",
        }
        last = payload[CHUNK:]
        response = test_client.put(
            f"/mp/evidence/multipart/{session_id}/chunks/1",
            content=last,
            headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": _sha(last)},
        )
        assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [1]
        response = test_client.put(
            f"/mp/evidence/multipart/{session_id}/chunks/0",
            content=payload[:CHUNK],
            headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": _sha(payload[:CHUNK])},
        )
        assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [0, 1]
        response = test_client.get(f"/mp/evidence/multipart/{session_id}")
        assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [0, 1]
        response = test_client.post(f"/mp/evidence/multipart/{session_id}/complete")
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == "done"
        assert response.json()["data"]["legal_hold_status"] == "pending"

        response = test_client.post(
            "/mp/evidence/multipart/init",
            json={
                "project_id": env.project_id,
                "filename": "abort.jpg",
                "file_size": 64,
                "sha256": _sha(_jpeg(64)),
                "content_type": "image/jpeg",
            },
        )
        abort_id = response.json()["data"]["session_id"]
        response = test_client.delete(f"/mp/evidence/multipart/{abort_id}")
        assert response.status_code == 200 and response.json()["data"]["status"] == "aborted"
    finally:
        _app.dependency_overrides.pop(require_mp_channel, None)
        _app.dependency_overrides.pop(db_getter, None)


async def test_create_commit_failure_unlinks_temp_file(env, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    original_commit = AsyncSession.commit
    commit_calls = 0

    async def _fail_commit(_db: AsyncSession) -> None:
        nonlocal commit_calls
        commit_calls += 1
        raise RuntimeError("simulated create commit failure")

    monkeypatch.setattr(AsyncSession, "commit", _fail_commit)
    async with async_db_session() as db:
        with pytest.raises(RuntimeError, match="create commit failure"):
            await _create(db, env, payload)
        await db.rollback()
    monkeypatch.setattr(AsyncSession, "commit", original_commit)

    from app.modules.mp.evidence import service as evidence_service

    assert commit_calls == 1
    assert list(Path(evidence_service.EVIDENCE_TEMP_ROOT).glob("*.part")) == []
    async with async_db_session() as verify_db:
        stored = list(
            await verify_db.scalars(
                select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.tenant_id == env.tenant_id)
            )
        )
        assert stored == []


async def test_file_write_db_failure_can_be_rewritten(env, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _jpeg(CHUNK)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        session = await _create(db, env, payload)
        await db.commit()
        original_flush = db.flush
        calls = 0

        async def _fail_once() -> None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("simulated DB outage")
            await original_flush()

        monkeypatch.setattr(db, "flush", _fail_once)
        with pytest.raises(RuntimeError, match="simulated"):
            await EvidenceUploadService(_auth(env.user_id), db).put_chunk(session.session_id, 0, _sha(payload), _stream(payload))
        await db.rollback()

    async with async_db_session() as retry_db:
        result = await EvidenceUploadService(_auth(env.user_id), retry_db).put_chunk(session.session_id, 0, _sha(payload), _stream(payload))
        assert result.received_chunks == [0]


async def test_jpeg_complete_validates_bounded_tail_window(env) -> None:
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    jpeg = _jpeg(128)
    cases = [
        (jpeg + b"vendor-appended-bytes", "vendor.jpg", True),
        (jpeg + b"v" * 65534, "tail-window-in.jpg", True),
        (jpeg + b"v" * 65535, "tail-window-out.jpg", False),
        (b"\xff\xd8\xff" + b"x" * 128, "no-eoi.jpg", False),
    ]
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        for payload, filename, accepted in cases:
            session = await _create(db, env, payload, filename=filename)
            await db.commit()
            await _put_all(db, env, session.session_id, payload)
            await db.commit()
            if accepted:
                done = await service.complete(session.session_id)
                assert done.status == "done"
            else:
                with pytest.raises(CustomException, match="文件签名"):
                    await service.complete(session.session_id)


@pytest.mark.parametrize("status", [ProjectStatus.PREPARING, ProjectStatus.STOPPED, ProjectStatus.COMPLETED])
async def test_non_in_supervision_project_allows_member_get_and_abort(env, status: ProjectStatus) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        view_session = await _create(db, env, payload, filename="view.jpg")
        abort_session = await _create(db, env, payload, filename="abort.jpg")
        await db.commit()
        project = await db.get(BizProjectModel, env.project_id)
        assert project is not None
        project.status = int(status)
        await db.commit()

        viewed = await service.get(view_session.session_id)
        assert viewed.status == "uploading" and viewed.session_id == view_session.session_id
        aborted = await service.abort(abort_session.session_id)
        assert aborted.status == "aborted" and aborted.error_message == "上传会话已由用户终止"
        assert (await service.get(abort_session.session_id)).status == "aborted"


@pytest.mark.parametrize("status", [ProjectStatus.PREPARING, ProjectStatus.STOPPED, ProjectStatus.COMPLETED])
async def test_non_in_supervision_project_blocks_create_put_complete(env, status: ProjectStatus) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        put_session = await _create(db, env, payload, filename="put.jpg")
        complete_session = await _create(db, env, payload, filename="complete.jpg")
        await db.commit()
        await _put_all(db, env, complete_session.session_id, payload)
        await db.commit()
        project = await db.get(BizProjectModel, env.project_id)
        assert project is not None
        project.status = int(status)
        await db.commit()

        operations = (
            lambda: service.create(_init(env.project_id, payload, filename="blocked.jpg")),
            lambda: service.put_chunk(put_session.session_id, 0, _sha(payload), _stream(payload)),
            lambda: service.complete(complete_session.session_id),
        )
        for operation in operations:
            with pytest.raises(CustomException) as blocked:
                await operation()
            assert blocked.value.code == RET.CONFLICT.code
            assert blocked.value.error_code == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS


async def test_temp_read_failure_maps_bad_gateway_and_keeps_failed_recovery(env, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _jpeg(128)
    async with async_db_session() as db, db.begin():
        member_id = await db.scalar(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id == env.user_id))
    _context(env.tenant_id, member_id)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.user_id), db)
        session = await _create(db, env, payload)
        await db.commit()
        await _put_all(db, env, session.session_id, payload)
        await db.commit()
        original_upload = _FakeS3Adapter.upload_evidence

        async def _deny_temp_read(self, *args, **kwargs):
            raise PermissionError("temporary evidence file unreadable")

        monkeypatch.setattr(_FakeS3Adapter, "upload_evidence", _deny_temp_read)
        with pytest.raises(CustomException) as denied:
            await service.complete(session.session_id)
        assert denied.value.code == RET.BAD_GATEWAY.code
        failed = await service.get(session.session_id)
        assert failed.status == "failed"

        monkeypatch.setattr(_FakeS3Adapter, "upload_evidence", original_upload)
        recovered = await service.complete(session.session_id)
        assert recovered.status == "done"


async def test_http_complete_upstream_failure_returns_502_and_recovers(env, test_client: TestClient) -> None:
    payload = _jpeg(128)
    with _http_evidence(env):
        response = test_client.post(
            "/mp/evidence/multipart/init",
            json={
                "project_id": env.project_id,
                "filename": "http-failure.jpg",
                "file_size": len(payload),
                "sha256": _sha(payload),
                "content_type": "image/jpeg",
            },
        )
        assert response.status_code == 200, response.text
        session_id = response.json()["data"]["session_id"]
        response = test_client.put(
            f"/mp/evidence/multipart/{session_id}/chunks/0",
            content=payload,
            headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": _sha(payload)},
        )
        assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [0]
        _FakeS3Adapter.failures = 1
        response = test_client.post(f"/mp/evidence/multipart/{session_id}/complete")
        assert response.status_code == 502, response.text
        body = response.json()
        assert body["status_code"] == 502 and body["code"] == RET.BAD_GATEWAY.code
        assert "secret" not in response.text
        response = test_client.get(f"/mp/evidence/multipart/{session_id}")
        assert response.status_code == 200 and response.json()["data"]["status"] == "failed"
        response = test_client.post(f"/mp/evidence/multipart/{session_id}/complete")
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == "done"


async def test_http_non_in_supervision_project_returns_409_and_allows_get_abort(env, test_client: TestClient) -> None:
    payload = _jpeg(64)
    with _http_evidence(env):
        init_body = {
            "project_id": env.project_id,
            "filename": "stopped.jpg",
            "file_size": len(payload),
            "sha256": _sha(payload),
            "content_type": "image/jpeg",
        }
        response = test_client.post("/mp/evidence/multipart/init", json=init_body)
        assert response.status_code == 200, response.text
        session_id = response.json()["data"]["session_id"]
        response = test_client.post("/mp/evidence/multipart/init", json={**init_body, "filename": "write.jpg"})
        assert response.status_code == 200, response.text
        write_session_id = response.json()["data"]["session_id"]

        async with async_db_session() as db, db.begin():
            project = await db.get(BizProjectModel, env.project_id)
            assert project is not None
            project.status = int(ProjectStatus.STOPPED)

        response = test_client.get(f"/mp/evidence/multipart/{session_id}")
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == "uploading"
        response = test_client.delete(f"/mp/evidence/multipart/{session_id}")
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == "aborted"
        response = test_client.put(
            f"/mp/evidence/multipart/{write_session_id}/chunks/0",
            content=payload,
            headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": _sha(payload)},
        )
        assert response.status_code == 409, response.text
        response = test_client.post(f"/mp/evidence/multipart/{write_session_id}/complete")
        assert response.status_code == 409, response.text
        response = test_client.post("/mp/evidence/multipart/init", json={**init_body, "filename": "blocked.jpg"})
        assert response.status_code == 409, response.text
        body = response.json()
        assert body["status_code"] == 409 and body["error_code"] == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS


async def test_streaming_put_logs_safe_metadata_without_body_read_or_warning(env, test_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    warnings: list[str] = []

    def _capture(message) -> None:
        warnings.append(message.record["message"])

    sink_id = logger.add(_capture, level="WARNING")
    binary_reads: list[tuple[str, str]] = []
    original_body = StarletteRequest.body
    original_form = StarletteRequest.form

    async def _tracked_body(self):
        if self.headers.get("content-type", "").lower().startswith("application/octet-stream"):
            binary_reads.append(("body", self.url.path))
        return await original_body(self)

    def _tracked_form(self, *args, **kwargs):
        if self.headers.get("content-type", "").lower().startswith("application/octet-stream"):
            binary_reads.append(("form", self.url.path))
        return original_form(self, *args, **kwargs)

    monkeypatch.setattr(StarletteRequest, "body", _tracked_body)
    monkeypatch.setattr(StarletteRequest, "form", _tracked_form)
    payload = b"\xff\xd8\xff" + b"RAW_BODY_SHOULD_NOT_BE_LOGGED" + b"x" * 128 + b"\xff\xd9"
    filename = f"stream-log-{uuid.uuid4().hex[:10]}.jpg"
    try:
        with _http_evidence(env):
            response = test_client.post(
                "/mp/evidence/multipart/init",
                json={
                    "project_id": env.project_id,
                    "filename": filename,
                    "file_size": len(payload),
                    "sha256": _sha(payload),
                    "content_type": "image/jpeg",
                },
            )
            assert response.status_code == 200, response.text
            session_id = response.json()["data"]["session_id"]
            chunk_path = f"/mp/evidence/multipart/{session_id}/chunks/0"
            for _ in range(2):
                response = test_client.put(
                    chunk_path,
                    content=payload,
                    headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": _sha(payload)},
                )
                assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [0]

        assert binary_reads == []
        assert not [item for item in warnings if "操作日志采集异常" in item]
        async with async_db_session() as db:
            chunk_logs = list(
                await db.scalars(
                    select(OperationLogModel)
                    .where(OperationLogModel.request_path == chunk_path)
                    .order_by(OperationLogModel.id)
                )
            )
            init_logs = list(
                await db.scalars(
                    select(OperationLogModel)
                    .where(OperationLogModel.request_path == "/mp/evidence/multipart/init")
                    .order_by(OperationLogModel.id.desc())
                    .limit(50)
                )
            )
        assert len(chunk_logs) == 2
        for row in chunk_logs:
            payload_text = row.request_payload or ""
            assert "RAW_BODY_SHOULD_NOT_BE_LOGGED" not in payload_text
            assert "application/octet-stream" in payload_text
            assert str(len(payload)) in payload_text
            assert '"path_params"' in payload_text and session_id in payload_text
        assert "stream consumed" in (chunk_logs[0].request_payload or "")
        assert "omitted" in (chunk_logs[1].request_payload or "")
        matching_init = [row for row in init_logs if filename in (row.request_payload or "")]
        assert matching_init and '"body"' in (matching_init[0].request_payload or "")
    finally:
        logger.remove(sink_id)


async def test_modified_content_type_duplicate_put_big_body_skips_log_read_and_raw_body(
    env, test_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    warnings: list[str] = []

    def _capture(message) -> None:
        warnings.append(message.record["message"])

    sink_id = logger.add(_capture, level="WARNING")
    body_calls: list[str] = []
    form_calls: list[str] = []
    original_body = StarletteRequest.body
    original_form = StarletteRequest.form

    async def _tracked_body(self):
        if "/chunks/" in self.url.path:
            body_calls.append(self.url.path)
        return await original_body(self)

    def _tracked_form(self, *args, **kwargs):
        if "/chunks/" in self.url.path:
            form_calls.append(self.url.path)
        return original_form(self, *args, **kwargs)

    monkeypatch.setattr(StarletteRequest, "body", _tracked_body)
    monkeypatch.setattr(StarletteRequest, "form", _tracked_form)
    marker = b"MODIFIED_HEADER_RAW_BODY_MUST_NOT_BE_LOGGED"
    payload = b"\xff\xd8\xff" + marker + b"x" * (128 * 1024) + b"\xff\xd9"
    assert len(payload) > 64 * 1024
    filename = f"modified-header-{uuid.uuid4().hex[:10]}.jpg"
    try:
        with _http_evidence(env):
            response = test_client.post(
                "/mp/evidence/multipart/init",
                json={
                    "project_id": env.project_id,
                    "filename": filename,
                    "file_size": len(payload),
                    "sha256": _sha(payload),
                    "content_type": "image/jpeg",
                },
            )
            assert response.status_code == 200, response.text
            session_id = response.json()["data"]["session_id"]
            chunk_path = f"/mp/evidence/multipart/{session_id}/chunks/0"
            response = test_client.put(
                chunk_path,
                content=payload,
                headers={"Content-Type": "application/octet-stream", "X-Chunk-SHA256": _sha(payload)},
            )
            assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [0]
            response = test_client.put(
                chunk_path,
                content=payload,
                headers={"Content-Type": "image/jpeg", "X-Chunk-SHA256": _sha(payload)},
            )
            assert response.status_code == 200 and response.json()["data"]["received_chunks"] == [0]

        assert body_calls == [] and form_calls == []
        assert not [item for item in warnings if "操作日志采集异常" in item]
        async with async_db_session() as db:
            chunk_logs = list(
                await db.scalars(
                    select(OperationLogModel)
                    .where(OperationLogModel.request_path == chunk_path)
                    .order_by(OperationLogModel.id)
                )
            )
        assert len(chunk_logs) == 2
        for row in chunk_logs:
            payload_text = row.request_payload or ""
            assert marker.decode() not in payload_text
            assert str(len(payload)) in payload_text
            assert '"path_params"' in payload_text and session_id in payload_text
        first_payload = chunk_logs[0].request_payload or ""
        assert "application/octet-stream" in first_payload and "stream consumed" in first_payload
        changed_payload = chunk_logs[1].request_payload or ""
        assert '"content_type": "image/jpeg"' in changed_payload
        assert "omitted" in changed_payload
    finally:
        logger.remove(sink_id)
