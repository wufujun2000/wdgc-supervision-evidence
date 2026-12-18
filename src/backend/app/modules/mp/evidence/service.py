"""证据双层分片上传服务：2 MiB 私有聚合后，以至少 5 MiB S3 Multipart 固化。"""

import asyncio
import hashlib
import os
from collections.abc import AsyncIterable
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePath

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.config.path_conf import BASE_DIR
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.tenant_context import TenantRequestContext
from app.modules.task.storage.core.base import StorageProtocol
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.service import StorageNodeService
from app.modules.tenant.member.model import BizTenantMemberModel
from app.modules.tenant.project.model import BizProjectMemberModel, BizProjectModel
from app.utils.common_util import uuid4_str

from .model import BizEvidenceUploadChunkModel, BizEvidenceUploadSessionModel
from .schema import EvidenceUploadInitSchema, EvidenceUploadSessionOutSchema

EVIDENCE_TEMP_ROOT = BASE_DIR / "tmp" / "evidence_uploads"
SESSION_TTL = timedelta(hours=24)
_READ_SIZE = 64 * 1024
_CONTENT_TYPES = {
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".mp4": {"video/mp4"},
    ".pdf": {"application/pdf"},
}


class EvidenceUploadService:
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @staticmethod
    def _error(msg: str, code: RET = RET.ERROR) -> CustomException:
        return CustomException(msg=msg, code=code.code)

    def _identity(self) -> tuple[int, int, int]:
        context = TenantRequestContext.get()
        user_id = self.auth.user.id
        if context is None or context.tenant_id is None or context.member_id is None or user_id is None:
            raise self._error("仅企业内在职项目成员可上传证据", RET.FORBIDDEN)
        if context.read_only:
            raise self._error("当前租户上下文为只读，禁止上传证据", RET.FORBIDDEN)
        return context.tenant_id, context.member_id, user_id

    async def _ensure_project_member(self, project_id: int, tenant_id: int, member_id: int, user_id: int) -> None:
        """平台权限不能替代企业成员身份与当前项目任命。"""
        stmt = (
            select(BizProjectMemberModel.id)
            .join(BizTenantMemberModel, BizTenantMemberModel.id == BizProjectMemberModel.member_id)
            .join(BizProjectModel, BizProjectModel.id == BizProjectMemberModel.project_id)
            .where(
                BizProjectMemberModel.project_id == project_id,
                BizProjectMemberModel.member_id == member_id,
                BizProjectMemberModel.tenant_id == tenant_id,
                BizProjectMemberModel.status == 0,
                BizProjectMemberModel.is_deleted.is_(False),
                BizTenantMemberModel.tenant_id == tenant_id,
                BizTenantMemberModel.user_id == user_id,
                BizTenantMemberModel.status == 0,
                BizTenantMemberModel.is_deleted.is_(False),
                BizProjectModel.tenant_id == tenant_id,
                BizProjectModel.is_deleted.is_(False),
            )
        )
        if await self.db.scalar(stmt) is None:
            raise self._error("当前账号不是该项目在任成员，禁止访问证据上传会话", RET.FORBIDDEN)

    async def _identity_for_project(self, project_id: int) -> tuple[int, int]:
        tenant_id, member_id, user_id = self._identity()
        await self._ensure_project_member(project_id, tenant_id, member_id, user_id)
        return tenant_id, user_id

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @classmethod
    def _expired(cls, value: datetime) -> bool:
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value <= cls._now()

    @staticmethod
    def _unlink(path: str | Path) -> None:
        try:
            Path(path).unlink()
        except FileNotFoundError:
            pass

    @staticmethod
    def _preallocate(path: Path, file_size: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.truncate(file_size)
            stream.flush()
            os.fsync(stream.fileno())

    @staticmethod
    def _write_at(path: str, offset: int, payload: bytes) -> None:
        with Path(path).open("r+b", buffering=0) as stream:
            stream.seek(offset)
            written = stream.write(payload)
            if written != len(payload):
                raise OSError("证据分片写入不完整")
            os.fsync(stream.fileno())

    @staticmethod
    def _validate_complete_file(path: str, expected_size: int, expected_sha256: str, ext: str) -> None:
        file_path = Path(path)
        if file_path.stat().st_size != expected_size:
            raise EvidenceUploadService._error("聚合文件大小与声明不一致，请重新上传")
        with file_path.open("rb") as stream:
            header = stream.read(16)
            if ext in {".jpg", ".jpeg"}:
                valid = expected_size >= 4 and header.startswith(b"\xff\xd8\xff")
                if valid:
                    stream.seek(-2, os.SEEK_END)
                    valid = stream.read(2) == b"\xff\xd9"
            elif ext == ".pdf":
                stream.seek(max(0, expected_size - 1024))
                valid = header.startswith(b"%PDF-") and b"%%EOF" in stream.read()
            else:
                box_size = int.from_bytes(header[:4], "big") if len(header) >= 8 else 0
                valid = expected_size >= 16 and box_size >= 16 and header[4:8] == b"ftyp"
            if not valid:
                raise EvidenceUploadService._error("文件内容与扩展名或文件签名不一致")
            stream.seek(0)
            digest = hashlib.sha256()
            while payload := stream.read(1024 * 1024):
                digest.update(payload)
        if digest.hexdigest() != expected_sha256:
            raise EvidenceUploadService._error("完整文件 SHA256 校验失败")

    @staticmethod
    async def _read_exact_chunk(stream: AsyncIterable[bytes], expected_size: int) -> bytes:
        """原始 Body 最多保留 expected+1 字节，超限立即拒绝，不继续读取。"""
        payload = bytearray()
        async for part in stream:
            remaining = expected_size + 1 - len(payload)
            if remaining > 0:
                payload.extend(part[:remaining])
            if len(payload) > expected_size:
                raise EvidenceUploadService._error("分片 Body 超过该序号允许的字节数")
        if len(payload) != expected_size:
            raise EvidenceUploadService._error(f"分片大小错误，应为 {expected_size} 字节")
        return bytes(payload)

    async def _out(self, session: BizEvidenceUploadSessionModel) -> EvidenceUploadSessionOutSchema:
        indices = await self.db.scalars(
            select(BizEvidenceUploadChunkModel.chunk_index)
            .where(
                BizEvidenceUploadChunkModel.session_id == session.id,
                BizEvidenceUploadChunkModel.tenant_id == session.tenant_id,
                BizEvidenceUploadChunkModel.is_deleted.is_(False),
            )
            .order_by(BizEvidenceUploadChunkModel.chunk_index)
        )
        return EvidenceUploadSessionOutSchema(
            session_id=session.uuid,
            status=session.status,
            chunk_size=session.chunk_size,
            total_chunks=session.total_chunks,
            received_chunks=list(indices),
            expires_at=session.expires_at,
            remote_key=session.remote_key,
            remote_version_id=session.remote_version_id,
            legal_hold_status=session.legal_hold_status,
            error_message=session.error_message,
        )

    async def _get(self, session_id: str, *, lock: bool = False) -> BizEvidenceUploadSessionModel:
        tenant_id, member_id, user_id = self._identity()
        stmt = select(BizEvidenceUploadSessionModel).where(
            BizEvidenceUploadSessionModel.uuid == session_id,
            BizEvidenceUploadSessionModel.tenant_id == tenant_id,
            BizEvidenceUploadSessionModel.created_id == user_id,
            BizEvidenceUploadSessionModel.is_deleted.is_(False),
        )
        if lock:
            stmt = stmt.with_for_update()
        session = await self.db.scalar(stmt)
        if session is None:
            raise self._error("证据上传会话不存在", RET.NOT_FOUND)
        await self._ensure_project_member(session.project_id, tenant_id, member_id, user_id)
        return session

    async def _cleanup_expired(self, tenant_id: int) -> None:
        sessions = list(
            await self.db.scalars(
                select(BizEvidenceUploadSessionModel).where(
                    BizEvidenceUploadSessionModel.tenant_id == tenant_id,
                    BizEvidenceUploadSessionModel.status.in_(["uploading", "failed"]),
                    BizEvidenceUploadSessionModel.is_deleted.is_(False),
                )
            )
        )
        for item in sessions:
            if not self._expired(item.expires_at):
                continue
            await asyncio.to_thread(self._unlink, item.temp_path)
            item.status = "aborted"
            item.error_message = "上传会话已过期"
            item.lock_version += 1

    async def create(self, data: EvidenceUploadInitSchema) -> EvidenceUploadSessionOutSchema:
        tenant_id, user_id = await self._identity_for_project(data.project_id)
        ext = PurePath(data.filename).suffix.lower()
        max_size = settings.EVIDENCE_PHOTO_MAX_SIZE if ext in {".jpg", ".jpeg"} else settings.EVIDENCE_VIDEO_MAX_SIZE
        if data.file_size > max_size:
            raise self._error(f"{ext} 证据文件不能超过 {max_size // (1024 * 1024)} MiB")
        if data.content_type not in _CONTENT_TYPES[ext]:
            raise self._error("ContentType 与证据文件扩展名不匹配")

        await self._cleanup_expired(tenant_id)
        source = await StorageNodeService(self.auth, self.db).get_active_source()
        if StorageProtocol(source.protocol) is not StorageProtocol.S3:
            raise self._error("默认存储节点不是 S3，无法固化证据")

        session_uuid = uuid4_str()
        temp_path = EVIDENCE_TEMP_ROOT / f"{session_uuid}.part"
        remote_key = f"evidence/{tenant_id}/{data.project_id}/{session_uuid}{ext}"
        chunk_size = settings.EVIDENCE_CHUNK_SIZE
        session = BizEvidenceUploadSessionModel(
            uuid=session_uuid,
            tenant_id=tenant_id,
            project_id=data.project_id,
            storage_node_id=source.id,
            filename=data.filename,
            normalized_ext=ext,
            file_size=data.file_size,
            sha256=data.sha256,
            content_type=data.content_type,
            chunk_size=chunk_size,
            total_chunks=(data.file_size + chunk_size - 1) // chunk_size,
            temp_path=str(temp_path),
            status="uploading",
            expires_at=self._now() + SESSION_TTL,
            remote_key=remote_key,
            legal_hold_status="pending",
            lock_version=1,
            created_id=user_id,
            updated_id=user_id,
        )
        try:
            await asyncio.to_thread(self._preallocate, temp_path, data.file_size)
        except FileExistsError as exc:
            raise self._error("上传会话临时文件冲突，请重试", RET.CONFLICT) from exc
        self.db.add(session)
        await self.db.flush()
        return await self._out(session)

    async def get(self, session_id: str) -> EvidenceUploadSessionOutSchema:
        return await self._out(await self._get(session_id))

    async def put_chunk(
        self,
        session_id: str,
        chunk_index: int,
        chunk_sha256: str,
        stream: AsyncIterable[bytes],
    ) -> EvidenceUploadSessionOutSchema:
        session = await self._get(session_id, lock=True)
        if session.status not in {"uploading", "failed"}:
            raise self._error("当前会话状态禁止写入分片", RET.CONFLICT)
        if self._expired(session.expires_at):
            raise self._error("上传会话已过期", RET.CONFLICT)
        if chunk_index < 0 or chunk_index >= session.total_chunks:
            raise self._error("分片序号超出范围")
        offset = chunk_index * session.chunk_size
        expected_size = min(session.chunk_size, session.file_size - offset)
        existing = await self.db.scalar(
            select(BizEvidenceUploadChunkModel).where(
                BizEvidenceUploadChunkModel.session_id == session.id,
                BizEvidenceUploadChunkModel.chunk_index == chunk_index,
                BizEvidenceUploadChunkModel.is_deleted.is_(False),
            )
        )
        if existing is not None:
            if existing.sha256 == chunk_sha256 and existing.chunk_size == expected_size:
                return await self._out(session)
            raise self._error("该分片序号已登记不同内容，禁止覆盖", RET.CONFLICT)

        payload = await self._read_exact_chunk(stream, expected_size)
        if hashlib.sha256(payload).hexdigest() != chunk_sha256:
            raise self._error("分片 SHA256 校验失败")
        # 文件先写并 fsync；若随后数据库登记失败，客户端可用相同序号与哈希安全重写。
        await asyncio.to_thread(self._write_at, session.temp_path, offset, payload)
        self.db.add(
            BizEvidenceUploadChunkModel(
                tenant_id=session.tenant_id,
                session_id=session.id,
                chunk_index=chunk_index,
                chunk_size=expected_size,
                sha256=chunk_sha256,
                created_id=session.created_id,
                updated_id=session.created_id,
            )
        )
        session.status = "uploading"
        session.error_message = None
        session.lock_version += 1
        await self.db.flush()
        return await self._out(session)

    async def abort(self, session_id: str) -> EvidenceUploadSessionOutSchema:
        session = await self._get(session_id, lock=True)
        if session.status in {"done", "remote_uploading"}:
            raise self._error("已固化或正在远端上传的证据会话不可终止", RET.CONFLICT)
        if session.status != "aborted":
            session.status = "aborted"
            session.error_message = "上传会话已由用户终止"
            session.lock_version += 1
            await asyncio.to_thread(self._unlink, session.temp_path)
            await self.db.flush()
        # 故意不调用任何远端删除：已生成版本及其 LegalHold 均不可被此接口破坏。
        return await self._out(session)

    async def complete(self, session_id: str) -> EvidenceUploadSessionOutSchema:
        session = await self._get(session_id, lock=True)
        if session.status == "done":
            return await self._out(session)
        if session.status == "remote_uploading":
            raise self._error("证据正在远端上传，请勿重复最终化", RET.CONFLICT)
        if session.status != "uploading" and session.status != "failed":
            raise self._error("当前会话状态不可最终化", RET.CONFLICT)
        if self._expired(session.expires_at):
            raise self._error("上传会话已过期", RET.CONFLICT)

        received = await self.db.scalar(
            select(func.count(BizEvidenceUploadChunkModel.id)).where(
                BizEvidenceUploadChunkModel.session_id == session.id,
                BizEvidenceUploadChunkModel.is_deleted.is_(False),
            )
        )
        if received != session.total_chunks:
            raise self._error(f"证据分片不完整：已收到 {received or 0}/{session.total_chunks}", RET.CONFLICT)
        await asyncio.to_thread(
            self._validate_complete_file,
            session.temp_path,
            session.file_size,
            session.sha256,
            session.normalized_ext,
        )

        expected_version = session.lock_version
        result = await self.db.execute(
            update(BizEvidenceUploadSessionModel)
            .where(
                BizEvidenceUploadSessionModel.id == session.id,
                BizEvidenceUploadSessionModel.lock_version == expected_version,
                BizEvidenceUploadSessionModel.status.in_(["uploading", "failed"]),
            )
            .values(status="remote_uploading", error_message=None, lock_version=expected_version + 1)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await self.db.rollback()
            current = await self._get(session_id)
            if current.status == "done":
                return await self._out(current)
            raise self._error("证据最终化状态已变化，请查询后重试", RET.CONFLICT)
        # 远端 IO 前提交状态，避免长事务；条件更新防止并发重复上传。
        # db_getter 的 session.begin() 上下文在显式 commit 后不可继续执行 SQL，
        # 因此远端阶段和 DONE 落库使用独立短会话，请求会话只承担进入 remote_uploading 的原子条件更新。
        await self.db.commit()
        self.db.expire_all()

        async with async_db_session() as remote_db:
            remote_service = EvidenceUploadService(self.auth, remote_db)
            remote_session = await remote_service._get(session_id)
            try:
                source = await StorageNodeService(self.auth, remote_db).get_active_source(remote_session.storage_node_id)
                if StorageProtocol(source.protocol) is not StorageProtocol.S3:
                    raise self._error("会话绑定的存储节点不是 S3")
                config = StorageNodeService._build_config(source).model_copy(
                    update={"multipart_part_size": 5, "multipart_concurrency": 2, "multipart_memory_budget": 32}
                )
                adapter = StorageAdapterFactory.create(config)
                if not isinstance(adapter, S3StorageAdapter):
                    raise self._error("证据存储适配器类型错误")
                try:
                    remote_key, version_id = await adapter.upload_evidence(
                        remote_session.temp_path,
                        remote_session.remote_key,
                        sha256=remote_session.sha256,
                        content_type=remote_session.content_type,
                    )
                finally:
                    await adapter.close()
            except Exception as exc:
                logger.exception(f"证据远端固化失败: session={remote_session.uuid}")
                remote_session.status = "failed"
                remote_session.error_message = "证据远端固化失败，请重试"
                remote_session.lock_version += 1
                await remote_db.commit()
                raise self._error("证据远端固化失败，请重试") from exc

            temp_path = remote_session.temp_path
            remote_session.status = "done"
            remote_session.remote_key = remote_key
            remote_session.remote_version_id = version_id
            remote_session.legal_hold_status = "on"
            remote_session.error_message = None
            remote_session.lock_version += 1
            await remote_db.commit()
            result = await remote_service._out(remote_session)

        await asyncio.to_thread(self._unlink, temp_path)
        return result
