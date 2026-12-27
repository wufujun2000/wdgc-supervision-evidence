"""异步合规证据包归档打包后台执行器（T-0036 DoD #3）。

安全边界：
- 仅调用 S3StorageAdapter.download_evidence_object 只读流式拉流并逐件重算 SHA256；
- 严禁调用任何云端删除、Legal Hold 或 Bypass 操作；
- 任意对象摘要与 B301 不一致立即标记 tampered、写最高级别安全告警审计、置任务 blocked_tampered 并清除临时文件；
- 打包成功严格按 B304 六段逻辑归档路径写入 ZIP，并在顶层生成 99_竣工归档总索引/ 双总表。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, update

from app.config.path_conf import BASE_DIR
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.logger import logger
from app.core.tenant_context import TenantRequestContext
from app.modules.mp.evidence.model import BizEvidenceMediaModel, BizEvidenceUploadSessionModel
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.member.service import write_identity_audit
from app.modules.task.storage.core.base import StorageProtocol
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.service import StorageNodeService
from app.modules.tenant.member.model import BizTenantMemberModel
from app.modules.tenant.project.model import BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project_node.model import BizProjectNodeModel
from evidence_contract import TOP_INDEX_DIR

from .excel_builder import (
    build_archive_index_data,
    build_statutory_ledger_data,
    render_category_special_index_xlsx,
    render_master_index_xlsx,
    render_statutory_ledger_xlsx,
)
from .helpers import ensure_private_dir, safe_b304_zip_arcname
from .model import BizEvidenceArchiveJobModel

ARCHIVE_STORAGE_ROOT = BASE_DIR / "tmp" / "evidence_archives"


def _compute_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


async def run_archive_job_background(
    *,
    job_id: int,
    tenant_id: int,
    operator_user_id: int,
    operator_member_id: int,
) -> None:
    """FastAPI BackgroundTasks 入口：独立 DB 会话与租户上下文执行异步归档打包。"""
    TenantRequestContext.clear()
    TenantRequestContext.set(
        TenantRequestContext(
            tenant_id=tenant_id,
            member_id=operator_member_id,
            read_only=False,
        )
    )
    ensure_private_dir(ARCHIVE_STORAGE_ROOT)
    staging_dir: Path | None = None
    final_zip_path: Path | None = None

    try:
        async with async_db_session() as db:
            job = await db.scalar(
                select(BizEvidenceArchiveJobModel).where(
                    BizEvidenceArchiveJobModel.id == job_id,
                    BizEvidenceArchiveJobModel.tenant_id == tenant_id,
                    BizEvidenceArchiveJobModel.is_deleted.is_(False),
                )
            )
            if job is None:
                return
            if job.status != "pending":
                return

            now = datetime.now(UTC)
            job.status = "processing"
            job.started_at = now
            job.updated_time = now
            await db.commit()

            project = await db.scalar(
                select(BizProjectModel).where(
                    BizProjectModel.id == job.project_id,
                    BizProjectModel.tenant_id == tenant_id,
                    BizProjectModel.is_deleted.is_(False),
                )
            )
            if project is None:
                job.status = "failed"
                job.error_message = "关联项目不存在"
                job.finished_at = datetime.now(UTC)
                await db.commit()
                return

            enterprise = await db.get(EnterpriseModel, tenant_id)
            media_stmt = select(BizEvidenceMediaModel).where(
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.project_id == project.id,
                BizEvidenceMediaModel.status == "sealed",
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
            if job.category_scope != "ALL":
                media_stmt = media_stmt.where(BizEvidenceMediaModel.category_code == job.category_scope)
            media_list = list((await db.scalars(media_stmt.order_by(BizEvidenceMediaModel.id.asc()))).all())

            node_stmt = select(BizProjectNodeModel).where(
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project.id,
                BizProjectNodeModel.is_deleted.is_(False),
            )
            if job.category_scope != "ALL":
                node_stmt = node_stmt.where(BizProjectNodeModel.category_code == job.category_scope)
            nodes = list((await db.scalars(node_stmt.order_by(BizProjectNodeModel.id.asc()))).all())
            nodes_by_id = {n.id: n for n in nodes}

            # 缺节点快照时补查（如跨类）
            missing_node_ids = {
                m.project_node_id for m in media_list if m.project_node_id is not None and m.project_node_id not in nodes_by_id
            }
            if missing_node_ids:
                extra_nodes = list(
                    (
                        await db.scalars(
                            select(BizProjectNodeModel).where(
                                BizProjectNodeModel.tenant_id == tenant_id,
                                BizProjectNodeModel.id.in_(missing_node_ids),
                            )
                        )
                    ).all()
                )
                for n in extra_nodes:
                    nodes_by_id[n.id] = n

            job.total_objects = len(media_list)
            await db.commit()

            # 加载上传会话以映射 storage_node_id，复用 S3 只读适配器
            session_ids = {m.upload_session_id for m in media_list}
            sessions_by_id: dict[int, BizEvidenceUploadSessionModel] = {}
            if session_ids:
                s_rows = list(
                    (
                        await db.scalars(
                            select(BizEvidenceUploadSessionModel).where(
                                BizEvidenceUploadSessionModel.tenant_id == tenant_id,
                                BizEvidenceUploadSessionModel.id.in_(session_ids),
                            )
                        )
                    ).all()
                )
                sessions_by_id = {s.id: s for s in s_rows}

            staging_dir = Path(tempfile.mkdtemp(prefix=f"job_{job.id}_", dir=str(ARCHIVE_STORAGE_ROOT)))
            if os.name == "posix":
                os.chmod(staging_dir, 0o700)

            storage_svc = StorageNodeService(AuthSchema(user=CoreUserSchema(id=operator_user_id)), db)
            adapters: dict[int, S3StorageAdapter] = {}
            tampered_details: list[dict] = []
            tampered_ids: set[int] = set()
            verified_count = 0
            staged_files: list[tuple[str, Path]] = []

            try:
                for media in media_list:
                    verified_count += 1
                    # TR-P1-01：已标 tampered 证据持续阻断进入合规出证包（即使远端字节恢复一致亦不得放行）
                    if media.integrity_status == "tampered":
                        tampered_ids.add(media.id)
                        tampered_details.append(
                            {
                                "media_id": media.id,
                                "media_guid": media.media_guid,
                                "storage_path": media.storage_path,
                                "expected_sha256": media.sha256,
                                "computed_sha256": None,
                                "reason": "该证据已标记为篡改失效状态(tampered)，持续阻断进入合规出证包",
                            }
                        )
                        await write_identity_audit(
                            db,
                            event_type="evidence_tamper_alert",
                            source="tenant",
                            operator_user_id=operator_user_id,
                            tenant_id=tenant_id,
                            member_id=operator_member_id,
                            result="tampered",
                            detail={
                                "severity": "critical",
                                "stage": "archive_package",
                                "reason": "pre_marked_tampered",
                                "job_id": job.id,
                                "job_no": job.job_no,
                                "project_id": project.id,
                                "media_id": media.id,
                                "media_guid": media.media_guid,
                                "expected_sha256": media.sha256,
                            },
                        )
                        continue
                    try:
                        arcname = safe_b304_zip_arcname(media.storage_path)
                    except ValueError as exc:
                        tampered_ids.add(media.id)
                        tampered_details.append(
                            {
                                "media_id": media.id,
                                "media_guid": media.media_guid,
                                "storage_path": media.storage_path,
                                "expected_sha256": media.sha256,
                                "computed_sha256": None,
                                "reason": str(exc),
                            }
                        )
                        continue

                    session = sessions_by_id.get(media.upload_session_id)
                    if session is None:
                        tampered_ids.add(media.id)
                        tampered_details.append(
                            {
                                "media_id": media.id,
                                "media_guid": media.media_guid,
                                "storage_path": media.storage_path,
                                "expected_sha256": media.sha256,
                                "computed_sha256": None,
                                "reason": "上传会话缺失，无法读取云端对象",
                            }
                        )
                        continue

                    adapter = adapters.get(session.storage_node_id)
                    if adapter is None:
                        source = await storage_svc.get_active_source_for_evidence(session.storage_node_id)
                        if StorageProtocol(source.protocol) is not StorageProtocol.S3:
                            raise RuntimeError("证据存储源必须为 S3 协议")
                        created = StorageAdapterFactory.create(StorageNodeService._build_config(source))
                        if not isinstance(created, S3StorageAdapter):
                            await created.close()
                            raise RuntimeError("证据存储适配器类型错误")
                        adapter = created
                        adapters[session.storage_node_id] = adapter

                    local_obj = staging_dir / f"obj_{media.id}.bin"
                    computed = await adapter.download_evidence_object(
                        media.object_key, media.version_id, str(local_obj)
                    )
                    if os.name == "posix" and local_obj.is_file():
                        os.chmod(local_obj, 0o600)

                    if computed != media.sha256.lower():
                        tampered_ids.add(media.id)
                        tampered_details.append(
                            {
                                "media_id": media.id,
                                "media_guid": media.media_guid,
                                "storage_path": media.storage_path,
                                "expected_sha256": media.sha256,
                                "computed_sha256": computed,
                                "reason": "SHA256 与固化 B301 不一致（疑似篡改）",
                            }
                        )
                        await db.execute(
                            update(BizEvidenceMediaModel)
                            .where(
                                BizEvidenceMediaModel.id == media.id,
                                BizEvidenceMediaModel.tenant_id == tenant_id,
                            )
                            .values(integrity_status="tampered", updated_time=datetime.now(UTC))
                            .execution_options(synchronize_session=False)
                        )
                        await write_identity_audit(
                            db,
                            event_type="evidence_tamper_alert",
                            source="tenant",
                            operator_user_id=operator_user_id,
                            tenant_id=tenant_id,
                            member_id=operator_member_id,
                            result="tampered",
                            detail={
                                "severity": "critical",
                                "stage": "archive_package",
                                "job_id": job.id,
                                "job_no": job.job_no,
                                "project_id": project.id,
                                "media_id": media.id,
                                "media_guid": media.media_guid,
                                "expected_sha256": media.sha256,
                                "computed_sha256": computed,
                            },
                        )
                    else:
                        await db.execute(
                            update(BizEvidenceMediaModel)
                            .where(
                                BizEvidenceMediaModel.id == media.id,
                                BizEvidenceMediaModel.tenant_id == tenant_id,
                                BizEvidenceMediaModel.integrity_status != "tampered",
                            )
                            .values(integrity_status="valid", updated_time=datetime.now(UTC))
                            .execution_options(synchronize_session=False)
                        )
                        staged_files.append((arcname, local_obj))
            finally:
                for adapter in adapters.values():
                    await adapter.close()

            if tampered_details:
                job.status = "blocked_tampered"
                job.verified_objects = verified_count
                job.tampered_count = len(tampered_details)
                job.tampered_details_json = json.dumps(tampered_details, ensure_ascii=False)
                job.error_message = f"检出 {len(tampered_details)} 份对象 SHA256 校验异常或路径非法，已阻断生成合规出证包"
                job.finished_at = datetime.now(UTC)
                await write_identity_audit(
                    db,
                    event_type="evidence_archive_export",
                    source="tenant",
                    operator_user_id=operator_user_id,
                    tenant_id=tenant_id,
                    member_id=operator_member_id,
                    result="blocked_tampered",
                    detail={
                        "severity": "critical",
                        "job_id": job.id,
                        "job_no": job.job_no,
                        "project_id": project.id,
                        "category_scope": job.category_scope,
                        "tampered_count": len(tampered_details),
                    },
                )
                await db.commit()
                return

            # 生成 99_竣工归档总索引/ 双总表及可选 5-Sheet 法定履约台账
            master_rows, special_rows = build_archive_index_data(project, nodes_by_id, media_list, set())
            master_xlsx = render_master_index_xlsx(project, master_rows)
            special_xlsx = render_category_special_index_xlsx(project, special_rows)

            header_overrides = json.loads(job.header_overrides_json) if job.header_overrides_json else None
            statutory_xlsx: bytes | None = None
            if job.include_statutory_tables:
                director_name, sp_names, user_labels = await _load_project_people_labels(db, tenant_id, project.id)
                header, tables = build_statutory_ledger_data(
                    project,
                    enterprise,
                    nodes,
                    media_list,
                    director_name=director_name,
                    specialty_engineers=sp_names,
                    user_label_map=user_labels,
                    header_overrides=header_overrides,
                )
                statutory_xlsx = render_statutory_ledger_xlsx(header, tables)

            scope_label = "全项目" if job.category_scope == "ALL" else f"{job.category_scope}专项"
            package_filename = f"{project.project_code}_{scope_label}合规证据包_{job.job_no}.zip"
            final_zip_path = ARCHIVE_STORAGE_ROOT / f"job_{job.id}_{job.uuid}.zip"
            with zipfile.ZipFile(final_zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                for arcname, local_obj in staged_files:
                    zf.write(local_obj, arcname=arcname)
                index_prefix = f"{project.project_code}/{TOP_INDEX_DIR}"
                zf.writestr(f"{index_prefix}/《单项目完整履职证据索引总表》_{project.project_code}.xlsx", master_xlsx)
                zf.writestr(f"{index_prefix}/《单类危大专项证据分表》_{project.project_code}.xlsx", special_xlsx)
                if statutory_xlsx is not None:
                    zf.writestr(f"{index_prefix}/《危大工程监理履约记录表》_{project.project_code}.xlsx", statutory_xlsx)
            if os.name == "posix":
                os.chmod(final_zip_path, 0o600)

            job.status = "completed"
            job.verified_objects = verified_count
            job.tampered_count = 0
            job.package_filename = package_filename
            job.package_path = str(final_zip_path)
            job.package_size = final_zip_path.stat().st_size
            job.package_sha256 = _compute_file_sha256(final_zip_path)
            job.finished_at = datetime.now(UTC)

            await write_identity_audit(
                db,
                event_type="evidence_archive_export",
                source="tenant",
                operator_user_id=operator_user_id,
                tenant_id=tenant_id,
                member_id=operator_member_id,
                result="completed",
                detail={
                    "job_id": job.id,
                    "job_no": job.job_no,
                    "project_id": project.id,
                    "category_scope": job.category_scope,
                    "total_objects": verified_count,
                    "package_size": job.package_size,
                    "package_sha256": job.package_sha256,
                },
            )
            await db.commit()
    except Exception:
        logger.exception(f"异步合规证据包归档任务失败: job_id={job_id}")
        if final_zip_path is not None and final_zip_path.exists():
            try:
                final_zip_path.unlink()
            except OSError:
                pass
        try:
            async with async_db_session() as db:
                await db.execute(
                    update(BizEvidenceArchiveJobModel)
                    .where(
                        BizEvidenceArchiveJobModel.id == job_id,
                        BizEvidenceArchiveJobModel.tenant_id == tenant_id,
                    )
                    .values(
                        status="failed",
                        error_message="异步打包执行异常，请联系技术支持核查服务日志",
                        finished_at=datetime.now(UTC),
                        updated_time=datetime.now(UTC),
                    )
                )
                await db.commit()
        except Exception:
            logger.exception(f"回写异步归档失败状态失败: job_id={job_id}")
    finally:
        if staging_dir is not None and staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        TenantRequestContext.clear()


async def _load_project_people_labels(
    db, tenant_id: int, project_id: int
) -> tuple[str, str, dict[int, str]]:
    """查询项目总监姓名、专监姓名串与 user_id → 姓名(工号) 映射。"""
    from app.modules.system.user.model import UserModel

    rows = (
        await db.execute(
            select(
                BizTenantMemberModel.user_id,
                BizTenantMemberModel.emp_no,
                UserModel.name,
                UserModel.username,
                BizProjectMemberModel.role_code,
                BizProjectMemberModel.status,
            )
            .join(UserModel, UserModel.id == BizTenantMemberModel.user_id)
            .outerjoin(
                BizProjectMemberModel,
                (BizProjectMemberModel.member_id == BizTenantMemberModel.id)
                & (BizProjectMemberModel.project_id == project_id)
                & (BizProjectMemberModel.is_deleted.is_(False)),
            )
            .where(
                BizTenantMemberModel.tenant_id == tenant_id,
                BizTenantMemberModel.is_deleted.is_(False),
            )
        )
    ).all()

    director_name = ""
    sp_names: list[str] = []
    labels: dict[int, str] = {}
    for uid, emp_no, name, username, role_code, pm_status in rows:
        display = (name or username or "").strip() or str(emp_no)
        labels[int(uid)] = f"{display}（工号 {emp_no}）"
        if pm_status == 0 and role_code == "SZ" and not director_name:
            director_name = display
        if pm_status == 0 and role_code == "SP" and display not in sp_names:
            sp_names.append(display)
    return director_name, "、".join(sp_names), labels
