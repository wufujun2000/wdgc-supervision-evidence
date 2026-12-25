"""租户侧成员、管理员与所有权控制器（/api/v1/tenant，ADR-001）。"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from fastapi.responses import JSONResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.dependencies import db_getter, get_current_user, redis_getter
from app.core.router_class import OperationLogRoute
from app.modules.platform.member.schema import MemberOutSchema, OwnerAuditOutSchema, OwnerTransferOutSchema, OwnerTransferSchema

from .schema import (
    AdminGrantSchema,
    AdminPermissionUpdateSchema,
    MemberCreateSchema,
    MemberReinstateSchema,
    TenantIdentityAuditOutSchema,
)
from .service import TenantMemberService

TenantMemberRouter = APIRouter(route_class=OperationLogRoute, tags=["租户-成员与所有权"])


@TenantMemberRouter.post("/members", status_code=status.HTTP_201_CREATED, summary="新增租户成员", response_model=ResponseSchema[MemberOutSchema])
async def create_member_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: MemberCreateSchema,
) -> JSONResponse:
    result = await TenantMemberService(auth, db).create_member(data)
    response = SuccessResponse(data=result, msg="新增租户成员成功")
    if result.initial_password:
        # 一次性初始密码：响应禁止缓存（评审 T-04）
        response.headers["Cache-Control"] = "no-store"
    return response


@TenantMemberRouter.get("/members/list", summary="租户成员列表", response_model=ResponseSchema[list[MemberOutSchema]])
async def list_members_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await TenantMemberService(auth, db).list_members()
    return SuccessResponse(data=result, msg="查询租户成员成功")


@TenantMemberRouter.post("/members/{member_id}/disable", summary="停用租户成员", response_model=ResponseSchema[None])
async def disable_member_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    member_id: Annotated[int, Path(description="租户成员ID")],
) -> JSONResponse:
    await TenantMemberService(auth, db).disable_member(member_id, redis)
    return SuccessResponse(msg="停用租户成员成功")


@TenantMemberRouter.post("/members/{member_id}/reinstate", summary="复职重新启用原成员", response_model=ResponseSchema[MemberOutSchema])
async def reinstate_member_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    member_id: Annotated[int, Path(description="租户成员ID")],
    data: MemberReinstateSchema | None = None,
) -> JSONResponse:
    result = await TenantMemberService(auth, db).reinstate_member(member_id, data.reason if data else None, redis)
    return SuccessResponse(data=result, msg="复职成员成功")


@TenantMemberRouter.post("/admins", summary="设置企业管理员", response_model=ResponseSchema[MemberOutSchema])
async def set_admin_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: AdminGrantSchema,
) -> JSONResponse:
    result = await TenantMemberService(auth, db).set_admin(data)
    return SuccessResponse(data=result, msg="设置企业管理员成功")


@TenantMemberRouter.put("/admins/{member_id}/permissions", summary="调整管理员权限", response_model=ResponseSchema[MemberOutSchema])
async def update_admin_permissions_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    member_id: Annotated[int, Path(description="租户成员ID")],
    data: AdminPermissionUpdateSchema,
) -> JSONResponse:
    result = await TenantMemberService(auth, db).update_admin_permissions(member_id, data)
    return SuccessResponse(data=result, msg="调整管理员权限成功")


@TenantMemberRouter.delete("/admins/{member_id}", summary="撤销企业管理员", response_model=ResponseSchema[MemberOutSchema])
async def revoke_admin_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    member_id: Annotated[int, Path(description="租户成员ID")],
) -> JSONResponse:
    result = await TenantMemberService(auth, db).revoke_admin(member_id)
    return SuccessResponse(data=result, msg="撤销企业管理员成功")


@TenantMemberRouter.post("/owner/transfer", summary="移交企业拥有者", response_model=ResponseSchema[OwnerTransferOutSchema])
async def transfer_owner_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    data: OwnerTransferSchema,
) -> JSONResponse:
    # 高危操作密码复核（与登录共用 5 错锁 15 分钟账号级计数，评审 T-04）
    from app.modules.platform.member.service import verify_transfer_password

    await verify_transfer_password(db, redis, operator_user_id=auth.user.id, password=data.password)
    result = await TenantMemberService(auth, db).transfer_owner(data.target_member_id, data.reason, redis)
    return SuccessResponse(data=result, msg="所有权移交成功")


@TenantMemberRouter.get("/owner-audit", summary="所有权审计", response_model=ResponseSchema[list[OwnerAuditOutSchema]])
async def list_owner_audit_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    result = await TenantMemberService(auth, db).list_owner_audit()
    return SuccessResponse(data=[OwnerAuditOutSchema.model_validate(row) for row in result], msg="查询所有权审计成功")


@TenantMemberRouter.get(
    "/audit-logs",
    summary="查询本企业审计日志",
    response_model=ResponseSchema[PageResultSchema[TenantIdentityAuditOutSchema]],
)
async def list_tenant_audit_logs_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    page_no: Annotated[int, Query(description="页码", ge=1)] = 1,
    page_size: Annotated[int, Query(description="每页条数", ge=1, le=100)] = 10,
    event_type: Annotated[str | None, Query(description="事件类型过滤")] = None,
    operator_user_id: Annotated[int | None, Query(description="操作人账号ID", ge=1)] = None,
    project_id: Annotated[int | None, Query(description="涉及项目ID", ge=1)] = None,
    start_time: Annotated[datetime | None, Query(description="起始时间（含）")] = None,
    end_time: Annotated[datetime | None, Query(description="截止时间（含）")] = None,
) -> JSONResponse:
    result = await TenantMemberService(auth, db).list_tenant_audit(
        page_no=page_no,
        page_size=page_size,
        event_type=event_type,
        operator_user_id=operator_user_id,
        project_id=project_id,
        start_time=start_time,
        end_time=end_time,
    )
    return SuccessResponse(data=result, msg="查询企业审计日志成功")
