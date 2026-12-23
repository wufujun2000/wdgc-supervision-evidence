"""移动端媒体证据 API（/api/v1/mp/evidence/media）。

写操作（草稿创建/移除、seal）强制 require_mp_channel（PC 渠道 403 EX-11）；
只读列表/详情/preview/hash-verify 不因 PC 渠道被误拦，只读入口由 tenant 侧另行提供。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ErrorResponse, ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user, require_mp_channel
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.router_class import OperationLogRoute

from .media_service import EvidenceMediaService
from .schema import (
    EvidenceHashVerifyOutSchema,
    EvidenceMediaDraftCreateSchema,
    EvidenceMediaDraftDeleteOutSchema,
    EvidenceMediaOutSchema,
    EvidencePreviewOutSchema,
)

EvidenceMediaRouter = APIRouter(
    prefix="/evidence/media",
    route_class=OperationLogRoute,
    tags=["小程序-证据媒体"],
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


@EvidenceMediaRouter.post("/drafts", summary="创建媒体证据草稿", response_model=ResponseSchema[EvidenceMediaOutSchema])
async def create_evidence_media_draft_controller(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: EvidenceMediaDraftCreateSchema,
) -> JSONResponse:
    result = await EvidenceMediaService(auth, db).create_draft(data)
    return SuccessResponse(data=result, msg="创建媒体草稿成功")


@EvidenceMediaRouter.post(
    "/{media_id}/seal",
    summary="提交固化媒体证据（写 B302 并锁定）",
    response_model=ResponseSchema[EvidenceMediaOutSchema],
)
async def seal_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    result = await EvidenceMediaService(auth, db).seal_media(media_id)
    return SuccessResponse(data=result, msg="媒体证据固化成功")


@EvidenceMediaRouter.delete(
    "/drafts/{media_id}",
    summary="移除未固化媒体草稿（仅业务软删）",
    response_model=ResponseSchema[EvidenceMediaDraftDeleteOutSchema],
)
async def delete_evidence_media_draft_controller(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    result = await EvidenceMediaService(auth, db).delete_draft(media_id)
    return SuccessResponse(data=result, msg="媒体草稿已移除")


@EvidenceMediaRouter.get(
    "/projects/{project_id}",
    summary="按项目查阅可见媒体证据列表",
    response_model=ResponseSchema[list[EvidenceMediaOutSchema]],
)
async def list_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await EvidenceMediaService(auth, db).list_media(project_id)
    return SuccessResponse(data=result, msg="查询媒体证据列表成功")


@EvidenceMediaRouter.get(
    "/{media_id}",
    summary="查阅单条媒体证据详情",
    response_model=ResponseSchema[EvidenceMediaOutSchema],
)
async def get_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    result = await EvidenceMediaService(auth, db).get_media(media_id)
    return SuccessResponse(data=result, msg="查询媒体证据详情成功")


@EvidenceMediaRouter.get(
    "/{media_id}/preview",
    summary="受控预览媒体证据（短时只读预签名URL）",
    response_model=ResponseSchema[EvidencePreviewOutSchema],
)
async def preview_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    try:
        result = await EvidenceMediaService(auth, db).preview_media(media_id)
    except CustomException as exc:
        return _no_store_error(exc, media_id=media_id)
    return _no_store_json(SuccessResponse(data=result, msg="获取媒体预览地址成功"))


@EvidenceMediaRouter.post(
    "/{media_id}/hash-verify",
    summary="即时流式哈希核验媒体证据",
    response_model=ResponseSchema[EvidenceHashVerifyOutSchema],
)
async def verify_evidence_media_hash_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, Path(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    try:
        result = await EvidenceMediaService(auth, db).verify_media_hash(media_id)
    except CustomException as exc:
        return _no_store_error(exc, media_id=media_id)
    return _no_store_json(SuccessResponse(data=result, msg="媒体证据哈希核验通过"))
