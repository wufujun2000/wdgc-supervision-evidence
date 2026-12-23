"""移动端证据上传与媒体草稿的公开 API 契约。"""

from datetime import datetime
from pathlib import PurePath
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.config.setting import settings
from evidence_contract import AttachTag, MediaKind, NonListScene


class EvidenceUploadInitSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: int = Field(ge=1)
    filename: str = Field(min_length=1, max_length=255)
    file_size: int = Field(gt=0, le=settings.EVIDENCE_VIDEO_MAX_SIZE)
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
    """只暴露客户端所需字段，绝不包含物理键、VersionId、临时路径或存储节点信息。"""

    session_id: str
    status: str
    chunk_size: int
    total_chunks: int
    received_chunks: list[int]
    expires_at: datetime
    legal_hold_status: str
    error_message: str | None


class EvidenceMediaDraftCreateSchema(BaseModel):
    """创建媒体草稿（B301/B302/B303/B304、物理键与 VersionId 由服务端派生，严禁客户端提交）。"""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=64, description="已完成远端固化的上传会话UUID")
    project_node_id: int | None = Field(default=None, ge=1, description="项目实际节点ID（清单媒体必填，00为空）")
    nonlist_scene: NonListScene | None = Field(default=None, description="00非清单区场景（清单媒体禁填）")
    stage_code: Literal["01", "02", "03"] | None = Field(
        default=None, description="00非清单影像的B003阶段编码（清单媒体由节点快照派生）"
    )
    media_kind: MediaKind = Field(description="B006 介质类型（须与上传文件扩展名一致）")
    shot_at: datetime = Field(description="B007 拍摄时间（带时区，UTC毫秒规范化）")
    client_clock: datetime = Field(description="客户端校准后的当前时钟（显式传入，不复用历史B007）")
    related_doc_nos: str = Field(default="", max_length=512, description="B009 关联纸质单据编号（英文逗号分隔）")
    core_risk_brief: str = Field(min_length=1, max_length=256, description="B010 核心风险简述")
    media_guid: UUID = Field(description="B011 影像全局GUID（客户端生成）")
    gps: str | None = Field(default=None, max_length=64, description="B101 GPS坐标 lat,lon")
    bim_component_code: str | None = Field(default=None, max_length=64, description="B102 BIM构件编码")
    site_location_desc: str | None = Field(default=None, max_length=128, description="B103 现场部位描述")
    supplement_note: str | None = Field(default=None, max_length=50, description="B104 影像补充说明")
    rectify_flag: Literal["QZ", "GZ", "HW"] | None = Field(default=None, description="B105 整改闭环标识")
    supervision_inspect_no: str | None = Field(default=None, max_length=64, description="B106 监管督查编号")
    attach_tag: AttachTag | None = Field(default=None, description="文件名附加标识（QZ/GZ/HW/LZ/YJ/JC）")
    seq: int | None = Field(default=None, ge=1, le=9999, description="文件名同秒防撞序号")

    @field_validator("shot_at", "client_clock")
    @classmethod
    def validate_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("时间必须带时区")
        return value

    @field_validator("rectify_flag", mode="before")
    @classmethod
    def normalize_rectify_flag(cls, value: object) -> object:
        if value in (None, "", "无"):
            return None
        return value

    @model_validator(mode="after")
    def validate_media_target(self) -> "EvidenceMediaDraftCreateSchema":
        if self.project_node_id is None and self.nonlist_scene is None:
            raise ValueError("媒体草稿必须关联 project_node_id 或填写 00 nonlist_scene")
        if self.project_node_id is not None and self.nonlist_scene is not None:
            raise ValueError("project_node_id 与 00 nonlist_scene 互斥")
        if self.nonlist_scene is not None and self.stage_code is None:
            raise ValueError("00 非清单影像必须提供 stage_code")
        if self.project_node_id is not None and self.stage_code is not None:
            raise ValueError("清单媒体阶段编码由节点快照派生，禁止提交 stage_code")
        return self


class EvidenceMediaOutSchema(BaseModel):
    """媒体台账公开输出（绝不暴露 object_key/version_id/temp_path/存储节点配置）。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    uuid: str
    tenant_id: int
    project_id: int
    project_node_id: int | None
    status: str
    integrity_status: str
    lock_status: str
    project_code: str
    category_code: str
    stage_code: str
    node_code: str
    capture_mode: str
    media_kind: str
    shot_at: datetime
    shooter_emp_no: str
    related_doc_nos: str
    core_risk_brief: str
    media_guid: str
    gps: str | None = None
    bim_component_code: str | None = None
    site_location_desc: str | None = None
    supplement_note: str | None = None
    rectify_flag: str | None = None
    supervision_inspect_no: str | None = None
    ai_risk_labels: str | None = None
    ai_confidence: float | None = None
    ai_snapshot_ref: str | None = None
    sha256: str
    attested_at: datetime | None = None
    uploader_emp_no: str
    storage_path: str
    client_clock_drift_ms: int | None = None
    chain_tx_hash: str | None = None
    nonlist_scene: str | None = None
    attach_tag: str | None = None
    is_accident: bool
    min_duty_role: str | None = None
    created_id: int | None = None
    created_time: datetime
    updated_time: datetime


class EvidenceMediaDraftDeleteOutSchema(BaseModel):
    """草稿软删结果（不执行远端删除）。"""

    id: int
    deleted: bool = True


class EvidencePreviewOutSchema(BaseModel):
    """受控预览预签名响应（不返回内部 object_key/version_id）。"""

    url: str
    expires_in: int


class EvidenceHashVerifyOutSchema(BaseModel):
    """即时哈希核验响应。"""

    media_id: int
    integrity_status: str
    sha256: str
    verified: bool = True
