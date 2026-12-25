"""租户侧证据只读服务（复用媒体核心唯一可见性谓词，不暴露任何上传/草稿/seal 写入口）。"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base_schema import AuthSchema
from app.modules.mp.evidence.media_service import EvidenceMediaService
from app.modules.mp.evidence.schema import (
    EvidenceHashVerifyOutSchema,
    EvidenceMediaOutSchema,
    EvidencePreviewOutSchema,
)


class TenantEvidenceService:
    """PC/租户侧只读查阅门面：仅委托只读方法。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self._media = EvidenceMediaService(auth, db)

    async def list_media(self, project_id: int) -> list[EvidenceMediaOutSchema]:
        return await self._media.list_media(project_id)

    async def get_media(self, media_id: int) -> EvidenceMediaOutSchema:
        return await self._media.get_media(media_id)

    async def preview_media(self, media_id: int) -> EvidencePreviewOutSchema:
        return await self._media.preview_media(media_id)

    async def verify_media_hash(self, media_id: int) -> EvidenceHashVerifyOutSchema:
        return await self._media.verify_media_hash(media_id)
