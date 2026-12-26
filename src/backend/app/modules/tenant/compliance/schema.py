"""合规出证、法定台账、归档导出与到期受控销毁 API 契约（T-0036 B3-B）。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from evidence_contract import CATEGORY_CODES


class ComplianceEvidenceItemOutSchema(BaseModel):
    """四维检索/双向追溯证据条目（绝不暴露 object_key/version_id）。"""

    id: int
    uuid: str
    project_id: int
    project_node_id: int | None
    project_code: str
    category_code: str
    category_label: str
    stage_code: str
    node_code: str
    capture_mode: str
    media_kind: str
    shot_at: datetime
    attested_at: datetime | None
    shooter_emp_no: str
    uploader_emp_no: str
    related_doc_nos: str
    doc_nos: list[str]
    core_risk_brief: str
    media_guid: str
    site_location_desc: str | None
    rectify_flag: str | None
    supervision_inspect_no: str | None
    attach_tag: str | None
    is_accident: bool
    nonlist_scene: str | None
    sha256: str
    storage_path: str
    filename: str
    status: str
    integrity_status: str
    duty_tags: list[str]
    node_status: str | None = None
    node_process_name: str | None = None
    node_site_part: str | None = None
    node_baseline_version_id: int | None = None
    node_min_duty_role: str | None = None
    node_has_defect: bool | None = None
    retention_class: str
    disposal_state: str


class ComplianceEvidenceSearchOutSchema(BaseModel):
    """四维分页检索响应。"""

    total: int
    page_no: int
    page_size: int
    items: list[ComplianceEvidenceItemOutSchema]


class ComplianceEvidenceTraceOutSchema(BaseModel):
    """B009↔B011/文件名 双向追溯响应。"""

    mode: Literal["doc", "media"]
    query: str
    matched_count: int
    items: list[ComplianceEvidenceItemOutSchema]


class StatutoryHeaderOverrideSchema(BaseModel):
    """法定履约台账 10 项表头导出补填（严禁回写第一段建项表）。"""

    model_config = ConfigDict(extra="forbid")

    subcontractor_unit: str | None = Field(default=None, max_length=128)
    director_reg_no: str | None = Field(default=None, max_length=64)
    specialty_engineers: str | None = Field(default=None, max_length=128)
    compile_date: str | None = Field(default=None, max_length=32)


class StatutoryLedgerPreviewOutSchema(BaseModel):
    """5 张法定履约明细表结构化预览响应。"""

    project_id: int
    project_code: str
    header: dict[str, str]
    summary_rows: list[list[Any]]
    patrol_rows: list[list[Any]]
    side_station_rows: list[list[Any]]
    rectify_rows: list[list[Any]]
    acceptance_rows: list[list[Any]]


class ArchiveJobCreateSchema(BaseModel):
    """创建异步合规证据包归档任务入参。"""

    model_config = ConfigDict(extra="forbid")

    category_scope: str = Field(default="ALL", description="ALL 或 01~11 危大类别编码")
    include_statutory_tables: bool = Field(default=True, description="是否附带 5-Sheet 法定履约台账 Excel")
    header_overrides: StatutoryHeaderOverrideSchema | None = None

    @field_validator("category_scope")
    @classmethod
    def validate_scope(cls, value: str) -> str:
        val = value.strip().upper()
        if val != "ALL" and val not in CATEGORY_CODES:
            raise ValueError("category_scope 仅允许 ALL 或 01~11 危大类别编码")
        return val


class TamperedObjectDetailSchema(BaseModel):
    """SHA256 校验阻断异常明细。"""

    media_id: int
    media_guid: str
    storage_path: str
    expected_sha256: str
    computed_sha256: str | None = None
    reason: str


class ArchiveJobOutSchema(BaseModel):
    """异步归档任务公开响应（绝不暴露内部 package_path）。"""

    id: int
    uuid: str
    job_no: str
    project_id: int
    category_scope: str
    include_statutory_tables: bool
    status: str
    total_objects: int
    verified_objects: int
    tampered_count: int
    tampered_details: list[TamperedObjectDetailSchema] = Field(default_factory=list)
    package_filename: str | None = None
    package_size: int | None = None
    package_sha256: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_time: datetime


class MediaRetentionItemOutSchema(BaseModel):
    """对象级四档留存与到期判定条目。"""

    media_id: int
    media_guid: str
    category_code: str
    category_label: str
    stage_code: str
    node_code: str
    capture_mode: str
    media_kind: str
    storage_path: str
    sha256: str
    status: str
    retention_class: str
    archive_policy: str
    cloud_policy: str
    retention_years: int | None
    actual_completion_date: date | None
    retain_until_date: date | None
    risk_node_permanent_floor: bool
    disposal_state: str
    disposable: bool
    reason: str


class DisposalRecordOutSchema(BaseModel):
    """到期受控销毁审批台账公开响应（绝不暴露内部 attachment_storage_path）。"""

    id: int
    uuid: str
    project_id: int
    media_id: int
    media_guid: str
    original_sha256: str
    original_storage_path: str
    retention_class: str
    actual_completion_date: date
    retention_expires_at: date
    approval_no: str
    approver_name: str
    signed_date: date | None
    disposal_reason: str
    attachment_filename: str
    attachment_content_type: str
    attachment_size: int
    attachment_sha256: str
    operator_user_id: int
    operator_emp_no: str
    operator_name: str
    disposed_at: datetime
    cloud_lock_handoff_status: str
