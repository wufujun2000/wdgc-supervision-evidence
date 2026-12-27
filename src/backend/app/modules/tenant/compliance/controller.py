"""合规出证、法定台账、归档导出与到期受控销毁控制器（/api/v1/tenant）。"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Path, Query, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.response import ErrorResponse, ResponseSchema, SuccessResponse
from app.core.base_schema import AuthSchema
from app.core.dependencies import db_getter, get_current_user, redis_getter
from app.core.exceptions import CustomException
from app.core.router_class import OperationLogRoute

from .helpers import APPROVAL_MAX_BYTES, build_content_disposition
from .schema import (
    ArchiveJobCreateSchema,
    ArchiveJobOutSchema,
    ComplianceEvidenceSearchOutSchema,
    ComplianceEvidenceTraceOutSchema,
    DisposalRecordOutSchema,
    MediaRetentionItemOutSchema,
    StatutoryHeaderOverrideSchema,
    StatutoryLedgerPreviewOutSchema,
)
from .service import TenantComplianceService

TenantComplianceRouter = APIRouter(route_class=OperationLogRoute, tags=["租户-合规出证与归档销毁"])


def _no_store_error(exc: CustomException) -> JSONResponse:
    response = ErrorResponse(
        msg=exc.msg,
        code=exc.code,
        status_code=exc.status_code,
        error_code=exc.error_code,
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/evidence/search",
    summary="四维证据索引分页检索（P-TEN-09）",
    response_model=ResponseSchema[ComplianceEvidenceSearchOutSchema],
)
async def search_compliance_evidence_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    category_code: Annotated[str | None, Query(description="B002 危大类别(01~11/00)")] = None,
    stage_code: Annotated[str | None, Query(description="B003 施工阶段(01/02/03)")] = None,
    capture_mode: Annotated[str | None, Query(description="B005 采集形态(V/P)")] = None,
    duty_tag: Annotated[str | None, Query(description="8类履职标签")] = None,
    project_code: Annotated[str | None, Query(description="B001 项目编码")] = None,
    node_code: Annotated[str | None, Query(description="B004 节点编号")] = None,
    shooter_emp_no: Annotated[str | None, Query(description="B008 拍摄人工号")] = None,
    doc_no: Annotated[str | None, Query(description="B009 关联单据编号")] = None,
    media_guid: Annotated[str | None, Query(description="B011 影像GUID")] = None,
    site_location: Annotated[str | None, Query(description="B103 现场部位描述")] = None,
    rectify_flag: Annotated[str | None, Query(description="B105 整改闭环标识")] = None,
    inspect_no: Annotated[str | None, Query(description="B106 监管督查编号")] = None,
    page_no: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).search_evidence(
        project_id,
        category_code=category_code,
        stage_code=stage_code,
        capture_mode=capture_mode,
        duty_tag=duty_tag,
        project_code=project_code,
        node_code=node_code,
        shooter_emp_no=shooter_emp_no,
        doc_no=doc_no,
        media_guid=media_guid,
        site_location=site_location,
        rectify_flag=rectify_flag,
        inspect_no=inspect_no,
        page_no=page_no,
        page_size=page_size,
    )
    return SuccessResponse(data=result, msg="四维证据检索成功")


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/evidence/trace",
    summary="单据号(B009)与影像GUID/文件名(B011)正反向双向追溯",
    response_model=ResponseSchema[ComplianceEvidenceTraceOutSchema],
)
async def trace_compliance_evidence_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    mode: Annotated[str, Query(description="追溯方向 doc|media")],
    query: Annotated[str, Query(min_length=1, description="单据号或影像GUID/标准文件名")],
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).trace_evidence(project_id, mode=mode, query=query)
    return SuccessResponse(data=result, msg="双向追溯查询成功")


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/statutory-ledger/preview",
    summary="法定履约台账5张明细表结构化预览（P-TEN-09）",
    response_model=ResponseSchema[StatutoryLedgerPreviewOutSchema],
)
async def preview_statutory_ledger_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).preview_statutory_ledger(project_id)
    return SuccessResponse(data=result, msg="查询法定履约台账预览成功")


@TenantComplianceRouter.post(
    "/projects/{project_id}/compliance/statutory-ledger/export",
    summary="导出标准化法定履约台账 5-Sheet .xlsx（SA 与无出证权管理员返 403）",
)
async def export_statutory_ledger_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    data: StatutoryHeaderOverrideSchema | None = None,
) -> Response:
    filename, content = await TenantComplianceService(auth, db).export_statutory_ledger_xlsx(project_id, data)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )


@TenantComplianceRouter.post(
    "/projects/{project_id}/compliance/archive-jobs",
    status_code=status.HTTP_202_ACCEPTED,
    summary="创建合规证据包异步归档 ZIP 任务（P-TEN-10）",
    response_model=ResponseSchema[ArchiveJobOutSchema],
)
async def create_archive_job_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    background_tasks: BackgroundTasks,
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    data: ArchiveJobCreateSchema,
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).create_archive_job(project_id, data, background_tasks)
    return SuccessResponse(data=result, msg="已创建异步归档打包任务", status_code=status.HTTP_202_ACCEPTED)


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/archive-jobs",
    summary="查询项目异步归档导出任务列表",
    response_model=ResponseSchema[list[ArchiveJobOutSchema]],
)
async def list_archive_jobs_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).list_archive_jobs(project_id)
    return SuccessResponse(data=result, msg="查询归档导出任务列表成功")


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/archive-jobs/{job_id}",
    summary="查询归档导出任务详情（含 SHA256 阻断明细）",
    response_model=ResponseSchema[ArchiveJobOutSchema],
)
async def get_archive_job_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    job_id: Annotated[int, Path(description="归档任务ID", ge=1)],
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).get_archive_job(project_id, job_id)
    return SuccessResponse(data=result, msg="查询归档导出任务详情成功")


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/archive-jobs/{job_id}/download",
    summary="受控下载已通过全量 SHA256 校验的归档 ZIP 包",
)
async def download_archive_job_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    job_id: Annotated[int, Path(description="归档任务ID", ge=1)],
) -> Response:
    try:
        pkg_path, filename = await TenantComplianceService(auth, db).prepare_archive_job_download(project_id, job_id)
    except CustomException as exc:
        return _no_store_error(exc)
    return FileResponse(
        path=str(pkg_path),
        media_type="application/zip",
        filename=filename,
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/retention",
    summary="查询项目对象级四档留存期与到期判定状态（P-TEN-10）",
    response_model=ResponseSchema[list[MediaRetentionItemOutSchema]],
)
async def list_retention_status_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).list_retention_status(project_id)
    return SuccessResponse(data=result, msg="查询对象级留存状态成功")


@TenantComplianceRouter.post(
    "/projects/{project_id}/compliance/disposals",
    status_code=status.HTTP_201_CREATED,
    summary="上传线下签字审批单并校验密码执行期满受控逻辑销毁（EX-16）",
    response_model=ResponseSchema[DisposalRecordOutSchema],
)
async def execute_controlled_disposal_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    media_id: Annotated[int, Form(ge=1, description="待销毁媒体证据ID")],
    approval_no: Annotated[str, Form(min_length=1, max_length=64, description="审批单编号")],
    approver_name: Annotated[str, Form(min_length=1, max_length=64, description="线下签字企业技术负责人姓名")],
    disposal_reason: Annotated[str, Form(min_length=1, max_length=500, description="销毁原因")],
    operator_password: Annotated[str, Form(min_length=1, description="操作人登录密码二次校验")],
    approval_file: Annotated[UploadFile, File(description="线下签字盖章《影像资料到期销毁审批单》扫描件")],
    signed_date: Annotated[date | None, Form(description="签字日期 YYYY-MM-DD")] = None,
) -> JSONResponse:
    payload = await approval_file.read(APPROVAL_MAX_BYTES + 1)
    result = await TenantComplianceService(auth, db).execute_controlled_disposal(
        project_id=project_id,
        media_id=media_id,
        approval_no=approval_no,
        approver_name=approver_name,
        signed_date=signed_date,
        disposal_reason=disposal_reason,
        operator_password=operator_password,
        attachment_filename=approval_file.filename or "",
        attachment_content_type=approval_file.content_type,
        attachment_bytes=payload,
        redis=redis,
    )
    return SuccessResponse(data=result, msg="已完成到期受控逻辑销毁并永久留存审批台账", status_code=status.HTTP_201_CREATED)


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/disposals",
    summary="查询项目到期销毁审批台账列表",
    response_model=ResponseSchema[list[DisposalRecordOutSchema]],
)
async def list_disposal_records_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
) -> JSONResponse:
    result = await TenantComplianceService(auth, db).list_disposal_records(project_id)
    return SuccessResponse(data=result, msg="查询到期销毁审批台账成功")


@TenantComplianceRouter.get(
    "/projects/{project_id}/compliance/disposals/{disposal_id}/attachment",
    summary="受控下载《影像资料到期销毁审批单》附件",
)
async def download_disposal_attachment_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    project_id: Annotated[int, Path(description="项目ID", ge=1)],
    disposal_id: Annotated[int, Path(description="销毁台账ID", ge=1)],
) -> Response:
    try:
        att_path, filename, content_type = await TenantComplianceService(auth, db).prepare_disposal_attachment_download(
            project_id, disposal_id
        )
    except CustomException as exc:
        return _no_store_error(exc)
    return FileResponse(
        path=str(att_path),
        media_type=content_type,
        filename=filename,
        headers={
            "Content-Disposition": build_content_disposition(filename),
            "Cache-Control": "no-store",
        },
    )
