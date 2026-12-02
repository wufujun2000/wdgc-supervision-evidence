"""平台超管受控重置密码 Schema（评审 T-03 拍板）。"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class PasswordResetSchema(BaseModel):
    """受控重置请求：必填重置原因＋二次确认；新密码由服务端生成（12 位一次性强密）。"""

    reason: str = Field(..., min_length=1, max_length=500, description="重置原因（必填，写入身份审计）")
    confirm: Literal[True] = Field(..., description="二次确认（必须为 true）")

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("重置原因不能为空")
        return stripped


class PasswordResetOutSchema(BaseModel):
    """受控重置结果：一次性强密仅本次响应返回（Cache-Control: no-store），首次登录强制改密。"""

    user_id: int = Field(description="目标账号ID")
    username: str = Field(description="目标登录账号")
    new_password: str = Field(description="12 位一次性强密（仅此一次返回，禁止缓存/日志）")
