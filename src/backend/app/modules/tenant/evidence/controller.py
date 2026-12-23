"""租户侧证据只读控制器：列表/详情/预览/哈希核验，严禁任何上传/草稿/seal 入口。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ErrorResponse, ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.router_class import OperationLogRoute
from app.modules.mp.evidence.schema import (
    EvidenceHashVerifyOutSchema,
    EvidenceMediaOutSchema,
    EvidencePreviewOutSchema,
)

from .service import TenantEvidenceService

TenantEvidenceRouter = APIRouter(
    prefix="/evidence/media",
    route_class=OperationLogRoute,
    tags=["租户-证据只读查阅"],
)


def _no_store_json(response: JSONResponse) -> JSONResponse:
    response.headers["Cache-Control"] = "no-store"
    return response


def _no_store_error(exc: CustomException, *, media_id: int) -> JSONResponse:
    """路由内捕获 CustomException 时补记告警日志（与全局处理器同级别）并保持 no-store。"""
    logger.warning(
        "[证据媒体异常] media_id={} | code={} | status={} | error_code={} | msg={}",
        media_id,
        exc.code,
        exc.status_code,
        exc.error_code,
        exc.msg,
    )
    response = ErrorResponse(
        msg=exc.msg,
        code=exc.code,
        status_code=exc.status_code,
        error_code=exc.error_code,
    )
    return _no_store_json(response)


@TenantEvidenceRouter.get(
    "/projects/{project_id}",
    summary="只读查阅项目证据列表",
    response_model=ResponseSchema[list[EvidenceMediaOutSchema]],
)
async def tenant_list_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantEvidenceService(auth, db).list_media(project_id)
    return SuccessResponse(data=result, msg="查询项目证据列表成功")


@TenantEvidenceRouter.get(
    "/{media_id}",
    summary="只读查阅媒体证据详情",
    response_model=ResponseSchema[EvidenceMediaOutSchema],
)
async def tenant_get_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    result = await TenantEvidenceService(auth, db).get_media(media_id)
    return SuccessResponse(data=result, msg="查询媒体证据详情成功")


@TenantEvidenceRouter.get(
    "/{media_id}/preview",
    summary="受控预览媒体证据（短时只读预签名URL）",
    response_model=ResponseSchema[EvidencePreviewOutSchema],
)
async def tenant_preview_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    try:
        result = await TenantEvidenceService(auth, db).preview_media(media_id)
    except CustomException as exc:
        return _no_store_error(exc, media_id=media_id)
    return _no_store_json(SuccessResponse(data=result, msg="获取媒体预览地址成功"))


@TenantEvidenceRouter.post(
    "/{media_id}/hash-verify",
    summary="即时流式哈希核验媒体证据",
    response_model=ResponseSchema[EvidenceHashVerifyOutSchema],
)
async def tenant_verify_evidence_media_hash_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    try:
        result = await TenantEvidenceService(auth, db).verify_media_hash(media_id)
    except CustomException as exc:
        return _no_store_error(exc, media_id=media_id)
    return _no_store_json(SuccessResponse(data=result, msg="媒体证据哈希核验通过"))
