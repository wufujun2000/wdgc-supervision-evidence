"""媒体证据草稿/固化与受控查阅服务（T-0032 B3-A 媒体核心）。

两阶段生命周期：
- 上传会话 ``complete`` 只完成文件校验与远端 S3 上传并绑定真实 VersionId，不设置 Legal Hold；
- 新建媒体草稿后才关联项目节点/00 场景，草稿可在提交前软删移除（绝不删除远端对象）；
- ``seal`` 是业务固化点：服务端写入 B302、状态 sealed，此后媒体记录不可修改/删除。

24 项元数据统一构造 ``evidence_contract.MediaEvidenceMeta`` 做完整反向一致性校验，
B304 逻辑路径由服务端生成，客户端不得提交 B301~B304、物理键或 VersionId。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.tenant_context import TenantRequestContext
from app.core.tenant_permission import has_any_permission
from app.modules.mp.evidence.model import BizEvidenceMediaModel, BizEvidenceUploadSessionModel
from app.modules.mp.evidence.schema import (
    EvidenceHashVerifyOutSchema,
    EvidenceMediaDraftCreateSchema,
    EvidenceMediaDraftDeleteOutSchema,
    EvidenceMediaOutSchema,
    EvidencePreviewOutSchema,
)
from app.modules.platform.member.service import write_identity_audit
from app.modules.task.storage.core.base import StorageProtocol
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.service import StorageNodeService
from app.modules.tenant.member.model import BizTenantMemberModel
from app.modules.tenant.project.model import BizProjectMemberHazardModel, BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project.schema import ProjectStatus
from app.modules.tenant.project_node.model import BizProjectNodeModel
from app.modules.tenant.project_node.schema import ProjectNodeStatus
from evidence_contract import (
    NON_LIST_CATEGORY_CODE,
    T00_NODE_CODE,
    AttachTag,
    CaptureMode,
    MediaEvidenceMeta,
    MediaKind,
    NonListScene,
    build_media_relpath,
    build_nonlist_relpath,
    build_paper_relpath,
    can_role_satisfy_duty,
)

_LOCAL_TZ = ZoneInfo("Asia/Shanghai")
CLOCK_DRIFT_LIMIT_MS = 5 * 60 * 1000
PREVIEW_URL_EXPIRE_SECONDS = 300
FILENAME_TAG_VALUES = frozenset(str(tag) for tag in AttachTag)


@dataclass(frozen=True, slots=True)
class _MediaViewScope:
    tenant_id: int
    project_id: int
    user_id: int
    member_id: int
    full: bool
    role: str | None
    hazards: frozenset[str]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _validation_message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        errors = exc.errors()
        if errors:
            return str(errors[0].get("msg", exc)).removeprefix("Value error, ")
    return str(exc)


def _signed_drift_ms(client_clock: datetime, server_now: datetime) -> int:
    delta = client_clock.astimezone(UTC) - server_now.astimezone(UTC)
    return delta.days * 86_400_000 + delta.seconds * 1000 + delta.microseconds // 1000


class EvidenceMediaService:
    """媒体草稿、seal 固化、列表详情、受控预览与即时哈希核验。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @staticmethod
    def _error(msg: str, code: RET = RET.EXCEPTION, error_code: str | None = None) -> CustomException:
        return CustomException(msg=msg, code=code.code, error_code=error_code)

    def _require_identity(self, *, write: bool) -> tuple[int, int, int]:
        context = TenantRequestContext.get()
        user_id = self.auth.user.id if self.auth and self.auth.user else None
        if context is None or context.tenant_id is None or context.member_id is None or user_id is None:
            raise self._error("仅企业内在职项目成员可访问证据", RET.FORBIDDEN)
        if write and context.read_only:
            raise self._error("当前租户上下文为只读，禁止写入证据", RET.FORBIDDEN)
        return context.tenant_id, context.member_id, user_id

    async def _require_active_member(self, tenant_id: int, member_id: int, user_id: int) -> BizTenantMemberModel:
        member = await self.db.scalar(
            select(BizTenantMemberModel).where(
                BizTenantMemberModel.id == member_id,
                BizTenantMemberModel.tenant_id == tenant_id,
                BizTenantMemberModel.user_id == user_id,
                BizTenantMemberModel.status == 0,
                BizTenantMemberModel.is_deleted.is_(False),
            )
        )
        if member is None:
            raise self._error("当前账号不是企业内在职成员，禁止访问证据", RET.FORBIDDEN)
        return member

    async def _require_project(self, tenant_id: int, project_id: int) -> BizProjectModel:
        project = await self.db.scalar(
            select(BizProjectModel).where(
                BizProjectModel.id == project_id,
                BizProjectModel.tenant_id == tenant_id,
                BizProjectModel.is_deleted.is_(False),
            )
        )
        if project is None:
            raise self._error("项目不存在或无权访问", RET.NOT_FOUND)
        return project

    @staticmethod
    def _project_write_error(project: BizProjectModel) -> CustomException:
        if project.status == ProjectStatus.PREPARING:
            msg = "当前项目处于筹备中，仅可预先配置节点，请将项目切换至在监后再提交现场证据"
        elif project.status == ProjectStatus.STOPPED:
            msg = "项目处于已停工状态，禁止写入现场证据"
        elif project.status == ProjectStatus.COMPLETED:
            msg = "项目处于已竣工状态，禁止写入现场证据"
        else:
            msg = "仅在监状态(0)项目允许提交现场证据"
        return CustomException(
            msg=msg,
            code=RET.CONFLICT.code,
            error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
        )

    async def _get_appointment(
        self, tenant_id: int, project_id: int, member_id: int
    ) -> BizProjectMemberModel | None:
        return (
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

    async def _hazard_scope(self, tenant_id: int, appointment: BizProjectMemberModel | None) -> frozenset[str]:
        if appointment is None or appointment.role_code != "SP":
            return frozenset()
        rows = (
            await self.db.execute(
                select(BizProjectMemberHazardModel.hazard_code).where(
                    BizProjectMemberHazardModel.tenant_id == tenant_id,
                    BizProjectMemberHazardModel.project_member_id == appointment.id,
                    BizProjectMemberHazardModel.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        return frozenset(str(code) for code in rows)

    async def _view_scope(self, tenant_id: int, project_id: int, member_id: int, user_id: int) -> _MediaViewScope:
        appointment = await self._get_appointment(tenant_id, project_id, member_id)
        hazards = await self._hazard_scope(tenant_id, appointment)
        full = await has_any_permission(self.db, {"project_manage", "tenant_evidence_export"})
        role = appointment.role_code if appointment is not None else None
        if not full:
            if appointment is None:
                raise self._error("仅本项目在任监理成员或获权管理角色可查阅证据", RET.FORBIDDEN)
            if role == "SZ":
                full = True
            elif role not in {"SP", "SA"}:
                raise self._error("当前项目角色无权查阅证据", RET.FORBIDDEN)
        return _MediaViewScope(
            tenant_id=tenant_id,
            project_id=project_id,
            user_id=user_id,
            member_id=member_id,
            full=full,
            role=role,
            hazards=hazards,
        )

    @staticmethod
    def _scope_sql_condition(scope: _MediaViewScope):
        if scope.full:
            return None
        nonlist = BizEvidenceMediaModel.category_code == NON_LIST_CATEGORY_CODE
        if scope.role == "SP":
            return or_(
                and_(~nonlist, BizEvidenceMediaModel.category_code.in_(sorted(scope.hazards))),
                and_(nonlist, BizEvidenceMediaModel.created_id == scope.user_id),
            )
        if scope.role == "SA":
            return and_(
                BizEvidenceMediaModel.created_id == scope.user_id,
                or_(
                    ~nonlist,
                    BizEvidenceMediaModel.nonlist_scene == NonListScene.CROSS_CATEGORY_DRILL.value,
                ),
            )
        return BizEvidenceMediaModel.id < 0

    @staticmethod
    def _media_visible(scope: _MediaViewScope, media: BizEvidenceMediaModel) -> bool:
        if scope.full:
            return True
        is_nonlist = media.category_code == NON_LIST_CATEGORY_CODE
        if scope.role == "SP":
            if is_nonlist:
                return media.created_id == scope.user_id
            return media.category_code in scope.hazards
        if scope.role == "SA":
            if media.created_id != scope.user_id:
                return False
            if is_nonlist:
                return media.nonlist_scene == NonListScene.CROSS_CATEGORY_DRILL.value
            return True
        return False

    async def _load_media(self, tenant_id: int, media_id: int) -> BizEvidenceMediaModel:
        media = await self.db.scalar(
            select(BizEvidenceMediaModel).where(
                BizEvidenceMediaModel.id == media_id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
        )
        if media is None:
            raise self._error("证据不存在", RET.NOT_FOUND)
        return media

    async def _load_visible_media(self, media_id: int, *, write: bool = False) -> BizEvidenceMediaModel:
        tenant_id, member_id, user_id = self._require_identity(write=write)
        await self._require_active_member(tenant_id, member_id, user_id)
        media = await self._load_media(tenant_id, media_id)
        await self._require_project(tenant_id, media.project_id)
        scope = await self._view_scope(tenant_id, media.project_id, member_id, user_id)
        if not self._media_visible(scope, media):
            raise self._error("无权查阅该证据", RET.FORBIDDEN)
        return media

    async def _audit(
        self,
        *,
        event_type: str,
        tenant_id: int,
        member_id: int,
        user_id: int,
        result: str = "success",
        detail: dict,
    ) -> None:
        await write_identity_audit(
            self.db,
            event_type=event_type,
            source="tenant",
            operator_user_id=user_id,
            tenant_id=tenant_id,
            member_id=member_id,
            result=result,
            detail=detail,
        )

    @staticmethod
    def _enforce_node_media_gate(actor_role: str, node: BizProjectNodeModel, user_id: int) -> None:
        if node.node_status not in (
            ProjectNodeStatus.PENDING.value,
            ProjectNodeStatus.PENDING_RECTIFY.value,
        ):
            raise CustomException(
                msg="项目节点已闭环，禁止追加或固化现场证据",
                code=RET.CONFLICT.code,
            )
        if (
            node.node_status == ProjectNodeStatus.PENDING_RECTIFY.value
            and actor_role == "SA"
            and node.submitted_by_user_id != user_id
        ):
            raise CustomException(
                msg="仅原留证人、对应危大类别专业监理工程师或本项目总监可提交待整改复查节点媒体证据",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )

    @staticmethod
    def _enforce_node_role(actor_role: str, hazards: frozenset[str], node: BizProjectNodeModel) -> None:
        if not node.min_duty_role:
            raise CustomException(
                msg=f"节点 {node.node_code} 尚未标注最低履职角色(min_duty_role)，禁止提交现场证据",
                code=RET.CONFLICT.code,
                error_code=error_codes.NODE_DUTY_ROLE_UNLABELED,
            )
        if not can_role_satisfy_duty(actor_role, node.min_duty_role):
            raise CustomException(
                msg=f"当前角色({actor_role})不满足节点最低履职门槛({node.min_duty_role})",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )
        if actor_role == "SP" and node.category_code not in hazards:
            raise CustomException(
                msg=f"专监(SP)仅可操作本人负责危大类，无权操作类别 {node.category_code}",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )

    @staticmethod
    def _enforce_nonlist_role(actor_role: str, scene: str | None) -> None:
        if actor_role not in {"SZ", "SP", "SA"}:
            raise CustomException(msg="当前项目角色无权发起 00 非清单影像采集", code=RET.FORBIDDEN.code)
        if scene != NonListScene.CROSS_CATEGORY_DRILL.value and actor_role == "SA":
            raise CustomException(
                msg="综合督查与事故调查取证仅限本项目在任总监(SZ)或专监(SP)发起",
                code=RET.FORBIDDEN.code,
            )

    @staticmethod
    def _resolve_media_kind_and_ext(media_kind: MediaKind, ext: str) -> None:
        if media_kind is MediaKind.VIDEO:
            if ext != ".mp4":
                raise CustomException(msg="视频介质(B006=video)仅支持 .mp4 上传文件")
        elif media_kind is MediaKind.PHOTO:
            if ext not in {".jpg", ".jpeg"}:
                raise CustomException(msg="照片介质(B006=photo)仅支持 .jpg/.jpeg 上传文件")
        elif media_kind is MediaKind.PAPER:
            if ext not in {".jpg", ".jpeg", ".pdf"}:
                raise CustomException(msg="纸质介质(B006=paper)仅支持 .jpg/.jpeg/.pdf 上传文件")
        else:
            raise CustomException(msg="不支持的介质类型")

    @staticmethod
    def _resolve_tag(
        *,
        kind: MediaKind,
        original_filename: str,
        metadata_tag: AttachTag | None,
        rectify_flag: str | None,
        node: BizProjectNodeModel | None,
        scene: NonListScene | None,
    ) -> AttachTag | None:
        file_tag: AttachTag | None = None
        if kind in (MediaKind.PHOTO, MediaKind.VIDEO):
            stem = original_filename.rsplit(".", 1)[0] if "." in original_filename else original_filename
            suffix = stem.rsplit("_", 1)[-1] if "_" in stem else ""
            if suffix in FILENAME_TAG_VALUES:
                file_tag = AttachTag(suffix)
        rectify_tag = AttachTag(rectify_flag) if rectify_flag else None
        if rectify_tag is not None and metadata_tag is not None and rectify_tag != metadata_tag:
            raise CustomException(msg="B105 整改标识与 attach_tag 不一致")
        if file_tag is not None:
            if metadata_tag is None and rectify_tag is None:
                raise CustomException(msg="文件名带附加标识但 B105/attach_tag 为空，标识不一致")
            if metadata_tag is not None and metadata_tag != file_tag:
                raise CustomException(msg="文件名附加标识与 attach_tag 不一致")
            if rectify_tag is not None and rectify_tag != file_tag:
                raise CustomException(msg="文件名附加标识与 B105 不一致")
        resolved = metadata_tag or rectify_tag
        if resolved is None and node is None:
            if scene is NonListScene.CROSS_CATEGORY_DRILL:
                resolved = AttachTag.EMERGENCY
            elif scene is NonListScene.GENERAL_INSPECTION:
                resolved = AttachTag.INSPECTION
        if resolved is not None and file_tag is not None and resolved != file_tag:
            raise CustomException(msg="服务端附加标识与上传文件名标识不一致")
        return resolved

    @staticmethod
    def _build_storage_path(
        *,
        kind: MediaKind,
        project_code: str,
        node: BizProjectNodeModel | None,
        scene: NonListScene | None,
        stage_code: str,
        capture_mode: CaptureMode,
        shot_at: datetime,
        tag: AttachTag | None,
        related_doc_nos: str,
        ext: str,
        seq: int | None,
    ):
        doc_no: str | None = None
        if kind is MediaKind.PAPER:
            if not related_doc_nos or "," in related_doc_nos:
                raise CustomException(msg="纸质单据(B006=paper)必须且只能填写一个关联单据编号(B009)")
            doc_no = related_doc_nos
        paper_ext = "pdf" if ext == ".pdf" else None
        if node is None:
            assert scene is not None
            return build_nonlist_relpath(
                project_code=project_code,
                scene=scene,
                stage_code=stage_code,
                shot_at=shot_at,
                media=kind,
                tag=tag,
                doc_no=doc_no,
                seq=seq,
                ext=paper_ext if kind is MediaKind.PAPER else None,
            )
        if kind is MediaKind.PAPER:
            return build_paper_relpath(
                project_code=project_code,
                category_code=node.category_code,
                stage_code=node.stage_code,
                node_code=node.node_code,
                doc_no=doc_no or "",
                day=shot_at,
                ext=paper_ext,
                seq=seq,
            )
        return build_media_relpath(
            project_code=project_code,
            category_code=node.category_code,
            stage_code=node.stage_code,
            node_code=node.node_code,
            capture_mode=capture_mode,
            shot_at=shot_at,
            media=kind,
            tag=tag,
            seq=seq,
        )

    async def create_draft(self, data: EvidenceMediaDraftCreateSchema) -> EvidenceMediaOutSchema:
        tenant_id, member_id, user_id = self._require_identity(write=True)
        member = await self._require_active_member(tenant_id, member_id, user_id)
        session = await self.db.scalar(
            select(BizEvidenceUploadSessionModel).where(
                BizEvidenceUploadSessionModel.uuid == data.session_id,
                BizEvidenceUploadSessionModel.tenant_id == tenant_id,
                BizEvidenceUploadSessionModel.created_id == user_id,
                BizEvidenceUploadSessionModel.is_deleted.is_(False),
            )
        )
        if session is None:
            raise self._error("证据上传会话不存在", RET.NOT_FOUND)
        if session.status != "done" or not session.remote_key or not session.remote_version_id:
            raise self._error("证据上传会话尚未完成远端固化，不能创建媒体草稿", RET.CONFLICT)
        project = await self._require_project(tenant_id, session.project_id)
        appointment = await self._get_appointment(tenant_id, project.id, member_id)
        if appointment is None:
            raise self._error("仅本项目在任监理成员可提交现场证据", RET.FORBIDDEN)
        if project.status != ProjectStatus.IN_SUPERVISION:
            raise self._project_write_error(project)

        hazards = await self._hazard_scope(tenant_id, appointment)
        node: BizProjectNodeModel | None = None
        scene: NonListScene | None = data.nonlist_scene
        if data.project_node_id is not None:
            node = await self.db.scalar(
                select(BizProjectNodeModel).where(
                    BizProjectNodeModel.id == data.project_node_id,
                    BizProjectNodeModel.project_id == project.id,
                    BizProjectNodeModel.tenant_id == tenant_id,
                    BizProjectNodeModel.is_deleted.is_(False),
                )
            )
            if node is None:
                raise self._error("项目节点不存在或不属于当前项目", RET.NOT_FOUND)
            self._enforce_node_media_gate(appointment.role_code, node, user_id)
            self._enforce_node_role(appointment.role_code, hazards, node)
            category_code = node.category_code
            stage_code = node.stage_code
            node_code = node.node_code
            capture_mode = CaptureMode(node.capture_mode)
            min_duty_role = node.min_duty_role
            is_accident = False
        else:
            assert scene is not None
            self._enforce_nonlist_role(appointment.role_code, scene.value)
            category_code = NON_LIST_CATEGORY_CODE
            stage_code = data.stage_code or ""
            node_code = T00_NODE_CODE
            capture_mode = (
                CaptureMode.VIDEO_PLUS_PHOTO if data.media_kind is MediaKind.VIDEO else CaptureMode.PHOTO_ONLY
            )
            min_duty_role = None
            is_accident = scene is NonListScene.ACCIDENT_FORENSIC

        ext = session.normalized_ext.lower()
        self._resolve_media_kind_and_ext(data.media_kind, ext)
        resolved_tag = self._resolve_tag(
            kind=data.media_kind,
            original_filename=session.filename,
            metadata_tag=data.attach_tag,
            rectify_flag=data.rectify_flag,
            node=node,
            scene=scene if node is None else None,
        )
        try:
            b304 = self._build_storage_path(
                kind=data.media_kind,
                project_code=project.project_code,
                node=node,
                scene=scene if node is None else None,
                stage_code=stage_code,
                capture_mode=capture_mode,
                shot_at=data.shot_at,
                tag=resolved_tag,
                related_doc_nos=data.related_doc_nos,
                ext=ext,
                seq=data.seq,
            )
        except (ValueError, TypeError) as exc:
            raise self._error(f"证据归档路径校验失败: {exc}") from exc

        server_now = datetime.now(UTC)
        drift_ms = _signed_drift_ms(data.client_clock, server_now)
        if abs(drift_ms) > CLOCK_DRIFT_LIMIT_MS:
            client_day = data.client_clock.astimezone(_LOCAL_TZ).date()
            server_day = server_now.astimezone(_LOCAL_TZ).date()
            if client_day != server_day:
                # 跨日只是额外强制校准；超 5 分钟异常仍须先持久化审计，不能因拒绝而丢失本次记录。
                await self._audit(
                    event_type="evidence_clock_drift",
                    tenant_id=tenant_id,
                    member_id=member_id,
                    user_id=user_id,
                    result="blocked",
                    detail={
                        "project_id": project.id,
                        "session_id": session.uuid,
                        "client_clock_drift_ms": drift_ms,
                        "reason": "cross_day",
                        "severity": "warning",
                    },
                )
                await self.db.commit()
                raise self._error("客户端时钟与服务端偏差超过5分钟且跨日，请校准时间后重新提交", RET.CONFLICT)

        try:
            meta = MediaEvidenceMeta(
                project_code=project.project_code,
                category_code=category_code,
                stage_code=stage_code,
                node_code=node_code,
                capture_mode=capture_mode,
                media_kind=data.media_kind,
                shot_at=data.shot_at,
                shooter_emp_no=member.emp_no,
                related_doc_nos=data.related_doc_nos,
                core_risk_brief=data.core_risk_brief,
                media_guid=data.media_guid,
                gps=data.gps,
                bim_component_code=data.bim_component_code,
                site_location_desc=data.site_location_desc,
                supplement_note=data.supplement_note,
                rectify_flag=data.rectify_flag,
                supervision_inspect_no=data.supervision_inspect_no,
                ai_risk_labels=None,
                ai_confidence=None,
                ai_snapshot_ref=None,
                sha256=session.sha256,
                attested_at=server_now,
                uploader_emp_no=member.emp_no,
                storage_path=str(b304),
                attach_tag=resolved_tag,
                is_accident=is_accident,
                nonlist_scene=scene if node is None else None,
                min_duty_role=min_duty_role,
            )
            meta.compute_retention()
        except (ValidationError, ValueError, TypeError) as exc:
            raise self._error(f"证据元数据契约校验失败: {_validation_message(exc)}") from exc
        if meta.storage_path != str(b304):
            raise self._error("B304 逻辑归档路径反向校验不一致", RET.CONFLICT)

        media_guid = str(meta.media_guid)
        existing_by_session = await self.db.scalar(
            select(BizEvidenceMediaModel).where(
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.upload_session_id == session.id,
            )
        )
        if existing_by_session is not None:
            if (
                existing_by_session.media_guid == media_guid
                and existing_by_session.created_id == user_id
                and not existing_by_session.is_deleted
            ):
                return EvidenceMediaOutSchema.model_validate(existing_by_session)
            raise self._error("该上传会话已关联其他媒体记录", RET.CONFLICT)

        existing_by_guid = await self.db.scalar(
            select(BizEvidenceMediaModel).where(
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.media_guid == media_guid,
            )
        )
        if existing_by_guid is not None:
            if (
                existing_by_guid.upload_session_id == session.id
                and existing_by_guid.created_id == user_id
                and not existing_by_guid.is_deleted
            ):
                return EvidenceMediaOutSchema.model_validate(existing_by_guid)
            raise self._error("影像全局 GUID 已被使用", RET.CONFLICT)

        media = BizEvidenceMediaModel(
            tenant_id=tenant_id,
            project_id=project.id,
            project_node_id=node.id if node is not None else None,
            upload_session_id=session.id,
            object_key=session.remote_key,
            version_id=session.remote_version_id,
            client_clock_drift_ms=drift_ms,
            chain_tx_hash=None,
            status="draft",
            integrity_status="unchecked",
            lock_status="pending",
            project_code=meta.project_code,
            category_code=meta.category_code,
            stage_code=meta.stage_code,
            node_code=meta.node_code,
            capture_mode=meta.capture_mode.value,
            media_kind=meta.media_kind.value,
            shot_at=meta.shot_at,
            shooter_emp_no=meta.shooter_emp_no,
            related_doc_nos=meta.related_doc_nos,
            core_risk_brief=meta.core_risk_brief,
            media_guid=media_guid,
            gps=meta.gps,
            bim_component_code=meta.bim_component_code,
            site_location_desc=meta.site_location_desc,
            supplement_note=meta.supplement_note,
            rectify_flag=meta.rectify_flag,
            supervision_inspect_no=meta.supervision_inspect_no,
            ai_risk_labels=meta.ai_risk_labels,
            ai_confidence=meta.ai_confidence,
            ai_snapshot_ref=meta.ai_snapshot_ref,
            sha256=meta.sha256,
            attested_at=None,
            uploader_emp_no=meta.uploader_emp_no,
            storage_path=meta.storage_path,
            nonlist_scene=meta.nonlist_scene.value if meta.nonlist_scene is not None else None,
            attach_tag=meta.attach_tag.value if meta.attach_tag is not None else None,
            is_accident=bool(meta.is_accident),
            min_duty_role=meta.min_duty_role.value if meta.min_duty_role is not None else None,
            created_id=user_id,
            updated_id=user_id,
        )
        try:
            self.db.add(media)
            await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise self._error("影像GUID、上传会话或对象键已被占用", RET.CONFLICT) from exc

        if abs(drift_ms) > CLOCK_DRIFT_LIMIT_MS:
            await self._audit(
                event_type="evidence_clock_drift",
                tenant_id=tenant_id,
                member_id=member_id,
                user_id=user_id,
                result="warning",
                detail={
                    "project_id": project.id,
                    "media_id": media.id,
                    "client_clock_drift_ms": drift_ms,
                    "severity": "warning",
                },
            )
        out = EvidenceMediaOutSchema.model_validate(media)
        await self.db.commit()
        return out

    async def list_media(self, project_id: int) -> list[EvidenceMediaOutSchema]:
        tenant_id, member_id, user_id = self._require_identity(write=False)
        await self._require_active_member(tenant_id, member_id, user_id)
        await self._require_project(tenant_id, project_id)
        scope = await self._view_scope(tenant_id, project_id, member_id, user_id)
        stmt = select(BizEvidenceMediaModel).where(
            BizEvidenceMediaModel.tenant_id == tenant_id,
            BizEvidenceMediaModel.project_id == project_id,
            BizEvidenceMediaModel.is_deleted.is_(False),
        )
        condition = self._scope_sql_condition(scope)
        if condition is not None:
            stmt = stmt.where(condition)
        rows = list((await self.db.scalars(stmt.order_by(BizEvidenceMediaModel.id.asc()))).all())
        return [EvidenceMediaOutSchema.model_validate(row) for row in rows]

    async def get_media(self, media_id: int) -> EvidenceMediaOutSchema:
        media = await self._load_visible_media(media_id)
        return EvidenceMediaOutSchema.model_validate(media)

    async def seal_media(self, media_id: int) -> EvidenceMediaOutSchema:
        tenant_id, member_id, user_id = self._require_identity(write=True)
        await self._require_active_member(tenant_id, member_id, user_id)
        media = await self.db.scalar(
            select(BizEvidenceMediaModel)
            .where(
                BizEvidenceMediaModel.id == media_id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
            .with_for_update()
        )
        if media is None:
            raise self._error("证据不存在", RET.NOT_FOUND)
        project = await self._require_project(tenant_id, media.project_id)
        appointment = await self._get_appointment(tenant_id, project.id, member_id)
        if appointment is None:
            raise self._error("仅本项目在任监理成员可固化证据", RET.FORBIDDEN)
        hazards = await self._hazard_scope(tenant_id, appointment)
        if media.project_node_id is None:
            self._enforce_nonlist_role(appointment.role_code, media.nonlist_scene)
        else:
            node = await self.db.scalar(
                select(BizProjectNodeModel).where(
                    BizProjectNodeModel.id == media.project_node_id,
                    BizProjectNodeModel.project_id == media.project_id,
                    BizProjectNodeModel.tenant_id == tenant_id,
                    BizProjectNodeModel.is_deleted.is_(False),
                )
            )
            if node is None:
                raise self._error("关联项目节点不存在或已作废", RET.CONFLICT)
            self._enforce_node_media_gate(appointment.role_code, node, user_id)
            self._enforce_node_role(appointment.role_code, hazards, node)
        if media.created_id != user_id:
            raise self._error("仅媒体草稿创建人可执行提交固化", RET.FORBIDDEN)
        if project.status != ProjectStatus.IN_SUPERVISION:
            raise self._project_write_error(project)
        if media.status == "sealed":
            return EvidenceMediaOutSchema.model_validate(media)
        if media.integrity_status == "tampered":
            raise self._error(
                "检测到该证据文件完整性校验异常（哈希不一致），系统已阻断提交固化，请联系技术支持核查原始存储。",
                RET.CONFLICT,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )
        if media.status != "draft":
            raise self._error("当前证据状态不可执行固化", RET.CONFLICT)
        if not media.object_key or not media.version_id:
            raise self._error("证据物理对象映射不完整，禁止固化", RET.CONFLICT)

        actual_attested = datetime.now(UTC)
        try:
            meta = MediaEvidenceMeta(
                project_code=media.project_code,
                category_code=media.category_code,
                stage_code=media.stage_code,
                node_code=media.node_code,
                capture_mode=CaptureMode(media.capture_mode),
                media_kind=MediaKind(media.media_kind),
                shot_at=_as_utc(media.shot_at),
                shooter_emp_no=media.shooter_emp_no,
                related_doc_nos=media.related_doc_nos,
                core_risk_brief=media.core_risk_brief,
                media_guid=media.media_guid,
                gps=media.gps,
                bim_component_code=media.bim_component_code,
                site_location_desc=media.site_location_desc,
                supplement_note=media.supplement_note,
                rectify_flag=media.rectify_flag,
                supervision_inspect_no=media.supervision_inspect_no,
                ai_risk_labels=media.ai_risk_labels,
                ai_confidence=media.ai_confidence,
                ai_snapshot_ref=media.ai_snapshot_ref,
                sha256=media.sha256,
                attested_at=actual_attested,
                uploader_emp_no=media.uploader_emp_no,
                storage_path=media.storage_path,
                attach_tag=AttachTag(media.attach_tag) if media.attach_tag else None,
                is_accident=media.is_accident,
                nonlist_scene=NonListScene(media.nonlist_scene) if media.nonlist_scene else None,
                min_duty_role=media.min_duty_role,
            )
            meta.compute_retention()
        except (ValidationError, ValueError, TypeError) as exc:
            raise self._error(f"证据固化复核失败: {_validation_message(exc)}", RET.CONFLICT) from exc
        if (
            meta.storage_path != media.storage_path
            or meta.sha256 != media.sha256
            or str(meta.media_guid) != media.media_guid
        ):
            raise self._error("证据固化复核不一致，禁止固化", RET.CONFLICT)

        sealed_at = meta.attested_at
        result = await self.db.execute(
            update(BizEvidenceMediaModel)
            .where(
                BizEvidenceMediaModel.id == media.id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.project_id == media.project_id,
                BizEvidenceMediaModel.status == "draft",
                BizEvidenceMediaModel.is_deleted.is_(False),
                BizEvidenceMediaModel.attested_at.is_(None),
            )
            .values(
                status="sealed",
                attested_at=sealed_at,
                updated_time=sealed_at,
                updated_id=user_id,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await self.db.rollback()
            raise self._error("证据状态已被并发变更，请刷新后重试", RET.CONFLICT)
        await self.db.refresh(media)
        out = EvidenceMediaOutSchema.model_validate(media)
        await self.db.commit()
        return out

    async def delete_draft(self, media_id: int) -> EvidenceMediaDraftDeleteOutSchema:
        tenant_id, member_id, user_id = self._require_identity(write=True)
        await self._require_active_member(tenant_id, member_id, user_id)
        media = await self.db.scalar(
            select(BizEvidenceMediaModel)
            .where(
                BizEvidenceMediaModel.id == media_id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
            .with_for_update()
        )
        if media is None:
            raise self._error("证据草稿不存在", RET.NOT_FOUND)
        await self._require_project(tenant_id, media.project_id)
        appointment = await self._get_appointment(tenant_id, media.project_id, member_id)
        if appointment is None:
            raise self._error("仅本项目在任监理成员可移除证据草稿", RET.FORBIDDEN)
        if media.created_id != user_id and appointment.role_code != "SZ":
            raise self._error("仅草稿创建人或本项目总监可移除草稿", RET.FORBIDDEN)
        if media.status == "sealed":
            raise self._error("已固化的证据受防篡改保护，任何角色均不可修改或删除", RET.CONFLICT)
        if media.status != "draft":
            raise self._error("当前证据状态不可移除", RET.CONFLICT)
        now = datetime.now(UTC)
        result = await self.db.execute(
            update(BizEvidenceMediaModel)
            .where(
                BizEvidenceMediaModel.id == media.id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.project_id == media.project_id,
                BizEvidenceMediaModel.status == "draft",
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
            .values(
                is_deleted=True,
                deleted_time=now,
                deleted_id=user_id,
                updated_time=now,
                updated_id=user_id,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await self.db.rollback()
            raise self._error("证据状态已被并发变更，请刷新后重试", RET.CONFLICT)
        out = EvidenceMediaDraftDeleteOutSchema(id=media.id, deleted=True)
        await self.db.commit()
        return out

    async def _open_evidence_adapter(self, media: BizEvidenceMediaModel) -> S3StorageAdapter:
        session = await self.db.scalar(
            select(BizEvidenceUploadSessionModel).where(
                BizEvidenceUploadSessionModel.id == media.upload_session_id,
                BizEvidenceUploadSessionModel.tenant_id == media.tenant_id,
                BizEvidenceUploadSessionModel.project_id == media.project_id,
                BizEvidenceUploadSessionModel.is_deleted.is_(False),
            )
        )
        if session is None:
            raise self._error("证据上传会话不存在", RET.CONFLICT)
        source = await StorageNodeService(self.auth, self.db).get_active_source_for_evidence(
            session.storage_node_id
        )
        if StorageProtocol(source.protocol) is not StorageProtocol.S3:
            raise self._error("证据存储源必须为 S3 协议")
        config = StorageNodeService._build_config(source)
        adapter = StorageAdapterFactory.create(config)
        if not isinstance(adapter, S3StorageAdapter):
            await adapter.close()
            raise self._error("证据存储适配器类型错误")
        return adapter

    async def preview_media(self, media_id: int) -> EvidencePreviewOutSchema:
        media = await self._load_visible_media(media_id)
        tenant_id = media.tenant_id
        context = TenantRequestContext.get()
        member_id = context.member_id if context is not None else 0
        user_id = self.auth.user.id or 0
        if media.status == "disposed":
            raise self._error(
                "该证据已按到期销毁审批单完成受控销毁，不可预览。",
                RET.CONFLICT,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            )
        if media.integrity_status == "tampered":
            await self._audit(
                event_type="evidence_preview",
                tenant_id=tenant_id,
                member_id=member_id,
                user_id=user_id,
                result="tampered",
                detail={
                    "media_id": media.id,
                    "project_id": media.project_id,
                    "result": "blocked_tampered",
                    "integrity_status": "tampered",
                    "severity": "high",
                },
            )
            await self.db.commit()
            raise self._error(
                "检测到该证据文件完整性校验异常（哈希不一致），系统已阻断用于合规出证并记录安全审计，请联系技术支持核查原始存储。",
                RET.CONFLICT,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )
        adapter = await self._open_evidence_adapter(media)
        try:
            url = await adapter.get_evidence_url(
                media.object_key, media.version_id, PREVIEW_URL_EXPIRE_SECONDS
            )
        except CustomException:
            raise
        except Exception as exc:
            logger.exception(f"证据预览地址生成失败: media_id={media.id}")
            raise self._error("生成证据预览地址失败，请稍后重试", RET.BAD_GATEWAY) from exc
        finally:
            await adapter.close()
        if not url:
            raise self._error("生成证据预览地址失败，请稍后重试", RET.BAD_GATEWAY)
        await self._audit(
            event_type="evidence_preview",
            tenant_id=tenant_id,
            member_id=member_id,
            user_id=user_id,
            result="success",
            detail={
                "media_id": media.id,
                "project_id": media.project_id,
                "result": "success",
                "integrity_status": media.integrity_status,
                "expires_in": PREVIEW_URL_EXPIRE_SECONDS,
            },
        )
        await self.db.commit()
        return EvidencePreviewOutSchema(url=url, expires_in=PREVIEW_URL_EXPIRE_SECONDS)

    async def verify_media_hash(self, media_id: int) -> EvidenceHashVerifyOutSchema:
        media = await self._load_visible_media(media_id)
        if media.status == "disposed":
            raise self._error(
                "该证据已按到期销毁审批单完成受控销毁，不可再执行哈希核验。",
                RET.CONFLICT,
                error_code=error_codes.EVIDENCE_DISPOSAL_FORBIDDEN,
            )
        tenant_id = media.tenant_id
        context = TenantRequestContext.get()
        member_id = context.member_id if context is not None else 0
        user_id = self.auth.user.id or 0
        media_record_id = media.id
        media_project_id = media.project_id
        expected_sha256 = media.sha256
        adapter = await self._open_evidence_adapter(media)
        try:
            computed = await adapter.hash_evidence_object(media.object_key, media.version_id)
        except CustomException:
            raise
        except Exception as exc:
            logger.exception(f"证据流式哈希核验失败: media_id={media_record_id}")
            raise self._error("证据哈希核验远端读取失败，请稍后重试", RET.BAD_GATEWAY) from exc
        finally:
            await adapter.close()

        computed = str(computed).lower()
        now = datetime.now(UTC)
        if computed != expected_sha256:
            await self.db.execute(
                update(BizEvidenceMediaModel)
                .where(
                    BizEvidenceMediaModel.id == media_record_id,
                    BizEvidenceMediaModel.tenant_id == tenant_id,
                    BizEvidenceMediaModel.project_id == media_project_id,
                    BizEvidenceMediaModel.is_deleted.is_(False),
                )
                .values(integrity_status="tampered", updated_time=now, updated_id=user_id)
                .execution_options(synchronize_session=False)
            )
            await self._audit(
                event_type="evidence_hash_verify",
                tenant_id=tenant_id,
                member_id=member_id,
                user_id=user_id,
                result="tampered",
                detail={
                    "media_id": media_record_id,
                    "project_id": media_project_id,
                    "integrity_status": "tampered",
                    "expected_sha256": expected_sha256,
                    "computed_sha256": computed,
                    "severity": "high",
                },
            )
            # EX-15：状态与最高级别安全审计必须先提交，不能因随后抛错回滚丢失。
            await self.db.commit()
            raise self._error(
                "检测到该证据文件完整性校验异常（哈希不一致），系统已阻断用于合规出证并记录安全审计，请联系技术支持核查原始存储。",
                RET.CONFLICT,
                error_code=error_codes.EVIDENCE_INTEGRITY_MISMATCH,
            )

        await self.db.execute(
            update(BizEvidenceMediaModel)
            .where(
                BizEvidenceMediaModel.id == media_record_id,
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.project_id == media_project_id,
                BizEvidenceMediaModel.is_deleted.is_(False),
            )
            .values(integrity_status="valid", updated_time=now, updated_id=user_id)
            .execution_options(synchronize_session=False)
        )
        await self._audit(
            event_type="evidence_hash_verify",
            tenant_id=tenant_id,
            member_id=member_id,
            user_id=user_id,
            result="valid",
            detail={
                "media_id": media_record_id,
                "project_id": media_project_id,
                "integrity_status": "valid",
                "expected_sha256": expected_sha256,
                "computed_sha256": computed,
            },
        )
        out = EvidenceHashVerifyOutSchema(
            media_id=media_record_id,
            integrity_status="valid",
            sha256=expected_sha256,
            verified=True,
        )
        await self.db.commit()
        return out
