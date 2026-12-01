"""租户成员与所有权 Schema（ADR-001）。"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.base_schema import BaseSchema


class MemberBindSchema(BaseModel):
    """平台侧补绑成员（DEC-002 入口②；无 Owner 启用中租户首名成员自动补 Owner）。

    T-07 拍板：平台正常补绑/复职兜底必填原因并审计。
    """

    user_id: int = Field(..., ge=1, description="登录账号ID（禁止超管）")
    emp_no: str | None = Field(None, max_length=32, description="企业内工号")
    reason: str = Field(..., min_length=1, max_length=500, description="补绑原因（必填，写入身份审计）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("补绑原因不能为空")
        return stripped


class MemberDisableSchema(BaseModel):
    """平台停用/冻结释放成员（DEC-002 Q3：必填原因＋二次确认＋全量审计）。"""

    reason: str = Field(..., min_length=1, max_length=500, description="停用/释放原因（必填，写入身份审计）")
    confirm: Literal[True] = Field(..., description="二次确认（必须为 true）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("停用原因不能为空")
        return stripped


class MemberReinstateSchema(BaseModel):
    """平台受控复职兜底（T-07：必填原因；仅恢复普通成员，不恢复 Owner/Admin/任命）。"""

    reason: str = Field(..., min_length=1, max_length=500, description="复职原因（必填，写入身份审计）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("复职原因不能为空")
        return stripped


class OwnerReinstateSchema(BaseModel):
    """原子「补设拥有者并解冻」（DEC-002 防死锁闭环，仅冻结且无 Owner 的企业）。"""

    user_id: int = Field(..., ge=1, description="拟绑账号ID（须满足在职单企业约束，禁止超管）")
    emp_no: str | None = Field(None, max_length=32, description="企业内工号")
    reason: str = Field(..., min_length=1, max_length=500, description="补设原因（必填，写入身份审计与所有权审计）")
    confirm: Literal[True] = Field(..., description="二次确认（必须为 true）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("补设原因不能为空")
        return stripped


class MemberOutSchema(BaseSchema):
    """租户成员响应（含 Owner/Admin 派生标识）。"""

    tenant_id: int = Field(description="所属租户ID")
    user_id: int = Field(description="登录账号ID")
    emp_no: str | None = Field(default=None, description="工号")
    status: int = Field(description="成员状态(0:正常 1:停用)")
    username: str | None = Field(default=None, description="登录账号")
    name: str | None = Field(default=None, description="姓名")
    is_owner: bool = Field(default=False, description="是否当前企业拥有者")
    is_admin: bool = Field(default=False, description="是否企业管理员")
    initial_password: str | None = Field(default=None, description="自动生成的初始密码（仅新建账号当次返回一次，响应禁缓存）")


class OwnerTransferSchema(BaseModel):
    """所有权移交请求（必须二次确认＋原因＋操作者本人密码复核，评审 T-04）。"""

    target_member_id: int = Field(..., ge=1, description="新 Owner 目标成员ID（本租户有效成员）")
    reason: str = Field(..., min_length=1, max_length=500, description="移交原因")
    confirm: Literal[True] = Field(..., description="二次确认（必须为 true）")
    password: str = Field(..., min_length=1, max_length=128, description="操作者本人登录密码（高危复核，与登录共用防暴破计数）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        """m-02：strip 后非空，保存规范化原因。"""
        stripped = value.strip()
        if not stripped:
            raise ValueError("移交原因不能为空")
        return stripped


class OwnerTransferOutSchema(BaseModel):
    """所有权移交结果。"""

    tenant_id: int = Field(description="租户ID")
    from_member_id: int | None = Field(default=None, description="原 Owner 成员ID")
    to_member_id: int = Field(description="新 Owner 成员ID")
    version: int = Field(description="移交后所有权版本")


class OwnerAuditOutSchema(BaseSchema):
    """所有权审计响应。"""

    source: str = Field(description="发起来源(platform/tenant)")
    operator_user_id: int | None = Field(default=None, description="操作人账号ID")
    tenant_id: int = Field(description="租户ID")
    from_member_id: int | None = Field(default=None, description="原 Owner 成员ID")
    to_member_id: int = Field(description="新 Owner 成员ID")
    reason: str = Field(description="原因")
    result: str = Field(description="结果(success/failed)")
