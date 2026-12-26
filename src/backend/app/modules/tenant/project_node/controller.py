"""租户侧项目实际节点台账与总监审查批注控制器（/api/v1/tenant）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user, require_mp_channel
from app.core.router_class import OperationLogRoute

from .schema import (
    ProjectNodeCreateSchema,
    ProjectNodeOutSchema,
    ProjectNodeRectifyCloseSchema,
    ProjectNodeRectifyInfoUpdateSchema,
    ProjectNodeReviewCreateSchema,
    ProjectNodeReviewOutSchema,
    ProjectNodeSubmitSchema,
    ProjectNodeVoidOutSchema,
    ProjectNodeVoidSchema,
    ProjectNodeWorkbenchOutSchema,
)
from .service import TenantProjectNodeService

TenantProjectNodeRouter = APIRouter(route_class=OperationLogRoute, tags=["租户-项目节点与审查批注"])


@TenantProjectNodeRouter.post("/projects/{project_id}/nodes", status_code=status.HTTP_201_CREATED, summary="选加项目实际节点（按工点部位）", response_model=ResponseSchema[ProjectNodeOutSchema])
async def create_project_node_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    data: ProjectNodeCreateSchema,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).create_project_node(project_id, data)
    return SuccessResponse(data=result, msg="添加项目节点成功")


@TenantProjectNodeRouter.get(
    "/projects/{project_id}/nodes",
    summary="项目实际节点台账列表",
    response_model=ResponseSchema[list[ProjectNodeOutSchema]],
)
async def list_project_nodes_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_status: Annotated[str | None, Query(description="节点状态过滤")] = None,
    category_code: Annotated[str | None, Query(description="危大类编码过滤(01~11)")] = None,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).list_project_nodes(
        project_id, node_status=node_status, category_code=category_code
    )
    return SuccessResponse(data=result, msg="查询项目节点成功")


@TenantProjectNodeRouter.get(
    "/projects/{project_id}/nodes/workbench",
    summary="项目节点任务工作台状态聚合",
    response_model=ResponseSchema[ProjectNodeWorkbenchOutSchema],
)
async def project_node_workbench_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).project_node_workbench(project_id)
    return SuccessResponse(data=result, msg="查询项目节点工作台成功")


@TenantProjectNodeRouter.post(
    "/projects/{project_id}/nodes/{node_id}/void",
    summary="作废空白待留证节点任务",
    response_model=ResponseSchema[ProjectNodeVoidOutSchema],
)
async def void_project_node_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_id: Annotated[int, Path(description="项目节点ID", ge=1)],
    data: ProjectNodeVoidSchema | None = None,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).void_project_node(project_id, node_id, data)
    return SuccessResponse(data=result, msg="作废空白待留证节点成功")


@TenantProjectNodeRouter.post(
    "/projects/{project_id}/nodes/{node_id}/submit",
    summary="提交节点履职证据（直达闭合或待整改）",
    response_model=ResponseSchema[ProjectNodeOutSchema],
)
async def submit_project_node_controller(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_id: Annotated[int, Path(description="项目节点ID", ge=1)],
    data: ProjectNodeSubmitSchema,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).submit_project_node(project_id, node_id, data)
    return SuccessResponse(data=result, msg="提交项目节点成功")


@TenantProjectNodeRouter.patch(
    "/projects/{project_id}/nodes/{node_id}/rectify-info",
    summary="待整改态受控更新隐患说明或整改期限（不改写整改闭合说明）",
    response_model=ResponseSchema[ProjectNodeOutSchema],
)
async def update_project_node_rectify_info_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_id: Annotated[int, Path(description="项目节点ID", ge=1)],
    data: ProjectNodeRectifyInfoUpdateSchema,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).update_rectify_info(project_id, node_id, data)
    return SuccessResponse(data=result, msg="更新待整改信息成功")


@TenantProjectNodeRouter.post(
    "/projects/{project_id}/nodes/{node_id}/rectify-close",
    summary="隐患整改复查销项闭合",
    response_model=ResponseSchema[ProjectNodeOutSchema],
)
async def rectify_close_project_node_controller(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_id: Annotated[int, Path(description="项目节点ID", ge=1)],
    data: ProjectNodeRectifyCloseSchema,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).rectify_close_project_node(project_id, node_id, data)
    return SuccessResponse(data=result, msg="节点整改闭合成功")


@TenantProjectNodeRouter.post("/projects/{project_id}/nodes/{node_id}/reviews", status_code=status.HTTP_201_CREATED, summary="总监追加审查批注（只追加不改四态）", response_model=ResponseSchema[ProjectNodeReviewOutSchema])
async def add_project_node_review_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_id: Annotated[int, Path(description="项目节点ID", ge=1)],
    data: ProjectNodeReviewCreateSchema,
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).add_review(project_id, node_id, data)
    return SuccessResponse(data=result, msg="追加总监审查批注成功")


@TenantProjectNodeRouter.get(
    "/projects/{project_id}/nodes/{node_id}/reviews",
    summary="查看项目节点总监审查批注",
    response_model=ResponseSchema[list[ProjectNodeReviewOutSchema]],
)
async def list_project_node_reviews_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    node_id: Annotated[int, Path(description="项目节点ID", ge=1)],
) -> JSONResponse:
    result = await TenantProjectNodeService(auth, db).list_reviews(project_id, node_id)
    return SuccessResponse(data=result, msg="查询审查批注成功")
