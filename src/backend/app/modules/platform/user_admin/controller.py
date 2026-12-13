"""平台域账号受控管理控制器（/api/v1/platform/user-admin，仅 SUPERADMIN）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user, redis_getter, require_platform_domain_only
from app.core.router_class import OperationLogRoute

from .schema import (
    PasswordResetOutSchema,
    PasswordResetSchema,
    UserStatusChangeOutSchema,
    UserStatusChangeSchema,
    WxUnbindOutSchema,
    WxUnbindSchema,
)
from .service import PlatformUserAdminService

PlatformUserAdminRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/user-admin",
    tags=["平台-账号受控管理"],
    dependencies=[Depends(require_platform_domain_only)],
)


@PlatformUserAdminRouter.post(
    "/{user_id}/password-reset",
    summary="用户密码受控重置",
    response_model=ResponseSchema[PasswordResetOutSchema],
)
async def reset_user_password_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    user_id: Annotated[int, Path(description="目标账号ID", ge=1)],
    data: PasswordResetSchema,
) -> JSONResponse:
    """一期忘密/锁定兜底（评审 T-03 拍板）：核验身份→必填原因→一次性强密→强改密→解锁→清会话→审计。"""
    result = await PlatformUserAdminService(auth, db).reset_password(user_id=user_id, data=data, redis=redis)
    response = SuccessResponse(data=result, msg="受控重置密码成功")
    # 一次性强密：响应禁止缓存（评审 T-04）
    response.headers["Cache-Control"] = "no-store"
    return response


@PlatformUserAdminRouter.post(
    "/{user_id}/wx-unbind",
    summary="微信 openid 核验解绑",
    response_model=ResponseSchema[WxUnbindOutSchema],
)
async def wx_unbind_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    user_id: Annotated[int, Path(description="目标账号ID", ge=1)],
    data: WxUnbindSchema,
) -> JSONResponse:
    """换微信号核验解绑（DEC-005）：删除微信绑定槽位、写审计、清退小程序端会话。"""
    result = await PlatformUserAdminService(auth, db).unbind_wx(user_id=user_id, data=data, redis=redis)
    return SuccessResponse(data=result, msg="微信解绑成功")


@PlatformUserAdminRouter.post(
    "/{user_id}/status",
    summary="全站停用或启用账号",
    response_model=ResponseSchema[UserStatusChangeOutSchema],
)
async def change_user_status_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    user_id: Annotated[int, Path(description="目标账号ID", ge=1)],
    data: UserStatusChangeSchema,
) -> JSONResponse:
    """全站停用/启用（DEC-005）：禁止直接停用在任有效企业唯一 TENANT_OWNER。"""
    result = await PlatformUserAdminService(auth, db).change_user_status(user_id=user_id, data=data, redis=redis)
    return SuccessResponse(data=result, msg="变更账号状态成功")
