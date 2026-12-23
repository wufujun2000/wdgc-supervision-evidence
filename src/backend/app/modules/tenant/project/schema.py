"""项目与项目任命 Schema（ADR-001 / DEC-005）。"""

import re
from datetime import date
from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.base_schema import BaseSchema
from app.utils.password_util import mask_mobile

# 全国通用唯一项目编码正则：支持 PRJ-YYYY-XXXXXXXX、TJ-YYYY-NNNN 等字母数字连字符编码（禁下划线与首尾连字符）
PROJECT_CODE_PATTERN = re.compile(r"^[A-Z0-9](?:[A-Z0-9]|-(?=[A-Z0-9])){2,31}$")


def _strip_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _validate_short_name(value: str | None) -> str | None:
    stripped = _strip_optional_text(value)
    if stripped is not None and not (2 <= len(stripped) <= 20):
        raise ValueError("项目简称须为 2~20 个字符")
    return stripped


class ProjectStatus(IntEnum):
    """项目四态生命周期（DEC-005）：0 在监 / 1 已停工 / 2 筹备中 / 3 已竣工（不可逆）。"""

    IN_SUPERVISION = 0
    STOPPED = 1
    PREPARING = 2
    COMPLETED = 3


class ProjectCreateSchema(BaseModel):
    """创建项目（project_manage）。"""

    project_code: str | None = Field(
        None,
        max_length=32,
        description="项目编码（全国通用唯一，缺省服务端自动生成 PRJ-YYYY-XXXXXXXX）",
    )
    name: str = Field(..., min_length=1, max_length=128, description="项目名称")
    short_name: str | None = Field(None, max_length=32, description="项目简称（选填，2~20 字符）")
    status: Literal[0, 2] = Field(0, description="初始项目状态(0:在监 2:筹备中，默认在监)")
    project_record_no: str | None = Field(None, max_length=64, description="施工/工程备案号（选填，不限地区格式）")
    region_province: str | None = Field(None, max_length=32, description="工程所在省")
    region_city: str | None = Field(None, max_length=32, description="工程所在市")
    region_district: str | None = Field(None, max_length=32, description="工程所在区县")
    address: str | None = Field(None, max_length=128, description="工程详细地址")
    owner_org_name: str | None = Field(None, max_length=64, description="建设单位名称")
    general_contractor_name: str | None = Field(None, max_length=64, description="施工总包单位名称")
    planned_start_date: date | None = Field(None, description="计划开工日期（选填）")
    planned_completion_date: date | None = Field(None, description="计划竣工日期（选填）")
    actual_start_date: date | None = Field(None, description="实际开工日期（选填）")
    description: str | None = Field(None, max_length=300, description="项目描述")

    @field_validator("project_code")
    @classmethod
    def validate_project_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        v = value.strip()
        if not v:
            return None
        if not PROJECT_CODE_PATTERN.match(v):
            raise ValueError("项目编码须为 3-32 位大写字母、数字及连字符")
        return v

    @field_validator("short_name")
    @classmethod
    def validate_short_name(cls, value: str | None) -> str | None:
        return _validate_short_name(value)

    @field_validator(
        "project_record_no",
        "region_province",
        "region_city",
        "region_district",
        "address",
        "owner_org_name",
        "general_contractor_name",
    )
    @classmethod
    def normalize_optional_texts(cls, value: str | None) -> str | None:
        return _strip_optional_text(value)

    @model_validator(mode="after")
    def validate_planned_dates(self):
        if (
            self.planned_start_date is not None
            and self.planned_completion_date is not None
            and self.planned_completion_date < self.planned_start_date
        ):
            raise ValueError("计划竣工日期不能早于计划开工日期")
        return self


class ProjectUpdateSchema(BaseModel):
    """编辑项目基础信息（project_code 建后锁定不可改）。"""

    name: str | None = Field(None, min_length=1, max_length=128, description="项目名称")
    short_name: str | None = Field(None, max_length=32, description="项目简称（2~20 字符）")
    project_record_no: str | None = Field(None, max_length=64, description="施工/工程备案号")
    region_province: str | None = Field(None, max_length=32, description="工程所在省")
    region_city: str | None = Field(None, max_length=32, description="工程所在市")
    region_district: str | None = Field(None, max_length=32, description="工程所在区县")
    address: str | None = Field(None, max_length=128, description="工程详细地址")
    owner_org_name: str | None = Field(None, max_length=64, description="建设单位名称")
    general_contractor_name: str | None = Field(None, max_length=64, description="施工总包单位名称")
    planned_start_date: date | None = Field(None, description="计划开工日期")
    planned_completion_date: date | None = Field(None, description="计划竣工日期")
    actual_start_date: date | None = Field(None, description="实际开工日期")
    description: str | None = Field(None, max_length=300, description="项目描述")

    @field_validator("short_name")
    @classmethod
    def validate_short_name(cls, value: str | None) -> str | None:
        return _validate_short_name(value)

    @field_validator(
        "project_record_no",
        "region_province",
        "region_city",
        "region_district",
        "address",
        "owner_org_name",
        "general_contractor_name",
    )
    @classmethod
    def normalize_optional_texts(cls, value: str | None) -> str | None:
        return _strip_optional_text(value)

    @model_validator(mode="after")
    def validate_planned_dates(self):
        if (
            self.planned_start_date is not None
            and self.planned_completion_date is not None
            and self.planned_completion_date < self.planned_start_date
        ):
            raise ValueError("计划竣工日期不能早于计划开工日期")
        return self


class ProjectStatusChangeSchema(BaseModel):
    """项目状态流转（DEC-005：已竣工不可逆；转已竣工时 actual_completion_date 必填）。"""

    status: ProjectStatus = Field(..., description="目标状态(0:在监 1:已停工 2:筹备中 3:已竣工[不可逆])")
    actual_completion_date: date | None = Field(None, description="实际竣工日期（转已竣工时强制必填）")
    reason: str | None = Field(None, max_length=255, description="状态变更原因（写入身份审计）")


class ProjectOutSchema(BaseSchema):
    """项目响应。"""

    tenant_id: int = Field(description="所属租户ID")
    project_code: str = Field(description="项目编码（全国通用唯一，建后只读）")
    name: str = Field(description="项目名称")
    short_name: str | None = Field(default=None, description="项目简称")
    status: int = Field(description="项目状态(0:在监 1:已停工 2:筹备中 3:已竣工)")
    project_record_no: str | None = Field(default=None, description="施工/工程备案号")
    region_province: str | None = Field(default=None, description="工程所在省")
    region_city: str | None = Field(default=None, description="工程所在市")
    region_district: str | None = Field(default=None, description="工程所在区县")
    address: str | None = Field(default=None, description="工程详细地址")
    owner_org_name: str | None = Field(default=None, description="建设单位名称")
    general_contractor_name: str | None = Field(default=None, description="施工总包单位名称")
    planned_start_date: date | None = Field(default=None, description="计划开工日期")
    planned_completion_date: date | None = Field(default=None, description="计划竣工日期")
    actual_start_date: date | None = Field(default=None, description="实际开工日期")
    actual_completion_date: date | None = Field(default=None, description="实际竣工日期")
    description: str | None = Field(default=None, description="项目描述")
    director_mobile: str | None = Field(default=None, description="项目总监手机号（默认脱敏为前3****后4）")

    @field_validator("director_mobile", mode="before")
    @classmethod
    def mask_director_mobile(cls, value: str | None) -> str | None:
        """任何输出路径统一脱敏，空值保持为空。"""
        return mask_mobile(value)


class ProjectAssignSchema(BaseModel):
    """项目任命（project_member_assign）：SP 必须绑定危大类别，SZ/SA 禁止携带。"""

    member_id: int = Field(..., ge=1, description="本租户有效成员ID")
    role_code: str = Field(..., pattern="^(SZ|SP|SA)$", description="项目角色(SZ:总监 SP:专监 SA:监理员)")
    hazard_codes: list[str] = Field(default_factory=list, description="专监危大类别集合(01~11；SP 必填，SZ/SA 必须为空)")


class ProjectReplaceSchema(BaseModel):
    """换任/调岗（T-08 原子状态流）：先卸任旧任命（留快照）再建立新任命。

    覆盖总监换任、同项目角色调岗（如专监升总监）；必填原因并写身份审计。
    """

    member_id: int = Field(..., ge=1, description="新任成员ID（本租户有效成员）")
    role_code: str = Field(..., pattern="^(SZ|SP|SA)$", description="新任项目角色(SZ:总监 SP:专监 SA:监理员)")
    hazard_codes: list[str] = Field(default_factory=list, description="专监危大类别集合(01~11；SP 必填，SZ/SA 必须为空)")
    reason: str = Field(..., min_length=1, max_length=500, description="换任/调岗原因（必填，写入身份审计）")
    confirm: Literal[True] = Field(..., description="二次确认（必须为 true）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("换任原因不能为空")
        return stripped


class ProjectMemberOutSchema(BaseSchema):
    """项目任命响应（含危大集合与账号信息）。"""

    tenant_id: int = Field(description="所属租户ID")
    project_id: int = Field(description="项目ID")
    member_id: int = Field(description="租户成员ID")
    role_code: str = Field(description="项目角色(SZ/SP/SA)")
    status: int = Field(description="任命状态(0:在任 1:卸任)")
    hazard_codes: list[str] = Field(default_factory=list, description="专监危大类别集合")
    username: str | None = Field(default=None, description="登录账号")
    name: str | None = Field(default=None, description="姓名")
