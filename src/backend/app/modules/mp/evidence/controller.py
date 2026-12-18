"""移动端证据上传 API（/api/v1/mp/evidence/multipart）。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, require_mp_channel
from app.core.router_class import OperationLogRoute

from .schema import EvidenceUploadInitSchema, EvidenceUploadSessionOutSchema
from .service import EvidenceUploadService

EvidenceUploadRouter = APIRouter(
    prefix="/evidence/multipart",
    route_class=OperationLogRoute,
    tags=["小程序-证据双层分片上传"],
)
SessionResponse = ResponseSchema[EvidenceUploadSessionOutSchema]


@EvidenceUploadRouter.post("/init", summary="创建证据上传会话", response_model=SessionResponse)
async def init_evidence_upload(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    data: EvidenceUploadInitSchema,
) -> JSONResponse:
    result = await EvidenceUploadService(auth, db).create(data)
    # 真实 HTTP 客户端可在依赖事务结束前立即发送第一片；响应前提交，确保会话对后续请求可见。
    await db.commit()
    return SuccessResponse(data=result, msg="创建证据上传会话成功")


@EvidenceUploadRouter.get("/{session_id}", summary="查询证据上传会话", response_model=SessionResponse)
async def get_evidence_upload(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_id: Annotated[str, Path(min_length=1, max_length=64)],
) -> JSONResponse:
    result = await EvidenceUploadService(auth, db).get(session_id)
    return SuccessResponse(data=result)


@EvidenceUploadRouter.put("/{session_id}/chunks/{chunk_index}", summary="上传一个 2 MiB 证据分片", response_model=SessionResponse)
async def put_evidence_chunk(
    request: Request,
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_id: Annotated[str, Path(min_length=1, max_length=64)],
    chunk_index: Annotated[int, Path(ge=0)],
    chunk_sha256: Annotated[str, Header(alias="X-Chunk-SHA256", pattern=r"^[0-9a-f]{64}$")],
) -> JSONResponse:
    result = await EvidenceUploadService(auth, db).put_chunk(session_id, chunk_index, chunk_sha256, request.stream())
    # 分片登记须在响应前可见，避免紧随其后的 complete 或其他分片读到旧状态。
    await db.commit()
    return SuccessResponse(data=result, msg="证据分片接收成功")


@EvidenceUploadRouter.post("/{session_id}/complete", summary="校验并固化完整证据", response_model=SessionResponse)
async def complete_evidence_upload(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_id: Annotated[str, Path(min_length=1, max_length=64)],
) -> JSONResponse:
    result = await EvidenceUploadService(auth, db).complete(session_id)
    return SuccessResponse(data=result, msg="证据固化成功")


@EvidenceUploadRouter.delete("/{session_id}", summary="终止未完成证据上传", response_model=SessionResponse)
async def abort_evidence_upload(
    auth: Annotated[AuthSchema, Depends(require_mp_channel)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    session_id: Annotated[str, Path(min_length=1, max_length=64)],
) -> JSONResponse:
    result = await EvidenceUploadService(auth, db).abort(session_id)
    await db.commit()
    return SuccessResponse(data=result, msg="证据上传会话已终止")
