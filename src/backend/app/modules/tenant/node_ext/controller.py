"""租户侧项目基线版本锁定与换锁控制器（/api/v1/tenant）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user
from app.core.router_class import OperationLogRoute
from app.modules.platform.node_library.schema import BaselineVersionOutSchema

from .schema import (
    ProjectBaselineDiffOutSchema,
    ProjectBaselineLockSummaryOutSchema,
    ProjectBaselineRelockOutSchema,
    ProjectBaselineRelockSchema,
)
from .service import TenantProjectBaselineService

TenantBaselineRouter = APIRouter(route_class=OperationLogRoute, tags=["租户-项目基线锁定"])


@TenantBaselineRouter.get(
    "/projects/{project_id}/baseline-lock",
    summary="查询项目当前锁定基线与历史换锁台账",
    response_model=ResponseSchema[ProjectBaselineLockSummaryOutSchema],
)
async def get_project_baseline_lock_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantProjectBaselineService(auth, db).get_lock_summary(project_id)
    return SuccessResponse(data=result, msg="查询项目基线锁定成功")


@TenantBaselineRouter.get(
    "/projects/{project_id}/baseline-lock/available-versions",
    summary="查询可用于项目锁定/换锁的已发布标准基线版本",
    response_model=ResponseSchema[list[BaselineVersionOutSchema]],
)
async def list_available_baseline_versions_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantProjectBaselineService(auth, db).list_published_versions(project_id)
    return SuccessResponse(data=result, msg="查询可用已发布基线版本成功")


@TenantBaselineRouter.get(
    "/projects/{project_id}/baseline-lock/diff",
    summary="比对项目当前基线与目标已发布基线版本差异",
    response_model=ResponseSchema[ProjectBaselineDiffOutSchema],
)
async def diff_project_baseline_version_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    target_version_id: Annotated[int, Query(description="目标已发布基线版本ID", ge=1)],
) -> JSONResponse:
    result = await TenantProjectBaselineService(auth, db).diff_target_version(project_id, target_version_id)
    return SuccessResponse(data=result, msg="比对基线版本差异成功")


@TenantBaselineRouter.post(
    "/projects/{project_id}/baseline-lock/relock",
    summary="切换项目锁定的平台标准节点基线版本（relock）",
    response_model=ResponseSchema[ProjectBaselineRelockOutSchema],
)
async def relock_project_baseline_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    data: ProjectBaselineRelockSchema,
) -> JSONResponse:
    result = await TenantProjectBaselineService(auth, db).relock_project(project_id, data)
    return SuccessResponse(data=result, msg="切换项目锁定基线版本成功")
