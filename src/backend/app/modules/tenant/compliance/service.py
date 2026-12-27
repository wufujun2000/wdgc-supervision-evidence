"""合规出证、法定台账、归档导出与到期受控销毁核心业务服务（T-0036 B3-B）。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import BackgroundTasks
from redis.asyncio import Redis
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.config.path_conf import BASE_DIR
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.tenant_context import TenantRequestContext, cleared_tenant_context
from app.core.tenant_permission import has_any_permission, require_permission
from app.modules.mp.evidence.model import BizEvidenceMediaModel, BizEvidenceUploadSessionModel
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.member.service import write_identity_audit
from app.modules.platform.node_library.model import PlatStandardNodeModel
from app.modules.system.auth.service import verify_operator_password
from app.modules.system.user.model import UserModel
from app.modules.task.storage.core.base import StorageProtocol
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.service import StorageNodeService
from app.modules.tenant.member.model import BizTenantMemberModel
from app.modules.tenant.project.model import BizProjectMemberHazardModel, BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project_node.model import BizProjectNodeModel
from evidence_contract import NON_LIST_CATEGORY_CODE, NonListScene

from .archive_worker import ARCHIVE_STORAGE_ROOT, _load_project_people_labels, run_archive_job_background
from .excel_builder import build_statutory_ledger_data, render_statutory_ledger_xlsx
from .helpers import (
    attested_to_cn_date,
    category_display_name,
    derive_duty_tags,
    ensure_private_dir,
    escape_like,
    evaluate_media_retention,
    validate_approval_attachment,
)
from .model import BizEvidenceArchiveJobModel, BizEvidenceDisposalRecordModel
from .schema import (
    ArchiveJobCreateSchema,
    ArchiveJobOutSchema,
    ComplianceEvidenceItemOutSchema,
    ComplianceEvidenceSearchOutSchema,
    ComplianceEvidenceTraceOutSchema,
    DisposalRecordOutSchema,
    MediaRetentionItemOutSchema,
    StatutoryHeaderOverrideSchema,
    StatutoryLedgerPreviewOutSchema,
    TamperedObjectDetailSchema,
)

DISPOSAL_APPROVAL_ROOT = BASE_DIR / "tmp" / "disposal_approvals"
SINGLE_DOWNLOAD_TEMP_ROOT = BASE_DIR / "tmp" / "evidence_downloads"


def _compute_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


@dataclass(frozen=True, slots=True)
class _ComplianceScope:
    tenant_id: int
    project_id: int
    user_id: int
    member_id: int
    is_tenant_export_admin: bool
    is_full_project: bool
    project_role: str | None
    hazards: frozenset[str]


class TenantComplianceService:
    """P-TEN-09 / P-TEN-10 合规出证业务服务（严禁任何云端物理删除或对象锁绕过操作）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    def _require_identity(self, *, write: bool = False) -> tuple[int, int, int]:
        ctx = TenantRequestContext.get()
        user_id = self.auth.user.id if self.auth and self.auth.user else None
        if ctx is None or ctx.tenant_id is None or ctx.member_id is None or user_id is None:
            raise CustomException(msg="仅企业内在职成员可访问合规出证模块", code=RET.FORBIDDEN.code)
        if write and ctx.read_only:
            raise CustomException(msg="当前租户上下文为只读，禁止执行写操作", code=RET.FORBIDDEN.code)
        return ctx.tenant_id, ctx.member_id, user_id

    async def _require_project(self, tenant_id: int, project_id: int) -> BizProjectModel:
        project = await self.db.scalar(
            select(BizProjectModel).where(
                BizProjectModel.id == project_id,
                BizProjectModel.tenant_id == tenant_id,
                BizProjectModel.is_deleted.is_(False),
            )
        )
        if project is None:
            raise CustomException(msg="项目不存在或无权访问", code=RET.NOT_FOUND.code)
        return project

    async def _resolve_scope(
        self,
        tenant_id: int,
        project_id: int,
        member_id: int,
        user_id: int,
    ) -> _ComplianceScope:
        """P-TEN-09 统一查阅范围（仅持 project_member_assign 等无出证权管理员返 403）。"""
        is_export_admin = await has_any_permission(self.db, {"tenant_evidence_export"})
        appt = (
            await self.db.execute(
                select(BizProjectMemberModel).where(
                    BizProjectMemberModel.tenant_id == tenant_id,
                    BizProjectMemberModel.project_id == project_id,
                    BizProjectMemberModel.member_id == member_id,
                    BizProjectMemberModel.status == 0,
                    BizProjectMemberModel.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        role = appt.role_code if appt is not None else None
        hazards: frozenset[str] = frozenset()
        if role == "SP" and appt is not None:
            rows = (
                await self.db.execute(
                    select(BizProjectMemberHazardModel.hazard_code).where(
                        BizProjectMemberHazardModel.tenant_id == tenant_id,
                        BizProjectMemberHazardModel.project_member_id == appt.id,
                        BizProjectMemberHazardModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
            hazards = frozenset(str(c) for c in rows)

        if not is_export_admin and role is None:
            raise CustomException(
                msg="仅企业拥有者、获「出证归档与台账导出」权限管理员或本项目在任监理成员可访问",
                code=RET.FORBIDDEN.code,
            )
        is_full = is_export_admin or role == "SZ"
        return _ComplianceScope(
            tenant_id=tenant_id,
            project_id=project_id,
            user_id=user_id,
            member_id=member_id,
            is_tenant_export_admin=is_export_admin,
            is_full_project=is_full,
            project_role=role,
            hazards=hazards,
        )

    @staticmethod
    def _media_scope_condition(scope: _ComplianceScope):
        if scope.is_full_project:
            return None
        nonlist = BizEvidenceMediaModel.category_code == NON_LIST_CATEGORY_CODE
        if scope.project_role == "SP":
            return or_(
                and_(~nonlist, BizEvidenceMediaModel.category_code.in_(sorted(scope.hazards))),
                and_(nonlist, BizEvidenceMediaModel.created_id == scope.user_id),
            )
        if scope.project_role == "SA":
            return and_(
                BizEvidenceMediaModel.created_id == scope.user_id,
                or_(
                    ~nonlist,
                    BizEvidenceMediaModel.nonlist_scene == NonListScene.CROSS_CATEGORY_DRILL.value,
                ),
            )
        return BizEvidenceMediaModel.id < 0

    @staticmethod
    def _require_p_ten_10_read_scope(scope: _ComplianceScope) -> None:
        if not scope.is_full_project:
            raise CustomException(
                msg="仅企业拥有者、获「出证归档与台账导出」权限管理员或本项目总监(SZ)可访问归档导出与留存台账",
                code=RET.FORBIDDEN.code,
            )

    @staticmethod
    def _require_statutory_export_scope(scope: _ComplianceScope) -> None:
        # T-0015 #21 / E-01 P1：SA 一律禁止导出法定台账
        if not scope.is_full_project and scope.project_role != "SP":
            raise CustomException(
                msg="监理员(SA)及未获「出证归档与台账导出」权限的角色禁止导出法定履约台账",
                code=RET.FORBIDDEN.code,
            )

    async def _load_nodes_map(self, tenant_id: int, project_id: int) -> dict[int, BizProjectNodeModel]:
        rows = list(
            (
                await self.db.scalars(
                    select(BizProjectNodeModel).where(
                        BizProjectNodeModel.tenant_id == tenant_id,
                        BizProjectNodeModel.project_id == project_id,
                        BizProjectNodeModel.is_deleted.is_(False),
                    )
                )
            ).all()
        )
        return {n.id: n for n in rows}

    async def _load_sub_table_group_map(self, nodes_map: dict[int, BizProjectNodeModel]) -> dict[int, str | None]:
        std_ids = {n.standard_node_id for n in nodes_map.values() if n.standard_node_id is not None}
        if not std_ids:
            return {}
        with cleared_tenant_context():
            rows = (
                await self.db.execute(
                    select(PlatStandardNodeModel.id, PlatStandardNodeModel.sub_table_group).where(
                        PlatStandardNodeModel.id.in_(std_ids)
                    )
                )
            ).all()
        return {int(sid): grp for sid, grp in rows}

    async def _load_project_last_attested_date(self, tenant_id: int, project_id: int) -> date | None:
        """查询项目末次已固化/已处置证据 B302（attested_at）的东八区日期，用于防倒填留存基线兜底。"""
        last_attested = await self.db.scalar(
            select(BizEvidenceMediaModel.attested_at)
            .where(
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.project_id == project_id,
                BizEvidenceMediaModel.status.in_(("sealed", "disposed")),
                BizEvidenceMediaModel.is_deleted.is_(False),
                BizEvidenceMediaModel.attested_at.is_not(None),
            )
            .order_by(BizEvidenceMediaModel.attested_at.desc())
            .limit(1)
        )
        return attested_to_cn_date(last_attested)

    @staticmethod
    def _to_evidence_item(
        media: BizEvidenceMediaModel,
        project: BizProjectModel,
        node: BizProjectNodeModel | None,
        sub_table_group: str | None = None,
        *,
        project_last_attested_date: date | None = None,
    ) -> ComplianceEvidenceItemOutSchema:
        filename = media.storage_path.rsplit("/", 1)[-1] if "/" in media.storage_path else media.storage_path
        doc_nos = [d.strip() for d in (media.related_doc_nos or "").split(",") if d.strip()]
        duty_tags = derive_duty_tags(
            category_code=media.category_code,
            stage_code=media.stage_code,
            attach_tag=media.attach_tag,
            rectify_flag=media.rectify_flag,
            is_accident=bool(media.is_accident),
            process_name=node.process_name if node else media.core_risk_brief,
            sub_table_group=sub_table_group,
            node_status=node.node_status if node else None,
        )
        ret = evaluate_media_retention(
            media,
            project,
            node,
            project_last_attested_date=project_last_attested_date,
        )
        return ComplianceEvidenceItemOutSchema(
            id=media.id,
            uuid=media.uuid,
            project_id=media.project_id,
            project_node_id=media.project_node_id,
            project_code=media.project_code,
            category_code=media.category_code,
            category_label=category_display_name(media.category_code),
            stage_code=media.stage_code,
            node_code=media.node_code,
            capture_mode=media.capture_mode,
            media_kind=media.media_kind,
            shot_at=media.shot_at,
            attested_at=media.attested_at,
            shooter_emp_no=media.shooter_emp_no,
            uploader_emp_no=media.uploader_emp_no,
            related_doc_nos=media.related_doc_nos,
            doc_nos=doc_nos,
            core_risk_brief=media.core_risk_brief,
            media_guid=media.media_guid,
            site_location_desc=media.site_location_desc,
            rectify_flag=media.rectify_flag,
            supervision_inspect_no=media.supervision_inspect_no,
            attach_tag=media.attach_tag,
            is_accident=bool(media.is_accident),
            nonlist_scene=media.nonlist_scene,
            sha256=media.sha256,
            storage_path=media.storage_path,
            filename=filename,
            status=media.status,
            integrity_status=media.integrity_status,
            duty_tags=duty_tags,
            node_status=node.node_status if node else None,
            node_process_name=node.process_name if node else None,
            node_site_part=node.site_part if node else None,
            node_baseline_version_id=node.baseline_version_id if node else None,
            node_min_duty_role=node.min_duty_role if node else None,
            node_has_defect=bool(node.has_defect) if node else None,
            retention_class=ret.retention_class,
            disposal_state=ret.disposal_state,
        )

    # ── 1. 四维证据索引与正反向双向检索（DoD #1）─────────────────────────

    async def search_evidence(
        self,
        project_id: int,
        *,
        category_code: str | None = None,
        stage_code: str | None = None,
        capture_mode: str | None = None,
        duty_tag: str | None = None,
        project_code: str | None = None,
        node_code: str | None = None,
        shooter_emp_no: str | None = None,
        doc_no: str | None = None,
        media_guid: str | None = None,
        site_location: str | None = None,
        rectify_flag: str | None = None,
        inspect_no: str | None = None,
        page_no: int = 1,
        page_size: int = 20,
    ) -> ComplianceEvidenceSearchOutSchema:
        tenant_id, member_id, user_id = self._require_identity()
        project = await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)

        stmt = select(BizEvidenceMediaModel).where(
            BizEvidenceMediaModel.tenant_id == tenant_id,
            BizEvidenceMediaModel.project_id == project_id,
            BizEvidenceMediaModel.status.in_(("sealed", "disposed")),
            BizEvidenceMediaModel.is_deleted.is_(False),
        )
        cond = self._media_scope_condition(scope)
        if cond is not None:
            stmt = stmt.where(cond)
        if category_code:
            stmt = stmt.where(BizEvidenceMediaModel.category_code == category_code)
        if stage_code:
            stmt = stmt.where(BizEvidenceMediaModel.stage_code == stage_code)
        if capture_mode:
            stmt = stmt.where(BizEvidenceMediaModel.capture_mode == capture_mode)
        if project_code:
            stmt = stmt.where(BizEvidenceMediaModel.project_code == project_code.strip())
        if node_code:
            stmt = stmt.where(BizEvidenceMediaModel.node_code == node_code.strip())
        if shooter_emp_no:
            stmt = stmt.where(BizEvidenceMediaModel.shooter_emp_no == shooter_emp_no.strip())
        if doc_no:
            escaped = escape_like(doc_no.strip())
            stmt = stmt.where(BizEvidenceMediaModel.related_doc_nos.ilike(f"%{escaped}%", escape="\\"))
        if media_guid:
            stmt = stmt.where(BizEvidenceMediaModel.media_guid == media_guid.strip())
        if site_location:
            escaped = escape_like(site_location.strip())
            stmt = stmt.where(BizEvidenceMediaModel.site_location_desc.ilike(f"%{escaped}%", escape="\\"))
        if rectify_flag:
            stmt = stmt.where(BizEvidenceMediaModel.rectify_flag == rectify_flag.strip().upper())
        if inspect_no:
            escaped = escape_like(inspect_no.strip())
            stmt = stmt.where(BizEvidenceMediaModel.supervision_inspect_no.ilike(f"%{escaped}%", escape="\\"))

        rows = list((await self.db.scalars(stmt.order_by(BizEvidenceMediaModel.shot_at.desc(), BizEvidenceMediaModel.id.desc()))).all())
        nodes_map = await self._load_nodes_map(tenant_id, project_id)
        sub_group_map = await self._load_sub_table_group_map(nodes_map)
        project_last_attested_date = await self._load_project_last_attested_date(tenant_id, project_id)
        items = [
            self._to_evidence_item(
                m,
                project,
                (node := nodes_map.get(m.project_node_id) if m.project_node_id is not None else None),
                sub_group_map.get(node.standard_node_id) if (node and node.standard_node_id is not None) else None,
                project_last_attested_date=project_last_attested_date,
            )
            for m in rows
        ]
        if duty_tag:
            wanted = duty_tag.strip()
            items = [it for it in items if wanted in it.duty_tags]

        total = len(items)
        start = (page_no - 1) * page_size
        page_items = items[start : start + page_size]
        return ComplianceEvidenceSearchOutSchema(
            total=total,
            page_no=page_no,
            page_size=page_size,
            items=page_items,
        )

    async def trace_evidence(
        self,
        project_id: int,
        *,
        mode: str,
        query: str,
    ) -> ComplianceEvidenceTraceOutSchema:
        """B009↔B011/标准文件名 正反向双向追溯（DoD #1）。"""
        if mode not in {"doc", "media"}:
            raise CustomException(msg="mode 仅支持 doc 或 media")
        q = (query or "").strip()
        if not q:
            raise CustomException(msg="追溯关键词不能为空")

        tenant_id, member_id, user_id = self._require_identity()
        project = await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)

        stmt = select(BizEvidenceMediaModel).where(
            BizEvidenceMediaModel.tenant_id == tenant_id,
            BizEvidenceMediaModel.project_id == project_id,
            BizEvidenceMediaModel.status.in_(("sealed", "disposed")),
            BizEvidenceMediaModel.is_deleted.is_(False),
        )
        cond = self._media_scope_condition(scope)
        if cond is not None:
            stmt = stmt.where(cond)

        escaped = escape_like(q)
        if mode == "doc":
            stmt = stmt.where(BizEvidenceMediaModel.related_doc_nos.ilike(f"%{escaped}%", escape="\\"))
        else:
            stmt = stmt.where(
                or_(
                    BizEvidenceMediaModel.media_guid.ilike(f"%{escaped}%", escape="\\"),
                    BizEvidenceMediaModel.storage_path.ilike(f"%{escaped}%", escape="\\"),
                )
            )
        rows = list((await self.db.scalars(stmt.order_by(BizEvidenceMediaModel.id.asc()))).all())
        nodes_map = await self._load_nodes_map(tenant_id, project_id)
        sub_group_map = await self._load_sub_table_group_map(nodes_map)
        project_last_attested_date = await self._load_project_last_attested_date(tenant_id, project_id)
        items = [
            self._to_evidence_item(
                m,
                project,
                (node := nodes_map.get(m.project_node_id) if m.project_node_id is not None else None),
                sub_group_map.get(node.standard_node_id) if (node and node.standard_node_id is not None) else None,
                project_last_attested_date=project_last_attested_date,
            )
            for m in rows
        ]
        # 单据号严格精确段匹配过滤，防止 A.0.3 误命中 A.0.30
        if mode == "doc":
            ql = q.lower()
            items = [it for it in items if any(d.lower() == ql for d in it.doc_nos)]

        return ComplianceEvidenceTraceOutSchema(
            mode=mode,  # type: ignore[arg-type]
            query=q,
            matched_count=len(items),
            items=items,
        )

    # ── 2. 法定履约台账 5-Sheet .xlsx 预览与导出（DoD #2）────────────────

    async def _load_statutory_context(
        self,
        scope: _ComplianceScope,
        project: BizProjectModel,
        header_overrides: StatutoryHeaderOverrideSchema | None = None,
    ) -> tuple[dict[str, str], dict[str, list]]:
        enterprise = await self.db.get(EnterpriseModel, scope.tenant_id)
        node_stmt = select(BizProjectNodeModel).where(
            BizProjectNodeModel.tenant_id == scope.tenant_id,
            BizProjectNodeModel.project_id == project.id,
            BizProjectNodeModel.is_deleted.is_(False),
        )
        media_stmt = select(BizEvidenceMediaModel).where(
            BizEvidenceMediaModel.tenant_id == scope.tenant_id,
            BizEvidenceMediaModel.project_id == project.id,
            BizEvidenceMediaModel.status.in_(("sealed", "disposed")),
            BizEvidenceMediaModel.is_deleted.is_(False),
        )
        if not scope.is_full_project:
            if scope.project_role == "SP":
                node_stmt = node_stmt.where(BizProjectNodeModel.category_code.in_(sorted(scope.hazards)))
                media_stmt = media_stmt.where(self._media_scope_condition(scope))
            elif scope.project_role == "SA":
                node_stmt = node_stmt.where(BizProjectNodeModel.submitted_by_user_id == scope.user_id)
                media_stmt = media_stmt.where(self._media_scope_condition(scope))

        nodes = list((await self.db.scalars(node_stmt.order_by(BizProjectNodeModel.id.asc()))).all())
        media_list = list((await self.db.scalars(media_stmt.order_by(BizEvidenceMediaModel.id.asc()))).all())
        director_name, sp_names, user_labels = await _load_project_people_labels(self.db, scope.tenant_id, project.id)
        overrides_dict = header_overrides.model_dump(exclude_none=True) if header_overrides else None
        return build_statutory_ledger_data(
            project,
            enterprise,
            nodes,
            media_list,
            director_name=director_name,
            specialty_engineers=sp_names,
            user_label_map=user_labels,
            header_overrides=overrides_dict,
        )

    async def preview_statutory_ledger(self, project_id: int) -> StatutoryLedgerPreviewOutSchema:
        tenant_id, member_id, user_id = self._require_identity()
        project = await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        header, tables = await self._load_statutory_context(scope, project)
        return StatutoryLedgerPreviewOutSchema(
            project_id=project.id,
            project_code=project.project_code,
            header=header,
            summary_rows=tables["summary"],
            patrol_rows=tables["patrol"],
            side_station_rows=tables["side_station"],
            rectify_rows=tables["rectify"],
            acceptance_rows=tables["acceptance"],
        )

    async def export_statutory_ledger_xlsx(
        self,
        project_id: int,
        header_overrides: StatutoryHeaderOverrideSchema | None = None,
    ) -> tuple[str, bytes]:
        tenant_id, member_id, user_id = self._require_identity()
        project = await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_statutory_export_scope(scope)

        header, tables = await self._load_statutory_context(scope, project, header_overrides)
        content = render_statutory_ledger_xlsx(header, tables)
        filename = f"{project.project_code}_危大工程监理履约记录表.xlsx"

        await write_identity_audit(
            self.db,
            event_type="statutory_ledger_export",
            source="tenant",
            operator_user_id=user_id,
            tenant_id=tenant_id,
            member_id=member_id,
            result="success",
            detail={
                "project_id": project.id,
                "project_code": project.project_code,
                "scope": "full" if scope.is_full_project else scope.project_role,
                "byte_size": len(content),
            },
        )
        await self.db.commit()
        return filename, content

    # ── 3. 合规证据包异步归档任务与下载（DoD #3）─────────────────────────

    @staticmethod
    def _to_job_out(job: BizEvidenceArchiveJobModel) -> ArchiveJobOutSchema:
        details = []
        if job.tampered_details_json:
            try:
                raw_list = json.loads(job.tampered_details_json)
                details = [TamperedObjectDetailSchema.model_validate(item) for item in raw_list]
            except Exception:
                details = []
        return ArchiveJobOutSchema(
            id=job.id,
            uuid=job.uuid,
            job_no=job.job_no,
            project_id=job.project_id,
            category_scope=job.category_scope,
            include_statutory_tables=bool(job.include_statutory_tables),
            status=job.status,
            total_objects=job.total_objects,
            verified_objects=job.verified_objects,
            tampered_count=job.tampered_count,
            tampered_details=details,
            package_filename=job.package_filename,
            package_size=job.package_size,
            package_sha256=job.package_sha256,
            error_message=job.error_message,
            started_at=job.started_at,
            finished_at=job.finished_at,
            created_time=job.created_time,
        )

    async def create_archive_job(
        self,
        project_id: int,
        data: ArchiveJobCreateSchema,
        background_tasks: BackgroundTasks,
    ) -> ArchiveJobOutSchema:
        tenant_id, member_id, user_id = self._require_identity(write=True)
        project = await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)

        job_no = f"EXP-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        job = BizEvidenceArchiveJobModel(
            tenant_id=tenant_id,
            project_id=project.id,
            job_no=job_no,
            category_scope=data.category_scope,
            include_statutory_tables=data.include_statutory_tables,
            status="pending",
            header_overrides_json=(
                json.dumps(data.header_overrides.model_dump(exclude_none=True), ensure_ascii=False)
                if data.header_overrides
                else None
            ),
            created_id=user_id,
            updated_id=user_id,
        )
        self.db.add(job)
        await self.db.flush()
        await write_identity_audit(
            self.db,
            event_type="evidence_archive_job_create",
            source="tenant",
            operator_user_id=user_id,
            tenant_id=tenant_id,
            member_id=member_id,
            result="success",
            detail={
                "project_id": project.id,
                "job_id": job.id,
                "job_no": job.job_no,
                "category_scope": job.category_scope,
                "include_statutory_tables": job.include_statutory_tables,
            },
        )
        out = self._to_job_out(job)
        job_id = job.id
        await self.db.commit()

        background_tasks.add_task(
            run_archive_job_background,
            job_id=job_id,
            tenant_id=tenant_id,
            operator_user_id=user_id,
            operator_member_id=member_id,
        )
        return out

    async def list_archive_jobs(self, project_id: int) -> list[ArchiveJobOutSchema]:
        tenant_id, member_id, user_id = self._require_identity()
        await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)
        rows = list(
            (
                await self.db.scalars(
                    select(BizEvidenceArchiveJobModel)
                    .where(
                        BizEvidenceArchiveJobModel.tenant_id == tenant_id,
                        BizEvidenceArchiveJobModel.project_id == project_id,
                        BizEvidenceArchiveJobModel.is_deleted.is_(False),
                    )
                    .order_by(BizEvidenceArchiveJobModel.id.desc())
                )
            ).all()
        )
        return [self._to_job_out(row) for row in rows]

    async def get_archive_job(self, project_id: int, job_id: int) -> ArchiveJobOutSchema:
        tenant_id, member_id, user_id = self._require_identity()
        await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)
        job = await self.db.scalar(
            select(BizEvidenceArchiveJobModel).where(
                BizEvidenceArchiveJobModel.id == job_id,
                BizEvidenceArchiveJobModel.project_id == project_id,
                BizEvidenceArchiveJobModel.tenant_id == tenant_id,
                BizEvidenceArchiveJobModel.is_deleted.is_(False),
            )
        )
        if job is None:
            raise CustomException(msg="归档导出任务不存在", code=RET.NOT_FOUND.code)
        return self._to_job_out(job)

    async def prepare_archive_job_download(self, project_id: int, job_id: int) -> tuple[Path, str]:
        tenant_id, member_id, user_id = self._require_identity()
        await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)
        job = await self.db.scalar(
            select(BizEvidenceArchiveJobModel).where(
                BizEvidenceArchiveJobModel.id == job_id,
                BizEvidenceArchiveJobModel.project_id == project_id,
                BizEvidenceArchiveJobModel.tenant_id == tenant_id,
                BizEvidenceArchiveJobModel.is_deleted.is_(False),
            )
        )
        if job is None:
            raise CustomException(msg="归档导出任务不存在", code=RET.NOT_FOUND.code)
        if job.status != "completed" or not job.package_path or not job.package_filename:
            raise CustomException(
                msg="当前归档任务尚未完成或已被哈希异常阻断，不可下载",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH if job.status == "blocked_tampered" else None,
            )
        pkg = Path(job.package_path).resolve()
        if not pkg.is_relative_to(ARCHIVE_STORAGE_ROOT.resolve()):
            raise CustomException(msg="归档包存储路径越界，已拒绝下载", code=RET.FORBIDDEN.code)
        if not pkg.is_file():
            raise CustomException(msg="归档包文件不存在或已被清理，请重新发起打包", code=RET.NOT_FOUND.code)

        # 下载前校验归档包自身 SHA256（缺哈希 fail-closed，大文件哈希计算移至工作线程）
        if not job.package_sha256:
            raise CustomException(
                msg="归档包完整性摘要缺失，已阻断下载",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )
        computed_pkg_sha256 = await asyncio.to_thread(_compute_file_sha256, pkg)
        if computed_pkg_sha256 != job.package_sha256.lower():
            raise CustomException(
                msg="归档包自身完整性校验失败，已阻断下载",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )

        await write_identity_audit(
            self.db,
            event_type="evidence_archive_download",
            source="tenant",
            operator_user_id=user_id,
            tenant_id=tenant_id,
            member_id=member_id,
            result="success",
            detail={"project_id": project_id, "job_id": job.id, "job_no": job.job_no},
        )
        await self.db.commit()
        return pkg, job.package_filename

    # ── 4. 单件原件合规下载（强制流式重算 SHA256，DoD #3）──────────────

    async def prepare_single_media_download(self, media_id: int) -> tuple[Path, str]:
        tenant_id, member_id, user_id = self._require_identity()
        media = await self.db.scalar(
            select(BizEvidenceMediaModel).where(
                BizEvidenceMediaModel.id == media_id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
        )
        if media is None:
            raise CustomException(msg="证据不存在", code=RET.NOT_FOUND.code)
        await self._require_project(tenant_id, media.project_id)
        scope = await self._resolve_scope(tenant_id, media.project_id, member_id, user_id)
        if not scope.is_full_project and scope.project_role != "SP":
            raise CustomException(msg="监理员(SA)及无出证权限角色禁止下载原件", code=RET.FORBIDDEN.code)
        if scope.project_role == "SP" and not scope.is_full_project:
            if media.category_code == NON_LIST_CATEGORY_CODE:
                if media.created_id != user_id:
                    raise CustomException(msg="无权下载该非清单影像", code=RET.FORBIDDEN.code)
            elif media.category_code not in scope.hazards:
                raise CustomException(msg="无权下载非本人负责类别证据", code=RET.FORBIDDEN.code)

        if media.status == "disposed":
            raise CustomException(
                msg="该证据已完成受控销毁，不可下载",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            )
        if media.status != "sealed":
            raise CustomException(msg="仅已固化证据允许合规原件下载", code=RET.CONFLICT.code)
        # TR-P1-01：已标 tampered 证据持续阻断合规下载并记录高危安全审计
        if media.integrity_status == "tampered":
            await write_identity_audit(
                self.db,
                event_type="evidence_tamper_alert",
                source="tenant",
                operator_user_id=user_id,
                tenant_id=tenant_id,
                member_id=member_id,
                result="tampered",
                detail={
                    "severity": "critical",
                    "stage": "single_download",
                    "reason": "pre_marked_tampered",
                    "project_id": media.project_id,
                    "media_id": media.id,
                    "media_guid": media.media_guid,
                    "expected_sha256": media.sha256,
                },
            )
            await self.db.commit()
            raise CustomException(
                msg="检测到该证据文件已标记为篡改失效状态，系统持续阻断合规下载并记录高危安全审计。",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )

        session = await self.db.scalar(
            select(BizEvidenceUploadSessionModel).where(
                BizEvidenceUploadSessionModel.id == media.upload_session_id,
                BizEvidenceUploadSessionModel.tenant_id == tenant_id,
                BizEvidenceUploadSessionModel.is_deleted.is_(False),
            )
        )
        if session is None:
            raise CustomException(msg="上传会话不存在", code=RET.CONFLICT.code)

        ensure_private_dir(SINGLE_DOWNLOAD_TEMP_ROOT)
        fd, tmp_name = tempfile.mkstemp(prefix=f"dl_{media.id}_", dir=str(SINGLE_DOWNLOAD_TEMP_ROOT))
        os.close(fd)
        tmp_path = Path(tmp_name)
        if os.name == "posix":
            os.chmod(tmp_path, 0o600)

        source = await StorageNodeService(self.auth, self.db).get_active_source_for_evidence(session.storage_node_id)
        if StorageProtocol(source.protocol) is not StorageProtocol.S3:
            tmp_path.unlink(missing_ok=True)
            raise CustomException(msg="证据存储源必须为 S3 协议")
        adapter = StorageAdapterFactory.create(StorageNodeService._build_config(source))
        if not isinstance(adapter, S3StorageAdapter):
            await adapter.close()
            tmp_path.unlink(missing_ok=True)
            raise CustomException(msg="证据存储适配器类型错误")

        try:
            computed = await adapter.download_evidence_object(media.object_key, media.version_id, str(tmp_path))
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            logger.exception(f"单件原件下载拉流失败: media_id={media.id}")
            raise CustomException(msg="读取远端证据原件失败，请稍后重试", code=RET.BAD_GATEWAY.code) from exc
        finally:
            await adapter.close()

        now = datetime.now(UTC)
        if computed != media.sha256.lower():
            tmp_path.unlink(missing_ok=True)
            await self.db.execute(
                update(BizEvidenceMediaModel)
                .where(
                    BizEvidenceMediaModel.id == media.id,
                    BizEvidenceMediaModel.tenant_id == tenant_id,
                )
                .values(integrity_status="tampered", updated_time=now, updated_id=user_id)
                .execution_options(synchronize_session=False)
            )
            await write_identity_audit(
                self.db,
                event_type="evidence_tamper_alert",
                source="tenant",
                operator_user_id=user_id,
                tenant_id=tenant_id,
                member_id=member_id,
                result="tampered",
                detail={
                    "severity": "critical",
                    "stage": "single_download",
                    "project_id": media.project_id,
                    "media_id": media.id,
                    "media_guid": media.media_guid,
                    "expected_sha256": media.sha256,
                    "computed_sha256": computed,
                },
            )
            await self.db.commit()
            raise CustomException(
                msg="检测到该证据文件完整性校验异常（哈希不一致），系统已阻断合规下载并记录高危安全审计。",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )

        try:
            await self.db.execute(
                update(BizEvidenceMediaModel)
                .where(
                    BizEvidenceMediaModel.id == media.id,
                    BizEvidenceMediaModel.tenant_id == tenant_id,
                    BizEvidenceMediaModel.integrity_status != "tampered",
                )
                .values(integrity_status="valid", updated_time=now, updated_id=user_id)
                .execution_options(synchronize_session=False)
            )
            await write_identity_audit(
                self.db,
                event_type="evidence_media_download",
                source="tenant",
                operator_user_id=user_id,
                tenant_id=tenant_id,
                member_id=member_id,
                result="success",
                detail={"project_id": media.project_id, "media_id": media.id, "media_guid": media.media_guid},
            )
            filename = media.storage_path.rsplit("/", 1)[-1] if "/" in media.storage_path else f"{media.media_guid}.bin"
            await self.db.commit()
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return tmp_path, filename

    # ── 5. 四档留存判定与期满受控销毁（DoD #4）───────────────────────────

    async def list_retention_status(self, project_id: int) -> list[MediaRetentionItemOutSchema]:
        tenant_id, member_id, user_id = self._require_identity()
        project = await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)

        rows = list(
            (
                await self.db.scalars(
                    select(BizEvidenceMediaModel)
                    .where(
                        BizEvidenceMediaModel.tenant_id == tenant_id,
                        BizEvidenceMediaModel.project_id == project_id,
                        BizEvidenceMediaModel.status.in_(("sealed", "disposed")),
                        BizEvidenceMediaModel.is_deleted.is_(False),
                    )
                    .order_by(BizEvidenceMediaModel.id.asc())
                )
            ).all()
        )
        nodes_map = await self._load_nodes_map(tenant_id, project_id)
        project_last_attested_date = await self._load_project_last_attested_date(tenant_id, project_id)
        result: list[MediaRetentionItemOutSchema] = []
        for m in rows:
            node = nodes_map.get(m.project_node_id) if m.project_node_id is not None else None
            ev = evaluate_media_retention(
                m,
                project,
                node,
                project_last_attested_date=project_last_attested_date,
            )
            result.append(
                MediaRetentionItemOutSchema(
                    media_id=m.id,
                    media_guid=m.media_guid,
                    category_code=m.category_code,
                    category_label=category_display_name(m.category_code),
                    stage_code=m.stage_code,
                    node_code=m.node_code,
                    capture_mode=m.capture_mode,
                    media_kind=m.media_kind,
                    storage_path=m.storage_path,
                    sha256=m.sha256,
                    status=m.status,
                    retention_class=ev.retention_class,
                    archive_policy=ev.archive_policy,
                    cloud_policy=ev.cloud_policy,
                    retention_years=ev.retention_years,
                    actual_completion_date=ev.actual_completion_date,
                    retain_until_date=ev.retain_until_date,
                    risk_node_permanent_floor=ev.risk_node_permanent_floor,
                    disposal_state=ev.disposal_state,
                    disposable=ev.disposable,
                    reason=ev.reason,
                )
            )
        return result

    async def execute_controlled_disposal(
        self,
        *,
        project_id: int,
        media_id: int,
        approval_no: str,
        approver_name: str,
        signed_date: date | None,
        disposal_reason: str,
        operator_password: str,
        attachment_filename: str,
        attachment_content_type: str | None,
        attachment_bytes: bytes,
        redis: Redis,
    ) -> DisposalRecordOutSchema:
        """期满受控逻辑销毁（严禁调用任何云端 Bypass 或物理删除）。"""
        # 仅限 TENANT_OWNER 或获 tenant_evidence_export 管理员（SZ/SP/SA/其他管理员一律 403）
        await require_permission(self.db, "tenant_evidence_export")
        tenant_id, member_id, user_id = self._require_identity(write=True)
        project = await self._require_project(tenant_id, project_id)

        media = await self.db.scalar(
            select(BizEvidenceMediaModel)
            .where(
                BizEvidenceMediaModel.id == media_id,
                BizEvidenceMediaModel.project_id == project_id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
            .with_for_update()
        )
        if media is None:
            raise CustomException(msg="待处置证据不存在", code=RET.NOT_FOUND.code)
        if media.status == "disposed":
            raise CustomException(
                msg="该证据已完成受控销毁，请勿重复操作",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            )
        if media.status != "sealed":
            raise CustomException(msg="仅已固化到期证据适用受控销毁审批流程", code=RET.CONFLICT.code)

        node = (
            await self.db.scalar(
                select(BizProjectNodeModel).where(
                    BizProjectNodeModel.id == media.project_node_id,
                    BizProjectNodeModel.tenant_id == tenant_id,
                )
            )
            if media.project_node_id is not None
            else None
        )
        project_last_attested_date = await self._load_project_last_attested_date(tenant_id, project_id)
        ev = evaluate_media_retention(
            media,
            project,
            node,
            project_last_attested_date=project_last_attested_date,
        )
        if ev.disposal_state == "permanent_locked":
            raise CustomException(
                msg=ev.reason,
                code=RET.FORBIDDEN.code,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            )
        if not ev.disposable or ev.actual_completion_date is None or ev.retain_until_date is None:
            raise CustomException(
                msg=ev.reason,
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            )

        clean_approval_no = (approval_no or "").strip()
        clean_approver = (approver_name or "").strip()
        clean_reason = (disposal_reason or "").strip()
        if not clean_approval_no or not clean_approver or not clean_reason:
            raise CustomException(msg="审批单号、签字人姓名与销毁原因均为必填项", code=RET.UNPROCESSABLE_ENTITY.code)

        try:
            safe_att_name, norm_content_type = validate_approval_attachment(
                attachment_filename, attachment_content_type, attachment_bytes
            )
        except ValueError as exc:
            raise CustomException(msg=str(exc), code=RET.UNPROCESSABLE_ENTITY.code) from exc

        # 操作人登录密码二次校验（复用平台账号级 5 错锁 15 分钟守卫）
        await verify_operator_password(self.db, redis, user_id=user_id, password=operator_password)

        member = await self.db.get(BizTenantMemberModel, member_id)
        user = await self.db.get(UserModel, user_id)
        operator_emp_no = member.emp_no if member else ""
        operator_name = (user.name or user.username) if user else operator_emp_no

        # 永久落盘审批单附件至私有目录（0700/0600）
        ensure_private_dir(DISPOSAL_APPROVAL_ROOT)
        att_sha256 = hashlib.sha256(attachment_bytes).hexdigest().lower()
        att_ext = Path(safe_att_name).suffix.lower()
        att_path = DISPOSAL_APPROVAL_ROOT / f"disp_{tenant_id}_{media.id}_{uuid.uuid4().hex[:8]}{att_ext}"
        with open(att_path, "wb") as fh:
            fh.write(attachment_bytes)
        if os.name == "posix":
            os.chmod(att_path, 0o600)

        now = datetime.now(UTC)
        # 记录原值并原子执行业务层受控逻辑脱敏/标记销毁；任意 DB 异常立即清理已落盘附件防孤儿文件
        orig_sha256 = media.sha256
        orig_storage_path = media.storage_path
        try:
            res = await self.db.execute(
                update(BizEvidenceMediaModel)
                .where(
                    BizEvidenceMediaModel.id == media.id,
                    BizEvidenceMediaModel.tenant_id == tenant_id,
                    BizEvidenceMediaModel.status == "sealed",
                )
                .values(
                    status="disposed",
                    site_location_desc=None,
                    supplement_note=None,
                    gps=None,
                    updated_time=now,
                    updated_id=user_id,
                )
                .execution_options(synchronize_session=False)
            )
            if res.rowcount != 1:
                raise CustomException(msg="证据状态已被并发变更，请刷新后重试", code=RET.CONFLICT.code)

            record = BizEvidenceDisposalRecordModel(
                tenant_id=tenant_id,
                project_id=project.id,
                media_id=media.id,
                media_guid=media.media_guid,
                original_sha256=orig_sha256,
                original_storage_path=orig_storage_path,
                retention_class=ev.retention_class,
                actual_completion_date=ev.actual_completion_date,
                retention_expires_at=ev.retain_until_date,
                approval_no=clean_approval_no,
                approver_name=clean_approver,
                signed_date=signed_date,
                disposal_reason=clean_reason,
                attachment_filename=safe_att_name,
                attachment_content_type=norm_content_type,
                attachment_size=len(attachment_bytes),
                attachment_sha256=att_sha256,
                attachment_storage_path=str(att_path),
                operator_user_id=user_id,
                operator_emp_no=operator_emp_no,
                operator_name=operator_name,
                disposed_at=now,
                cloud_lock_handoff_status="pending_t0028",
                created_id=user_id,
                updated_id=user_id,
            )
            self.db.add(record)
            await self.db.flush()
            await write_identity_audit(
                self.db,
                event_type="evidence_controlled_disposal",
                source="tenant",
                operator_user_id=user_id,
                tenant_id=tenant_id,
                member_id=member_id,
                result="success",
                reason=clean_reason,
                detail={
                    "project_id": project.id,
                    "media_id": media.id,
                    "media_guid": media.media_guid,
                    "original_sha256": orig_sha256,
                    "approval_no": clean_approval_no,
                    "approver_name": clean_approver,
                    "attachment_sha256": att_sha256,
                    "cloud_lock_handoff_status": "pending_t0028",
                },
            )
            out = self._to_disposal_out(record)
            await self.db.commit()
            return out
        except IntegrityError as exc:
            await self.db.rollback()
            att_path.unlink(missing_ok=True)
            raise CustomException(
                msg="该证据已完成受控销毁，请勿重复操作",
                code=RET.CONFLICT.code,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            ) from exc
        except Exception:
            await self.db.rollback()
            att_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _to_disposal_out(record: BizEvidenceDisposalRecordModel) -> DisposalRecordOutSchema:
        return DisposalRecordOutSchema(
            id=record.id,
            uuid=record.uuid,
            project_id=record.project_id,
            media_id=record.media_id,
            media_guid=record.media_guid,
            original_sha256=record.original_sha256,
            original_storage_path=record.original_storage_path,
            retention_class=record.retention_class,
            actual_completion_date=record.actual_completion_date,
            retention_expires_at=record.retention_expires_at,
            approval_no=record.approval_no,
            approver_name=record.approver_name,
            signed_date=record.signed_date,
            disposal_reason=record.disposal_reason,
            attachment_filename=record.attachment_filename,
            attachment_content_type=record.attachment_content_type,
            attachment_size=record.attachment_size,
            attachment_sha256=record.attachment_sha256,
            operator_user_id=record.operator_user_id,
            operator_emp_no=record.operator_emp_no,
            operator_name=record.operator_name,
            disposed_at=record.disposed_at,
            cloud_lock_handoff_status=record.cloud_lock_handoff_status,
        )

    async def list_disposal_records(self, project_id: int) -> list[DisposalRecordOutSchema]:
        tenant_id, member_id, user_id = self._require_identity()
        await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)
        rows = list(
            (
                await self.db.scalars(
                    select(BizEvidenceDisposalRecordModel)
                    .where(
                        BizEvidenceDisposalRecordModel.tenant_id == tenant_id,
                        BizEvidenceDisposalRecordModel.project_id == project_id,
                        BizEvidenceDisposalRecordModel.is_deleted.is_(False),
                    )
                    .order_by(BizEvidenceDisposalRecordModel.id.desc())
                )
            ).all()
        )
        return [self._to_disposal_out(r) for r in rows]

    async def prepare_disposal_attachment_download(
        self, project_id: int, disposal_id: int
    ) -> tuple[Path, str, str]:
        tenant_id, member_id, user_id = self._require_identity()
        await self._require_project(tenant_id, project_id)
        scope = await self._resolve_scope(tenant_id, project_id, member_id, user_id)
        self._require_p_ten_10_read_scope(scope)
        record = await self.db.scalar(
            select(BizEvidenceDisposalRecordModel).where(
                BizEvidenceDisposalRecordModel.id == disposal_id,
                BizEvidenceDisposalRecordModel.project_id == project_id,
                BizEvidenceDisposalRecordModel.tenant_id == tenant_id,
                BizEvidenceDisposalRecordModel.is_deleted.is_(False),
            )
        )
        if record is None:
            raise CustomException(msg="销毁审批台账记录不存在", code=RET.NOT_FOUND.code)
        att_path = Path(record.attachment_storage_path).resolve()
        if not att_path.is_relative_to(DISPOSAL_APPROVAL_ROOT.resolve()):
            raise CustomException(msg="销毁审批单附件存储路径越界，已拒绝下载", code=RET.FORBIDDEN.code)
        if not att_path.is_file():
            raise CustomException(msg="销毁审批单附件文件缺失", code=RET.NOT_FOUND.code)
        await write_identity_audit(
            self.db,
            event_type="disposal_attachment_download",
            source="tenant",
            operator_user_id=user_id,
            tenant_id=tenant_id,
            member_id=member_id,
            result="success",
            detail={"project_id": project_id, "disposal_id": record.id, "approval_no": record.approval_no},
        )
        await self.db.commit()
        return att_path, record.attachment_filename, record.attachment_content_type
