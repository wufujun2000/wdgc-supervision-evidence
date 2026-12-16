"""租户侧成员与管理员 Schema（ADR-001）。"""

from pydantic import BaseModel, Field, model_validator

from app.core.base_schema import BaseSchema
from app.modules.platform.enterprise.schema import AdminAccountSchema


class MemberCreateSchema(BaseModel):
    """租户新增成员：绑定已有账号或新建登录账号（tenant_member_manage）。"""

    user_id: int | None = Field(None, ge=1, description="绑定已有账号ID（禁止超管）")
    account: AdminAccountSchema | None = Field(None, description="新建登录账号（与 user_id 互斥）")
    emp_no: str | None = Field(None, max_length=32, description="企业内工号")

    @model_validator(mode="after")
    def validate_account_exclusive(self):
        if self.user_id is not None and self.account is not None:
            raise ValueError("user_id 与 account 互斥，只能二选一")
        if self.user_id is None and self.account is None:
            raise ValueError("必须指定账号：user_id 与 account 二选一")
        return self


class AdminGrantSchema(BaseModel):
    """设置企业管理员并授予可委托权限（tenant_admin_manage；Owner 不得作为目标）。"""

    member_id: int = Field(..., ge=1, description="目标租户成员ID")
    permissions: list[str] = Field(default_factory=list, description="可委托权限集合（可为空=零权限管理员）")


class AdminPermissionUpdateSchema(BaseModel):
    """调整企业管理员权限（不超过操作者自身可转授范围）。"""

    permissions: list[str] = Field(..., min_length=0, description="可委托权限集合")


class MemberReinstateSchema(BaseModel):
    """离职回原企业复职（DEC-002：重新启用原停用成员，仅恢复普通成员身份）。"""

    reason: str | None = Field(None, max_length=500, description="复职说明（选填，写入身份审计）")


class TenantIdentityAuditOutSchema(BaseSchema):
    """租户侧企业审计日志响应（严守租户隔离与只读）。"""

    event_type: str = Field(description="事件类型")
    source: str = Field(description="发起来源")
    operator_user_id: int | None = Field(default=None, description="操作人账号ID")
    tenant_id: int | None = Field(default=None, description="目标租户ID")
    member_id: int | None = Field(default=None, description="目标租户成员ID")
    user_id: int | None = Field(default=None, description="目标登录账号ID")
    reason: str | None = Field(default=None, description="操作原因")
    result: str = Field(description="结果(success/failed)")
    detail: str | None = Field(default=None, description="结构化上下文JSON")
