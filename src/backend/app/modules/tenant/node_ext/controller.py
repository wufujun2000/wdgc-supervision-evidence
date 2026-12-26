"""租户侧项目基线版本锁定与换锁控制器（/api/v1/tenant）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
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
    ProjectSelectableNodeCatalogOutSchema,
    TenantNodeExtApiCreateSchema,
    TenantNodeExtDutyRoleUpdateSchema,
    TenantNodeExtOutSchema,
)
from .service import TenantNodeExtApiService, TenantProjectBaselineService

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


@TenantBaselineRouter.get(
    "/projects/{project_id}/node-catalog",
    summary="查询项目可选加节点目录（锁定标准节点 ∪ 本企已启用扩展节点）",
    response_model=ResponseSchema[ProjectSelectableNodeCatalogOutSchema],
)
async def list_project_selectable_node_catalog_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    category_code: Annotated[str | None, Query(description="危大类别编码过滤(01~11)")] = None,
    stage_code: Annotated[str | None, Query(description="施工阶段编码过滤(01/02/03)")] = None,
    capture_mode: Annotated[str | None, Query(description="采集形态过滤(V/P)")] = None,
    node_source: Annotated[str | None, Query(description="来源过滤(baseline/ext)")] = None,
    keyword: Annotated[str | None, Query(description="节点编号或工序名称关键词")] = None,
    only_selectable: Annotated[bool, Query(description="仅返回当前角色可选加节点")] = False,
) -> JSONResponse:
    result = await TenantProjectBaselineService(auth, db).list_selectable_node_catalog(
        project_id,
        category_code=category_code,
        stage_code=stage_code,
        capture_mode=capture_mode,
        node_source=node_source,
        keyword=keyword,
        only_selectable=only_selectable,
    )
    return SuccessResponse(data=result, msg="查询项目可选加节点目录成功")


@TenantBaselineRouter.get(
    "/node-ext",
    summary="查询本企业扩展节点列表（A-册-E序）",
    response_model=ResponseSchema[list[TenantNodeExtOutSchema]],
)
async def list_tenant_node_ext_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    include_disabled: Annotated[bool, Query(description="是否包含已停用扩展节点")] = False,
) -> JSONResponse:
    result = await TenantNodeExtApiService(auth, db).list_extensions(include_disabled=include_disabled)
    return SuccessResponse(data=result, msg="查询租户扩展节点成功")


@TenantBaselineRouter.post("/node-ext", status_code=status.HTTP_201_CREATED, summary="创建租户扩展节点（A-册-E序）", response_model=ResponseSchema[TenantNodeExtOutSchema])
async def create_tenant_node_ext_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: TenantNodeExtApiCreateSchema,
) -> JSONResponse:
    result = await TenantNodeExtApiService(auth, db).create_extension(data)
    return SuccessResponse(result, "创建租户扩展节点成功", RET.OK.code, status.HTTP_201_CREATED)


@TenantBaselineRouter.patch(
    "/node-ext/{node_code}/duty-role",
    summary="手标租户扩展节点最低履职角色",
    response_model=ResponseSchema[TenantNodeExtOutSchema],
)
async def update_tenant_node_ext_duty_role_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    node_code: Annotated[str, Path(description="扩展节点编号 A-册-E序")],
    data: TenantNodeExtDutyRoleUpdateSchema,
) -> JSONResponse:
    role_str = str(data.min_duty_role) if data.min_duty_role is not None else None
    result = await TenantNodeExtApiService(auth, db).update_duty_role(node_code, role_str)
    return SuccessResponse(data=result, msg="更新扩展节点最低履职角色成功")
