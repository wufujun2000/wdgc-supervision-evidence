"""移动端证据上传的公开 API 契约。"""

from datetime import datetime
from pathlib import PurePath

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config.setting import settings


class EvidenceUploadInitSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: int = Field(ge=1)
    filename: str = Field(min_length=1, max_length=255)
    file_size: int = Field(gt=0, le=50 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_type: str = Field(min_length=1, max_length=128)

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        value = value.strip()
        if not value or value in {".", ".."} or PurePath(value).name != value or "\\" in value or "\x00" in value:
            raise ValueError("文件名必须是不含路径的普通文件名")
        ext = PurePath(value).suffix.lower()
        if ext not in settings.EVIDENCE_ALLOWED_EXTENSIONS:
            raise ValueError("仅支持 jpg、jpeg、mp4、pdf 证据文件")
        return value

    @field_validator("content_type")
    @classmethod
    def validate_content_type(cls, value: str) -> str:
        return value.strip().lower()


class EvidenceUploadSessionOutSchema(BaseModel):
    """只暴露客户端所需字段，绝不包含临时路径或存储节点信息。"""

    session_id: str
    status: str
    chunk_size: int
    total_chunks: int
    received_chunks: list[int]
    expires_at: datetime
    remote_key: str
    remote_version_id: str | None
    legal_hold_status: str
    error_message: str | None
