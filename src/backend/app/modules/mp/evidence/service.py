"""证据双层分片上传服务：2 MiB 私有聚合后，以至少 5 MiB S3 Multipart 固化。"""

import asyncio
import hashlib
import os
import stat
from collections.abc import AsyncIterable
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePath
from typing import BinaryIO

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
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
from app.modules.tenant.project.schema import ProjectStatus
from app.utils.common_util import uuid4_str

from .model import BizEvidenceUploadChunkModel, BizEvidenceUploadSessionModel
from .schema import EvidenceUploadInitSchema, EvidenceUploadSessionOutSchema

EVIDENCE_TEMP_ROOT = BASE_DIR / "tmp" / "evidence_uploads"
SESSION_TTL = timedelta(hours=24)
REMOTE_UPLOAD_LEASE = timedelta(minutes=15)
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

    async def _ensure_project_member(
        self,
        project_id: int,
        tenant_id: int,
        member_id: int,
        user_id: int,
        *,
        require_writable: bool = False,
    ) -> None:
        """平台权限不能替代企业成员身份与当前项目任命；写路径另行要求项目在监。"""
        stmt = (
            select(BizProjectModel.status)
            .join(BizProjectMemberModel, BizProjectMemberModel.project_id == BizProjectModel.id)
            .join(BizTenantMemberModel, BizTenantMemberModel.id == BizProjectMemberModel.member_id)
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
        project_status = await self.db.scalar(stmt)
        if project_status is None:
            raise self._error("当前账号不是该项目在任成员，禁止访问证据上传会话", RET.FORBIDDEN)
        if require_writable and project_status != ProjectStatus.IN_SUPERVISION:
            raise CustomException(
                msg="仅在监状态项目允许写入证据上传会话",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )

    async def _identity_for_project(self, project_id: int, *, require_writable: bool = False) -> tuple[int, int]:
        tenant_id, member_id, user_id = self._identity()
        await self._ensure_project_member(project_id, tenant_id, member_id, user_id, require_writable=require_writable)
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
    def _temp_exists(path: str) -> bool:
        return Path(path).is_file()

    @staticmethod
    def _ensure_private_directory(path: Path, *, create: bool) -> None:
        created = False
        if create:
            try:
                path.mkdir(mode=0o700, parents=True)
            except FileExistsError:
                pass
            else:
                created = True
        if os.name != "posix":
            return
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise OSError("证据临时路径不是目录")
        if created:
            # mkdir 的 mode 会受 umask 影响，新建后必须显式修正；既有异常目录则直接拒绝。
            os.chmod(path, 0o700, follow_symlinks=False)
            info = path.lstat()
        if stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError("证据临时目录权限必须为 0700")

    @staticmethod
    def _check_private_file(stream: BinaryIO) -> None:
        if os.name != "posix":
            return
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
            raise PermissionError("证据临时文件必须为权限 0600 的普通文件")

    @staticmethod
    def _preallocate(path: Path, file_size: int) -> None:
        EvidenceUploadService._ensure_private_directory(path.parent, create=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o600)
        try:
            stream = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            EvidenceUploadService._unlink(path)
            raise
        try:
            with stream:
                if os.name == "posix":
                    os.fchmod(stream.fileno(), 0o600)
                EvidenceUploadService._check_private_file(stream)
                stream.truncate(file_size)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            EvidenceUploadService._unlink(path)
            raise

    @staticmethod
    def _write_at(path: str, offset: int, payload: bytes) -> None:
        file_path = Path(path)
        EvidenceUploadService._ensure_private_directory(file_path.parent, create=False)
        flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(file_path, flags), "r+b", buffering=0) as stream:
            EvidenceUploadService._check_private_file(stream)
            stream.seek(offset)
            written = stream.write(payload)
            if written != len(payload):
                raise OSError("证据分片写入不完整")
            os.fsync(stream.fileno())

    @staticmethod
    def _validate_complete_file(path: str, expected_size: int, expected_sha256: str, ext: str) -> None:
        file_path = Path(path)
        EvidenceUploadService._ensure_private_directory(file_path.parent, create=False)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(file_path, flags), "rb") as stream:
            EvidenceUploadService._check_private_file(stream)
            if os.fstat(stream.fileno()).st_size != expected_size:
                raise EvidenceUploadService._error("聚合文件大小与声明不一致，请重新上传")
            header = stream.read(16)
            if ext in {".jpg", ".jpeg"}:
                valid = expected_size >= 4 and header.startswith(b"\xff\xd8\xff")
                if valid:
                    tail_size = min(expected_size, 65536)
                    stream.seek(expected_size - tail_size)
                    valid = b"\xff\xd9" in stream.read(tail_size)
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
            legal_hold_status=session.legal_hold_status,
            error_message=session.error_message,
        )

    async def _get(
        self,
        session_id: str,
        *,
        lock: bool = False,
        require_writable: bool = False,
    ) -> BizEvidenceUploadSessionModel:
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
        await self._ensure_project_member(
            session.project_id,
            tenant_id,
            member_id,
            user_id,
            require_writable=require_writable,
        )
        return session

    async def _mark_expired(self, session: BizEvidenceUploadSessionModel, message: str = "上传会话已过期") -> None:
        await asyncio.to_thread(self._unlink, session.temp_path)
        session.status = "expired"
        session.error_message = message
        session.lock_version += 1

    async def _cleanup_expired(self, tenant_id: int) -> None:
        # 范围扫描只读候选；逐行条件更新避免范围 FOR UPDATE 与会话状态迁移形成反向锁顺序。
        now = self._now()
        lease_cutoff = now - REMOTE_UPLOAD_LEASE
        sessions = list(
            await self.db.scalars(
                select(BizEvidenceUploadSessionModel).where(
                    BizEvidenceUploadSessionModel.tenant_id == tenant_id,
                    or_(
                        and_(
                            BizEvidenceUploadSessionModel.status.in_(["uploading", "failed"]),
                            BizEvidenceUploadSessionModel.expires_at <= now,
                        ),
                        and_(
                            BizEvidenceUploadSessionModel.status == "remote_uploading",
                            BizEvidenceUploadSessionModel.expires_at <= now,
                            or_(
                                BizEvidenceUploadSessionModel.remote_started_at.is_(None),
                                BizEvidenceUploadSessionModel.remote_started_at <= lease_cutoff,
                            ),
                        ),
                    ),
                    BizEvidenceUploadSessionModel.is_deleted.is_(False),
                )
            )
        )
        for item in sessions:
            if item.status == "remote_uploading":
                token_condition = (
                    BizEvidenceUploadSessionModel.finalization_token.is_(None)
                    if item.finalization_token is None
                    else BizEvidenceUploadSessionModel.finalization_token == item.finalization_token
                )
                statement = update(BizEvidenceUploadSessionModel).where(
                    BizEvidenceUploadSessionModel.id == item.id,
                    BizEvidenceUploadSessionModel.lock_version == item.lock_version,
                    BizEvidenceUploadSessionModel.status == "remote_uploading",
                    token_condition,
                    BizEvidenceUploadSessionModel.expires_at <= now,
                    or_(
                        BizEvidenceUploadSessionModel.remote_started_at.is_(None),
                        BizEvidenceUploadSessionModel.remote_started_at <= lease_cutoff,
                    ),
                )
            else:
                statement = update(BizEvidenceUploadSessionModel).where(
                    BizEvidenceUploadSessionModel.id == item.id,
                    BizEvidenceUploadSessionModel.lock_version == item.lock_version,
                    BizEvidenceUploadSessionModel.status.in_(["uploading", "failed"]),
                    BizEvidenceUploadSessionModel.expires_at <= now,
                )
            result = await self.db.execute(
                statement.values(
                    status="expired",
                    error_message="上传会话已过期",
                    lock_version=item.lock_version + 1,
                ).execution_options(synchronize_session=False)
            )
            if result.rowcount == 1:
                await asyncio.to_thread(self._unlink, item.temp_path)

    async def create(self, data: EvidenceUploadInitSchema) -> EvidenceUploadSessionOutSchema:
        tenant_id, user_id = await self._identity_for_project(data.project_id, require_writable=True)
        ext = PurePath(data.filename).suffix.lower()
        max_size = settings.EVIDENCE_VIDEO_MAX_SIZE if ext == ".mp4" else settings.EVIDENCE_PHOTO_MAX_SIZE
        if data.file_size > max_size:
            raise self._error(f"{ext} 证据文件不能超过 {max_size // (1024 * 1024)} MiB")
        if data.content_type not in _CONTENT_TYPES[ext]:
            raise self._error("ContentType 与证据文件扩展名不匹配")

        await self._cleanup_expired(tenant_id)
        source = await StorageNodeService(self.auth, self.db).get_active_source_for_evidence()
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
        try:
            self.db.add(session)
            await self.db.flush()
            result = await self._out(session)
            # 响应前提交，确保会话对紧随其后的分片请求可见；失败时删除预建临时文件。
            await self.db.commit()
            return result
        except Exception:
            await asyncio.to_thread(self._unlink, temp_path)
            raise

    async def get(self, session_id: str) -> EvidenceUploadSessionOutSchema:
        # 行锁防止过期写与 complete 的最终化认领在临界时间互相覆盖。
        session = await self._get(session_id, lock=True)
        if session.status in {"uploading", "failed"}:
            expired = self._expired(session.expires_at)
            temp_exists = await asyncio.to_thread(self._temp_exists, session.temp_path)
            if expired or not temp_exists:
                message = "上传会话已过期" if expired else "聚合临时文件不可用，请重新创建上传会话"
                await self._mark_expired(session, message)
                result = await self._out(session)
                await self.db.commit()
                return result
        return await self._out(session)

    async def put_chunk(
        self,
        session_id: str,
        chunk_index: int,
        chunk_sha256: str,
        stream: AsyncIterable[bytes],
    ) -> EvidenceUploadSessionOutSchema:
        session = await self._get(session_id, lock=True, require_writable=True)
        if session.status not in {"uploading", "failed"}:
            raise self._error("当前会话状态禁止写入分片", RET.CONFLICT)
        if self._expired(session.expires_at):
            await self._mark_expired(session)
            await self.db.commit()
            raise self._error("上传会话已过期", RET.CONFLICT)
        if not await asyncio.to_thread(self._temp_exists, session.temp_path):
            await self._mark_expired(session, "聚合临时文件不可用，请重新创建上传会话")
            await self.db.commit()
            raise self._error("聚合临时文件不可用，请重新创建上传会话", RET.CONFLICT)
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
        # 故意不调用任何远端删除：已生成版本受防篡改保护，且删除/锁由独立服务按审批边界处理。
        return await self._out(session)

    async def complete(self, session_id: str) -> EvidenceUploadSessionOutSchema:
        session = await self._get(session_id, lock=True, require_writable=True)
        if session.status == "done":
            return await self._out(session)
        started_at = self._now()
        lease_cutoff = started_at - REMOTE_UPLOAD_LEASE
        initial_status = session.status
        if initial_status == "remote_uploading":
            if session.remote_started_at is not None and not self._expired(session.remote_started_at + REMOTE_UPLOAD_LEASE):
                raise self._error("证据正在远端上传，请勿重复最终化", RET.CONFLICT)
            if not await asyncio.to_thread(self._temp_exists, session.temp_path):
                await self._mark_expired(session, "聚合临时文件不可用，请重新创建上传会话")
                await self.db.commit()
                raise self._error("聚合临时文件不可用，请重新创建上传会话", RET.CONFLICT)
        elif initial_status not in {"uploading", "failed"}:
            raise self._error("当前会话状态不可最终化", RET.CONFLICT)
        if initial_status in {"uploading", "failed"}:
            if self._expired(session.expires_at):
                await self._mark_expired(session)
                await self.db.commit()
                raise self._error("上传会话已过期", RET.CONFLICT)
            if not await asyncio.to_thread(self._temp_exists, session.temp_path):
                await self._mark_expired(session, "聚合临时文件不可用，请重新创建上传会话")
                await self.db.commit()
                raise self._error("聚合临时文件不可用，请重新创建上传会话", RET.CONFLICT)

        received = await self.db.scalar(
            select(func.count(BizEvidenceUploadChunkModel.id)).where(
                BizEvidenceUploadChunkModel.session_id == session.id,
                BizEvidenceUploadChunkModel.is_deleted.is_(False),
            )
        )
        if received != session.total_chunks:
            raise self._error(f"证据分片不完整：已收到 {received or 0}/{session.total_chunks}", RET.CONFLICT)
        # 过期 remote_uploading 租约重认领前同样必须复核完整临时文件（存在/大小/魔数/全文件SHA256）。
        await asyncio.to_thread(
            self._validate_complete_file,
            session.temp_path,
            session.file_size,
            session.sha256,
            session.normalized_ext,
        )

        expected_version = session.lock_version
        finalization_token = uuid4_str()
        claimable = or_(
            BizEvidenceUploadSessionModel.status.in_(["uploading", "failed"]),
            and_(
                BizEvidenceUploadSessionModel.status == "remote_uploading",
                or_(
                    BizEvidenceUploadSessionModel.remote_started_at.is_(None),
                    BizEvidenceUploadSessionModel.remote_started_at <= lease_cutoff,
                ),
            ),
        )
        result = await self.db.execute(
            update(BizEvidenceUploadSessionModel)
            .where(
                BizEvidenceUploadSessionModel.id == session.id,
                BizEvidenceUploadSessionModel.lock_version == expected_version,
                claimable,
            )
            .values(
                status="remote_uploading",
                error_message=None,
                remote_started_at=started_at,
                finalization_token=finalization_token,
                lock_version=expected_version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await self.db.rollback()
            current = await self._get(session_id)
            if current.status == "done":
                return await self._out(current)
            raise self._error("证据最终化状态已变化，请查询后重试", RET.CONFLICT)
        # 每次最终化先原子认领唯一令牌并提交租约，远端 IO 不持有数据库事务。
        # 后续 DONE/failed 均以 remote_uploading + token 为条件，旧请求不能覆盖新认领的结果。
        await self.db.commit()
        self.db.expire_all()

        async with async_db_session() as remote_db:
            remote_service = EvidenceUploadService(self.auth, remote_db)
            remote_session = await remote_service._get(session_id)
            if remote_session.finalization_token != finalization_token:
                raise self._error("证据最终化租约已被重新认领，请查询后重试", RET.CONFLICT)
            try:
                source = await StorageNodeService(self.auth, remote_db).get_active_source_for_evidence(remote_session.storage_node_id)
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
                failed = await remote_db.execute(
                    update(BizEvidenceUploadSessionModel)
                    .where(
                        BizEvidenceUploadSessionModel.id == remote_session.id,
                        BizEvidenceUploadSessionModel.status == "remote_uploading",
                        BizEvidenceUploadSessionModel.finalization_token == finalization_token,
                    )
                    .values(
                        status="failed",
                        error_message="证据远端固化失败，请重试",
                        lock_version=remote_session.lock_version + 1,
                    )
                    .execution_options(synchronize_session=False)
                )
                if failed.rowcount == 1:
                    await remote_db.commit()
                else:
                    await remote_db.rollback()
                raise self._error("证据远端固化失败，请重试", RET.BAD_GATEWAY) from exc

            temp_path = remote_session.temp_path
            done = await remote_db.execute(
                update(BizEvidenceUploadSessionModel)
                .where(
                    BizEvidenceUploadSessionModel.id == remote_session.id,
                    BizEvidenceUploadSessionModel.status == "remote_uploading",
                    BizEvidenceUploadSessionModel.finalization_token == finalization_token,
                )
                .values(
                    status="done",
                    remote_key=remote_key,
                    remote_version_id=version_id,
                    error_message=None,
                    lock_version=remote_session.lock_version + 1,
                )
                .execution_options(synchronize_session=False)
            )
            if done.rowcount != 1:
                await remote_db.rollback()
                raise self._error("证据最终化租约已失效，禁止覆盖新结果", RET.CONFLICT)
            await remote_db.commit()
            await asyncio.to_thread(self._unlink, temp_path)
            await remote_db.refresh(remote_session)
            result = await remote_service._out(remote_session)

        return result
