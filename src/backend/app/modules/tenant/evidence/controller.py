"""租户侧证据只读控制器：列表/详情/预览/哈希核验，严禁任何上传/草稿/seal 入口。"""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi import Path as ApiPath
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute
from app.modules.mp.evidence.response import no_store_error, no_store_json
from app.modules.mp.evidence.schema import (
    EvidenceHashVerifyOutSchema,
    EvidenceMediaOutSchema,
    EvidencePreviewOutSchema,
)
from app.modules.tenant.compliance.helpers import build_content_disposition
from app.modules.tenant.compliance.service import TenantComplianceService

from .service import TenantEvidenceService

TenantEvidenceRouter = APIRouter(
    prefix="/evidence/media",
    route_class=OperationLogRoute,
    tags=["租户-证据只读查阅"],
)


@TenantEvidenceRouter.get(
    "/projects/{project_id}",
    summary="只读查阅项目证据列表",
    response_model=ResponseSchema[list[EvidenceMediaOutSchema]],
)
async def tenant_list_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, ApiPath(description="项目ID", ge=1)],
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
    media_id: Annotated[int, ApiPath(description="媒体证据ID", ge=1)],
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
    media_id: Annotated[int, ApiPath(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    try:
        result = await TenantEvidenceService(auth, db).preview_media(media_id)
    except CustomException as exc:
        return no_store_error(exc, media_id=media_id)
    return no_store_json(SuccessResponse(data=result, msg="获取媒体预览地址成功"))


@TenantEvidenceRouter.post(
    "/{media_id}/hash-verify",
    summary="即时流式哈希核验媒体证据",
    response_model=ResponseSchema[EvidenceHashVerifyOutSchema],
)
async def tenant_verify_evidence_media_hash_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    media_id: Annotated[int, ApiPath(description="媒体证据ID", ge=1)],
) -> JSONResponse:
    try:
        result = await TenantEvidenceService(auth, db).verify_media_hash(media_id)
    except CustomException as exc:
        return no_store_error(exc, media_id=media_id)
    return no_store_json(SuccessResponse(data=result, msg="媒体证据哈希核验通过"))


def _unlink_temp_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


@TenantEvidenceRouter.get(
    "/{media_id}/download",
    summary="单件原件合规下载（强制流式重算 SHA256，篡改阻断并写高危审计）",
)
async def tenant_download_evidence_media_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    background_tasks: BackgroundTasks,
    media_id: Annotated[int, ApiPath(description="媒体证据ID", ge=1)],
):
    try:
        tmp_path, filename = await TenantComplianceService(auth, db).prepare_single_media_download(media_id)
    except CustomException as exc:
        return no_store_error(exc, media_id=media_id)
    background_tasks.add_task(_unlink_temp_file, tmp_path)
    return FileResponse(
        path=str(tmp_path),
        media_type="application/octet-stream",
        filename=filename,
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )
