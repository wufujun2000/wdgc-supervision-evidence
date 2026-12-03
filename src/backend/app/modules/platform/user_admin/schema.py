"""平台超管受控账号管理 Schema（密码受控重置、微信核验解绑、全站启停）。"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _require_non_empty_reason(value: str, label: str = "操作原因") -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{label}不能为空")
    return stripped


class PasswordResetSchema(BaseModel):
    """受控重置请求：必填重置原因＋二次确认；新密码由服务端生成（12 位一次性强密）。"""

    reason: str = Field(..., min_length=1, max_length=500, description="重置原因（必填，写入身份审计）")
    confirm: Literal[True] = Field(..., description="二次确认（必须为 true）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return _require_non_empty_reason(value, "重置原因")


class PasswordResetOutSchema(BaseModel):
    """受控重置结果：一次性强密仅本次响应返回（Cache-Control: no-store），首次登录强制改密。"""

    user_id: int = Field(description="目标账号ID")
    username: str = Field(description="目标登录账号")
    new_password: str = Field(description="12 位一次性强密（仅此一次返回，禁止缓存/日志）")


class WxUnbindSchema(BaseModel):
    """微信 openid 核验解绑请求（DEC-005：须平台超管人工核验并记录原因）。"""

    reason: str = Field(..., min_length=2, max_length=255, description="解绑原因（必填，写入身份审计）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return _require_non_empty_reason(value, "解绑原因")


class WxUnbindOutSchema(BaseModel):
    """微信解绑结果。"""

    user_id: int = Field(description="目标账号ID")
    unbound: bool = Field(description="是否解除原绑定关系")
    mp_sessions_purged: int = Field(description="清退的小程序端会话数")


class UserStatusChangeSchema(BaseModel):
    """全站停用/启用账号请求（DEC-005：禁直接停用在任有效企业唯一 TENANT_OWNER）。"""

    status: Literal[0, 1] = Field(..., description="目标账号状态(0:启用 1:全站停用)")
    reason: str = Field(..., min_length=2, max_length=255, description="操作原因（必填，写入身份审计）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        return _require_non_empty_reason(value, "状态变更原因")


class UserStatusChangeOutSchema(BaseModel):
    """全站启停结果。"""

    user_id: int = Field(description="目标账号ID")
    username: str = Field(description="目标登录账号")
    status: int = Field(description="变更后账号状态(0:启用 1:全站停用)")
    sessions_purged: int = Field(description="清退的会话数")
