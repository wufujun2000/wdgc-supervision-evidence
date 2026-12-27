"""项目实际节点台账与总监审查批注 Schema（DEC-005）。"""

import re
from datetime import UTC, date, datetime, timedelta, timezone
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_CN_TZ = timezone(timedelta(hours=8))
_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ProjectNodeStatus(StrEnum):
    """项目节点极简四态（DEC-005：无审核流与打回流）。"""

    PENDING = "pending"  # 待留证
    CLOSED_NORMAL = "closed_normal"  # 已闭环（正常）
    PENDING_RECTIFY = "pending_rectify"  # 待整改复查
    CLOSED_RECTIFIED = "closed_rectified"  # 已闭环（隐患已销项）


class ProjectNodeCreateSchema(BaseModel):
    """添加项目实际节点（SZ/SP/SA 按工点部位从锁定基线或租户扩展选加，可同码多次添加）。"""

    node_source: Literal["baseline", "ext"] = Field(..., description="节点来源(baseline:平台基线 ext:租户扩展)")
    standard_node_id: int | None = Field(None, ge=1, description="标准节点ID（node_source=baseline 时必填）")
    tenant_node_ext_id: int | None = Field(None, ge=1, description="租户扩展节点ID（node_source=ext 时必填）")
    site_part: str = Field(..., min_length=1, max_length=128, description="工点/部位名称（如 1#基坑东侧）")
    description: str | None = Field(None, max_length=500, description="备注")

    @field_validator("site_part")
    @classmethod
    def validate_site_part(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("工点/部位不能为空")
        return stripped

    @model_validator(mode="after")
    def validate_source_id(self):
        if self.node_source == "baseline":
            if self.standard_node_id is None or self.tenant_node_ext_id is not None:
                raise ValueError("baseline 来源须传 standard_node_id 且不得传 tenant_node_ext_id")
        else:
            if self.tenant_node_ext_id is None or self.standard_node_id is not None:
                raise ValueError("ext 来源须传 tenant_node_ext_id 且不得传 standard_node_id")
        return self


def _normalize_rectify_deadline_value(value: object) -> object:
    """将纯日期 YYYY-MM-DD 归一化至东八区 23:59:59+08:00 后转为 UTC，兼容 aware/naive datetime。"""
    if value is None:
        return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if _DATE_ONLY_RE.fullmatch(raw):
            d = date.fromisoformat(raw)
            return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=_CN_TZ).astimezone(UTC)
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_CN_TZ)
        return dt.astimezone(UTC)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=_CN_TZ).astimezone(UTC)
        return value.astimezone(UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, 23, 59, 59, tzinfo=_CN_TZ).astimezone(UTC)
    return value


class ProjectNodeSubmitSchema(BaseModel):
    """节点履职提交闭环（无审批流：无隐患直达 closed_normal，报隐患入 pending_rectify）。"""

    has_defect: bool = Field(False, description="是否发现风险隐患（False:正常闭合 True:进入待整改复查）")
    rectify_deadline: datetime | None = Field(None, description="整改期限（报隐患时选填，纯日期自动归一化至东八区 23:59:59+08:00）")
    submit_note: str | None = Field(None, max_length=500, description="采集/隐患说明（最多 500 字）")
    expected_lock_version: int | None = Field(None, ge=0, description="可选乐观锁版本号")

    @field_validator("rectify_deadline", mode="before")
    @classmethod
    def normalize_rectify_deadline(cls, value: object) -> object:
        return _normalize_rectify_deadline_value(value)


class ProjectNodeRectifyInfoUpdateSchema(BaseModel):
    """pending_rectify 态隐患说明与整改期限受控更新入参（T-0036 DoD #6，严禁触碰 rectify_note）。"""

    model_config = ConfigDict(extra="forbid")

    submit_note: str | None = Field(default=None, max_length=500, description="隐患说明（最多 500 字）")
    rectify_deadline: datetime | None = Field(
        default=None, description="整改期限（纯日期 YYYY-MM-DD 归一化至东八区 23:59:59+08:00）"
    )
    expected_lock_version: int = Field(..., ge=0, description="乐观锁版本号（必填）")

    @field_validator("rectify_deadline", mode="before")
    @classmethod
    def normalize_rectify_deadline(cls, value: object) -> object:
        return _normalize_rectify_deadline_value(value)

    @model_validator(mode="after")
    def validate_at_least_one_field(self) -> "ProjectNodeRectifyInfoUpdateSchema":
        if not ({"submit_note", "rectify_deadline"} & self.model_fields_set):
            raise ValueError("submit_note 与 rectify_deadline 至少须传入一项")
        return self


class ProjectNodeRectifyCloseSchema(BaseModel):
    """整改复查销项闭合（pending_rectify → closed_rectified）。"""

    rectify_note: str | None = Field(None, max_length=500, description="整改闭合说明（最多 500 字，独立存储不覆写 submit_note）")
    expected_lock_version: int | None = Field(None, ge=0, description="可选乐观锁版本号")


class ProjectNodeOutSchema(BaseModel):
    """项目实际节点台账响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    uuid: str
    tenant_id: int
    project_id: int
    node_source: str
    standard_node_id: int | None
    tenant_node_ext_id: int | None
    baseline_version_id: int | None
    node_code: str
    category_code: str
    stage_code: str
    capture_mode: str
    min_duty_role: str
    process_name: str
    site_part: str
    node_status: str
    has_defect: bool
    rectify_deadline: datetime | None
    submitted_by_user_id: int | None
    submitted_role: str | None
    submitted_at: datetime | None
    submit_note: str | None
    rectified_by_user_id: int | None
    rectified_role: str | None
    rectified_at: datetime | None
    rectify_note: str | None
    description: str | None
    lock_version: int
    created_id: int | None = None
    created_time: datetime
    updated_time: datetime


class ProjectNodeWorkbenchOutSchema(BaseModel):
    """项目节点任务工作台状态聚合响应（00 非清单影像不落入节点任务表，天然不计入统计）。"""

    total: int = Field(..., ge=0, description="可见节点任务总数")
    pending: int = Field(..., ge=0, description="待留证任务数")
    pending_rectify: int = Field(..., ge=0, description="待整改复查任务数")
    closed_normal: int = Field(..., ge=0, description="已闭环（正常）任务数")
    closed_rectified: int = Field(..., ge=0, description="已闭环（隐患已销项）任务数")
    closed: int = Field(..., ge=0, description="已闭环节点任务数（closed_normal + closed_rectified）")
    completion_rate: float = Field(
        ..., ge=0, le=1, description="采集完整度（闭环节点数 / 节点任务总数，无分母时为 0）"
    )


class ProjectNodeVoidSchema(BaseModel):
    """空白待留证节点作废/移除入参（BR-34：仅零证据 pending 节点允许作废）。"""

    reason: str | None = Field(None, max_length=200, description="作废原因（选填，写入审计）")
    expected_lock_version: int | None = Field(None, ge=0, description="可选乐观锁版本号")


class ProjectNodeVoidOutSchema(BaseModel):
    """空白待留证节点作废结果。"""

    id: int
    project_id: int
    node_code: str
    site_part: str
    voided: bool = True


class ProjectNodeReviewCreateSchema(BaseModel):
    """总监审查批注新增入参（只追加、不改节点状态，停工/竣工项目仍允许）。"""

    content: str = Field(..., min_length=1, max_length=500, description="审查批注正文（最多 500 字）")

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("审查批注正文不能为空")
        return stripped


class ProjectNodeReviewOutSchema(BaseModel):
    """总监审查批注响应。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    uuid: str
    tenant_id: int
    project_id: int
    project_node_id: int
    reviewer_user_id: int
    reviewer_role: str
    review_type: str
    content: str
    project_status_at_review: int
    created_time: datetime
