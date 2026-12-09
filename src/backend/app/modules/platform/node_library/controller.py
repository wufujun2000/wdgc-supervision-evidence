"""平台标准节点库控制器（/api/v1/platform/node-library，仅 SUPERADMIN 与获授权 SYSADMIN）。"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import AuthPermission, db_getter, get_current_user
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute
from app.core.tenant_context import cleared_tenant_context
from app.modules.tenant.member.model import BizTenantMemberModel

from .schema import (
    BaselineVersionCloneSchema,
    BaselineVersionCreateSchema,
    BaselineVersionOutSchema,
    BatchUpdateDutyRoleOutSchema,
    BatchUpdateDutyRoleSchema,
    NodeDutyRoleUpdateSchema,
    StandardNodeOutSchema,
)
from .service import BaselineService


async def require_platform_domain_only(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> AuthSchema:
    """M-01 纵深域隔离：阻止任何租户绑定账号或带租户上下文请求进入平台标准节点库。"""
    if auth.user.tenant_id is not None:
        raise CustomException(
            msg="租户成员账号禁止访问平台标准节点库（平台域与租户域严格隔离）",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
        )
    with cleared_tenant_context():
        active_member_id = await db.scalar(
            select(BizTenantMemberModel.id)
            .where(
                BizTenantMemberModel.user_id == auth.user.id,
                BizTenantMemberModel.status == 0,
                BizTenantMemberModel.is_deleted.is_(False),
            )
            .limit(1)
        )
    if active_member_id is not None:
        raise CustomException(
            msg="在职租户成员账号禁止访问平台标准节点库（平台域与租户域严格隔离）",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
        )
    return auth


NodeLibraryRouter = APIRouter(
    route_class=OperationLogRoute,
    prefix="/node-library",
    tags=["平台-标准节点库"],
    dependencies=[Depends(require_platform_domain_only)],
)


@NodeLibraryRouter.get(
    "/versions",
    summary="查询平台标准节点基线版本列表",
    response_model=ResponseSchema[list[BaselineVersionOutSchema]],
)
async def list_versions_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> JSONResponse:
    with cleared_tenant_context():
        result = await BaselineService(db).list_versions()
        return SuccessResponse(data=result, msg="查询基线版本列表成功")


@NodeLibraryRouter.post("/versions", status_code=status.HTTP_201_CREATED, summary="新建标准节点基线草稿版本", response_model=ResponseSchema[BaselineVersionOutSchema])
async def create_draft_version_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: BaselineVersionCreateSchema,
) -> JSONResponse:
    with cleared_tenant_context():
        result = await BaselineService(db).create_draft_version(data)
        return SuccessResponse(result, "创建基线草稿成功", RET.OK.code, status.HTTP_201_CREATED)


@NodeLibraryRouter.post("/versions/{version_id}/clone", status_code=status.HTTP_201_CREATED, summary="复制已发布基线版本为新草稿", response_model=ResponseSchema[BaselineVersionOutSchema])
async def clone_version_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:create"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    version_id: Annotated[int, Path(description="源已发布基线版本ID", ge=1)],
    data: BaselineVersionCloneSchema,
) -> JSONResponse:
    with cleared_tenant_context():
        result = await BaselineService(db).clone_version_to_draft(version_id, data)
        return SuccessResponse(result, "复制基线版本草稿成功", RET.OK.code, status.HTTP_201_CREATED)


@NodeLibraryRouter.post(
    "/versions/{version_id}/publish",
    summary="发布标准节点基线版本",
    response_model=ResponseSchema[BaselineVersionOutSchema],
)
async def publish_version_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:publish"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    version_id: Annotated[int, Path(description="基线版本ID", ge=1)],
) -> JSONResponse:
    with cleared_tenant_context():
        result = await BaselineService(db).publish_version(version_id)
        return SuccessResponse(data=result, msg="发布基线版本成功")


@NodeLibraryRouter.get(
    "/versions/{version_id}/nodes",
    summary="查询基线版本标准节点列表",
    response_model=ResponseSchema[list[StandardNodeOutSchema]],
)
async def list_version_nodes_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:query"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    version_id: Annotated[int, Path(description="基线版本ID", ge=1)],
    category_code: Annotated[str | None, Query(description="危大类编码 01~11")] = None,
    stage_code: Annotated[str | None, Query(description="阶段编码 01/02/03")] = None,
    capture_mode: Annotated[Literal["V", "P"] | None, Query(description="采集形态 V/P")] = None,
    min_duty_role: Annotated[
        Literal["SA", "SP", "SZ", "UNLABELED"] | None,
        Query(description="最低履职角色 SA/SP/SZ 或 UNLABELED（未标注）"),
    ] = None,
    keyword: Annotated[str | None, Query(description="节点编号或工序名称关键字")] = None,
    include_disabled: Annotated[bool, Query(description="是否包含停用节点")] = False,
) -> JSONResponse:
    with cleared_tenant_context():
        rows = await BaselineService(db).list_nodes(
            version_id,
            include_disabled=include_disabled,
            category_code=category_code,
            stage_code=stage_code,
            capture_mode=capture_mode,
            min_duty_role=min_duty_role,
            keyword=keyword,
        )
        result = [StandardNodeOutSchema.model_validate(row) for row in rows]
        return SuccessResponse(data=result, msg="查询标准节点列表成功")


@NodeLibraryRouter.patch(
    "/versions/{version_id}/nodes/{node_code}/duty-role",
    summary="单条标注草稿基线节点 min_duty_role",
    response_model=ResponseSchema[StandardNodeOutSchema],
)
async def update_node_duty_role_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:update"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    version_id: Annotated[int, Path(description="草稿基线版本ID", ge=1)],
    node_code: Annotated[str, Path(description="标准节点编号 A-册-序")],
    data: NodeDutyRoleUpdateSchema,
) -> JSONResponse:
    with cleared_tenant_context():
        role_str = str(data.min_duty_role) if data.min_duty_role is not None else None
        result = await BaselineService(db).update_node_duty_role(version_id, node_code, role_str)
        return SuccessResponse(data=result, msg="更新节点最低履职角色成功")


@NodeLibraryRouter.post(
    "/versions/{version_id}/nodes/batch-duty-role",
    summary="批量标注草稿基线节点 min_duty_role",
    response_model=ResponseSchema[BatchUpdateDutyRoleOutSchema],
)
async def batch_update_duty_role_controller(
    _auth: Annotated[AuthSchema, Depends(AuthPermission(["module_platform:node_library:update"]))],
    db: Annotated[AsyncSession, Depends(db_getter)],
    version_id: Annotated[int, Path(description="草稿基线版本ID", ge=1)],
    data: BatchUpdateDutyRoleSchema,
) -> JSONResponse:
    with cleared_tenant_context():
        result = await BaselineService(db).batch_update_duty_role(version_id, data)
        return SuccessResponse(data=result, msg="批量更新节点最低履职角色成功")
