"""项目实际节点台账与总监审查批注服务（DEC-005 / D-02）。

业务规则：
1. 项目现场 SZ/SP/SA 从项目锁定基线版本标准节点或本租户启用扩展选加节点（按 site_part 可多次添加）；
   未手标 min_duty_role 的节点拒绝实例化（409 NODE_DUTY_ROLE_UNLABELED）。
2. 添加与履职提交（闭合/整改销项）双重校验：
   - 履职门槛向下兼容：can_role_satisfy_duty(actor_role, min_duty_role)（SZ >= SP >= SA）；
   - SP 额外限制为仅限本人绑定危大类；SA 仅限 min_duty_role == 'SA' 节点；
   - 不满足一律 403 NODE_DUTY_ROLE_FORBIDDEN。
3. 极简四态流转：pending -> closed_normal | pending_rectify -> closed_rectified（无审批打回流）。
4. 项目状态门禁：选加节点允许在筹备中(2)/在监(0)执行、禁在已停工(1)/已竣工(3)执行；
   履职提交/整改销项仅允许在在监(0)项目执行；总监(SZ)追加审查批注在已停工(1)/已竣工(3)仍允许，且绝不改节点四态。
"""

from datetime import UTC, datetime

from sqlalchemy import false, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.base_crud import TenantCRUDBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext
from app.core.tenant_permission import has_any_permission
from app.modules.mp.evidence.model import BizEvidenceMediaModel
from app.modules.platform.member.service import write_identity_audit
from app.modules.platform.node_library.model import PlatStandardNodeModel
from app.modules.tenant.node_ext.model import BizProjectBaselineLockModel, BizTenantNodeExtModel
from app.modules.tenant.project.model import BizProjectMemberHazardModel, BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project.schema import ProjectStatus
from evidence_contract import can_role_satisfy_duty

from .model import BizProjectNodeModel, BizProjectNodeReviewModel
from .schema import (
    ProjectNodeCreateSchema,
    ProjectNodeOutSchema,
    ProjectNodeRectifyCloseSchema,
    ProjectNodeRectifyInfoUpdateSchema,
    ProjectNodeReviewCreateSchema,
    ProjectNodeReviewOutSchema,
    ProjectNodeStatus,
    ProjectNodeSubmitSchema,
    ProjectNodeVoidOutSchema,
    ProjectNodeVoidSchema,
    ProjectNodeWorkbenchOutSchema,
)


class ProjectNodeCRUD(TenantCRUDBase[BizProjectNodeModel, ProjectNodeCreateSchema, ProjectNodeCreateSchema]):
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        super().__init__(model=BizProjectNodeModel, auth=auth, db=db)


class TenantProjectNodeService:
    """项目实际节点台账与总监审查批注服务。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    def _require_tenant_id(self) -> int:
        return TenantRequestContext.require_tenant_id()

    async def _require_project(self, project_id: int) -> BizProjectModel:
        tenant_id = self._require_tenant_id()
        project = (
            await self.db.execute(
                select(BizProjectModel).where(
                    BizProjectModel.id == project_id,
                    BizProjectModel.tenant_id == tenant_id,
                    BizProjectModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if project is None:
            raise CustomException(msg="项目不存在或无权访问", code=RET.NOT_FOUND.code)
        return project

    async def _get_actor_appointment(self, project_id: int) -> tuple[str, set[str]]:
        """返回当前成员在本项目的在任角色及绑定危大类集合；非本项目在任成员返回 403。"""
        context = TenantRequestContext.get()
        if context is None or context.tenant_id is None or context.member_id is None:
            raise CustomException(msg="缺少租户成员上下文", code=RET.FORBIDDEN.code)
        appt = (
            await self.db.execute(
                select(BizProjectMemberModel).where(
                    BizProjectMemberModel.tenant_id == context.tenant_id,
                    BizProjectMemberModel.project_id == project_id,
                    BizProjectMemberModel.member_id == context.member_id,
                    BizProjectMemberModel.status == 0,
                    BizProjectMemberModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if appt is None:
            raise CustomException(msg="非本项目在任监理成员，无权执行该操作", code=RET.FORBIDDEN.code)
        hazards: set[str] = set()
        if appt.role_code == "SP":
            hazards = set(
                (
                    await self.db.execute(
                        select(BizProjectMemberHazardModel.hazard_code).where(
                            BizProjectMemberHazardModel.project_member_id == appt.id,
                            BizProjectMemberHazardModel.tenant_id == context.tenant_id,
                            BizProjectMemberHazardModel.is_deleted.is_(False),
                        )
                    )
                )
                .scalars()
                .all()
            )
        return appt.role_code, hazards

    @staticmethod
    def _enforce_duty_gate(
        *,
        actor_role: str,
        actor_hazards: set[str],
        min_duty_role: str,
        category_code: str,
    ) -> None:
        if not can_role_satisfy_duty(actor_role, min_duty_role):
            raise CustomException(
                msg=f"当前角色({actor_role})不满足节点最低履职门槛({min_duty_role})",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )
        if actor_role == "SP" and category_code not in actor_hazards:
            raise CustomException(
                msg=f"专监(SP)仅可操作本人负责危大类，无权操作类别 {category_code}",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )

    async def _require_node(self, project_id: int, node_id: int) -> BizProjectNodeModel:
        tenant_id = self._require_tenant_id()
        node = (
            await self.db.execute(
                select(BizProjectNodeModel).where(
                    BizProjectNodeModel.id == node_id,
                    BizProjectNodeModel.project_id == project_id,
                    BizProjectNodeModel.tenant_id == tenant_id,
                    BizProjectNodeModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if node is None:
            raise CustomException(msg="项目节点任务不存在", code=RET.NOT_FOUND.code)
        return node

    async def create_project_node(self, project_id: int, data: ProjectNodeCreateSchema) -> ProjectNodeOutSchema:
        """从项目锁定基线或租户扩展选加实际节点（按工点部位可多次添加）。"""
        tenant_id = self._require_tenant_id()
        project = await self._require_project(project_id)
        if project.status in (ProjectStatus.STOPPED, ProjectStatus.COMPLETED):
            raise CustomException(
                msg="项目处于已停工或已竣工状态，禁止新增项目节点",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )

        actor_role, actor_hazards = await self._get_actor_appointment(project_id)

        baseline_version_id: int | None = None
        standard_node_id: int | None = None
        tenant_node_ext_id: int | None = None

        if data.node_source == "baseline":
            lock = (
                await self.db.execute(
                    select(BizProjectBaselineLockModel).where(
                        BizProjectBaselineLockModel.tenant_id == tenant_id,
                        BizProjectBaselineLockModel.project_id == project_id,
                        BizProjectBaselineLockModel.status == 0,
                        BizProjectBaselineLockModel.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if lock is None:
                raise CustomException(msg="项目尚未锁定标准节点基线版本", code=RET.CONFLICT.code)
            src = (
                await self.db.execute(
                    select(PlatStandardNodeModel).where(
                        PlatStandardNodeModel.id == data.standard_node_id,
                        PlatStandardNodeModel.version_id == lock.baseline_version_id,
                        PlatStandardNodeModel.status == 0,
                        PlatStandardNodeModel.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if src is None:
                raise CustomException(msg="锁定基线版本中未找到对应启用标准节点", code=RET.NOT_FOUND.code)
            baseline_version_id = lock.baseline_version_id
            standard_node_id = src.id
            node_code = src.node_code
            category_code = src.category_code
            stage_code = src.stage_code
            capture_mode = src.capture_mode
            min_duty_role = src.min_duty_role
            process_name = src.process_name
        else:
            ext = (
                await self.db.execute(
                    select(BizTenantNodeExtModel).where(
                        BizTenantNodeExtModel.id == data.tenant_node_ext_id,
                        BizTenantNodeExtModel.tenant_id == tenant_id,
                        BizTenantNodeExtModel.status == 0,
                        BizTenantNodeExtModel.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if ext is None:
                raise CustomException(msg="租户扩展节点不存在或已停用", code=RET.NOT_FOUND.code)
            baseline_version_id = ext.base_version_id
            tenant_node_ext_id = ext.id
            node_code = ext.node_code
            category_code = ext.category_code
            stage_code = ext.stage_code
            capture_mode = ext.capture_mode
            min_duty_role = ext.min_duty_role
            process_name = ext.process_name

        if not min_duty_role:
            raise CustomException(
                msg=f"节点 {node_code} 尚未标注最低履职角色(min_duty_role)，禁止添加到项目",
                code=RET.CONFLICT.code,
                error_code=error_codes.NODE_DUTY_ROLE_UNLABELED,
            )

        self._enforce_duty_gate(
            actor_role=actor_role,
            actor_hazards=actor_hazards,
            min_duty_role=min_duty_role,
            category_code=category_code,
        )

        record = await ProjectNodeCRUD(self.auth, self.db).create(
            data={
                "project_id": project_id,
                "node_source": data.node_source,
                "standard_node_id": standard_node_id,
                "tenant_node_ext_id": tenant_node_ext_id,
                "baseline_version_id": baseline_version_id,
                "node_code": node_code,
                "category_code": category_code,
                "stage_code": stage_code,
                "capture_mode": capture_mode,
                "min_duty_role": min_duty_role,
                "process_name": process_name,
                "site_part": data.site_part,
                "node_status": ProjectNodeStatus.PENDING.value,
                "has_defect": False,
                "description": data.description,
                "lock_version": 0,
            }
        )
        await write_identity_audit(
            self.db,
            event_type="project_node_add",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={
                "project_id": project_id,
                "project_node_id": record.id,
                "node_code": node_code,
                "site_part": data.site_part,
                "min_duty_role": min_duty_role,
                "actor_role": actor_role,
            },
        )
        out = ProjectNodeOutSchema.model_validate(record)
        await self.db.commit()
        return out

    async def _visible_project_nodes_stmt(self, tenant_id: int, project_id: int):
        """唯一的项目节点可见性查询构造器（台账列表与工作台聚合共用）。

        可见范围：SZ/获 project_manage 或 tenant_evidence_export 管理角色全量；
        SP 仅本人绑定危大类；SA 仅 min_duty_role=SA 且（待留证或本人已提交）。
        """
        stmt = select(BizProjectNodeModel).where(
            BizProjectNodeModel.tenant_id == tenant_id,
            BizProjectNodeModel.project_id == project_id,
            BizProjectNodeModel.is_deleted.is_(False),
        )
        if await has_any_permission(self.db, {"project_manage", "tenant_evidence_export"}):
            return stmt
        actor_role, actor_hazards = await self._get_actor_appointment(project_id)
        if actor_role == "SP":
            if not actor_hazards:
                return stmt.where(false())
            return stmt.where(BizProjectNodeModel.category_code.in_(sorted(actor_hazards)))
        if actor_role == "SA":
            return stmt.where(
                BizProjectNodeModel.min_duty_role == "SA",
                or_(
                    BizProjectNodeModel.node_status == ProjectNodeStatus.PENDING.value,
                    BizProjectNodeModel.submitted_by_user_id == self.auth.user.id,
                ),
            )
        return stmt

    async def list_project_nodes(
        self,
        project_id: int,
        *,
        node_status: str | None = None,
        category_code: str | None = None,
    ) -> list[ProjectNodeOutSchema]:
        """按角色范围查看项目节点台账（SZ/获权管理岗看全量；SP 限负责危大类；SA 全部待留证＋本人已提交）。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(project_id)

        stmt = await self._visible_project_nodes_stmt(tenant_id, project_id)
        if node_status:
            stmt = stmt.where(BizProjectNodeModel.node_status == node_status)
        if category_code:
            stmt = stmt.where(BizProjectNodeModel.category_code == category_code)

        stmt = stmt.order_by(BizProjectNodeModel.id)
        rows = list((await self.db.scalars(stmt)).all())
        return [ProjectNodeOutSchema.model_validate(row) for row in rows]

    async def project_node_workbench(self, project_id: int) -> ProjectNodeWorkbenchOutSchema:
        """项目节点任务工作台状态聚合（SQL 分组统计，严格复用台账同一可见性谓词）。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(project_id)

        visible = (await self._visible_project_nodes_stmt(tenant_id, project_id)).subquery()
        rows = (
            await self.db.execute(
                select(visible.c.node_status, func.count(visible.c.id)).group_by(visible.c.node_status)
            )
        ).all()
        counts = {status: int(count) for status, count in rows}
        pending = counts.get(ProjectNodeStatus.PENDING.value, 0)
        pending_rectify = counts.get(ProjectNodeStatus.PENDING_RECTIFY.value, 0)
        closed_normal = counts.get(ProjectNodeStatus.CLOSED_NORMAL.value, 0)
        closed_rectified = counts.get(ProjectNodeStatus.CLOSED_RECTIFIED.value, 0)
        total = pending + pending_rectify + closed_normal + closed_rectified
        closed = closed_normal + closed_rectified
        completion_rate = closed / total if total else 0.0
        return ProjectNodeWorkbenchOutSchema(
            total=total,
            pending=pending,
            pending_rectify=pending_rectify,
            closed_normal=closed_normal,
            closed_rectified=closed_rectified,
            closed=closed,
            completion_rate=completion_rate,
        )

    async def submit_project_node(
        self, project_id: int, node_id: int, data: ProjectNodeSubmitSchema
    ) -> ProjectNodeOutSchema:
        """履职提交（无审批流）：正常直达 closed_normal，报隐患转 pending_rectify。"""
        tenant_id = self._require_tenant_id()
        project = await self._require_project(project_id)
        if project.status != ProjectStatus.IN_SUPERVISION:
            msg = (
                "当前项目处于筹备中，仅可预先配置节点，请将项目切换至在监后再提交现场实拍证据"
                if project.status == ProjectStatus.PREPARING
                else "仅在监状态(0)项目允许提交节点履职证据"
            )
            raise CustomException(
                msg=msg,
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )
        node = await self._require_node(project_id, node_id)
        if node.node_status != ProjectNodeStatus.PENDING.value:
            raise CustomException(msg="当前节点不处于待留证状态，禁止重复首次提交", code=RET.CONFLICT.code)

        actor_role, actor_hazards = await self._get_actor_appointment(project_id)
        self._enforce_duty_gate(
            actor_role=actor_role,
            actor_hazards=actor_hazards,
            min_duty_role=node.min_duty_role,
            category_code=node.category_code,
        )

        expected_version = (
            data.expected_lock_version if data.expected_lock_version is not None else node.lock_version
        )
        target_status = (
            ProjectNodeStatus.PENDING_RECTIFY.value if data.has_defect else ProjectNodeStatus.CLOSED_NORMAL.value
        )
        now = datetime.now(UTC)
        res = await self.db.execute(
            update(BizProjectNodeModel)
            .where(
                BizProjectNodeModel.id == node.id,
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project_id,
                BizProjectNodeModel.is_deleted.is_(False),
                BizProjectNodeModel.node_status == ProjectNodeStatus.PENDING.value,
                BizProjectNodeModel.lock_version == expected_version,
            )
            .values(
                node_status=target_status,
                has_defect=bool(data.has_defect),
                rectify_deadline=data.rectify_deadline if data.has_defect else None,
                submitted_by_user_id=self.auth.user.id,
                submitted_role=actor_role,
                submitted_at=now,
                submit_note=data.submit_note,
                lock_version=expected_version + 1,
                updated_time=now,
                updated_id=self.auth.user.id,
            )
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise CustomException(msg="节点状态已被并发请求变更，请刷新后重试", code=RET.CONFLICT.code)
        self.db.expire(node)
        node = await self._require_node(project_id, node_id)

        await write_identity_audit(
            self.db,
            event_type="project_node_submit",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={
                "project_id": project_id,
                "project_node_id": node.id,
                "node_code": node.node_code,
                "node_status": node.node_status,
                "has_defect": node.has_defect,
                "actor_role": actor_role,
            },
        )
        out = ProjectNodeOutSchema.model_validate(node)
        await self.db.commit()
        return out

    async def _require_rectify_close_evidence_complete(
        self, tenant_id: int, project_id: int, node_id: int
    ) -> None:
        """DEC-005 §六 必做：销项前服务端校验 4 项已固化媒体齐件（剔除 draft/软删/tampered）。"""
        rows = (
            await self.db.execute(
                select(BizEvidenceMediaModel.media_kind, BizEvidenceMediaModel.rectify_flag).where(
                    BizEvidenceMediaModel.tenant_id == tenant_id,
                    BizEvidenceMediaModel.project_id == project_id,
                    BizEvidenceMediaModel.project_node_id == node_id,
                    BizEvidenceMediaModel.status == "sealed",
                    BizEvidenceMediaModel.is_deleted.is_(False),
                    BizEvidenceMediaModel.integrity_status != "tampered",
                )
            )
        ).all()
        pairs = {(str(kind), str(flag) if flag is not None else "") for kind, flag in rows}
        missing: list[str] = []
        if not ({("photo", "QZ"), ("video", "QZ")} & pairs):
            missing.append("隐患现场实拍(_QZ照片/视频)")
        if ("paper", "QZ") not in pairs:
            missing.append("下发通知单/暂停令翻拍(paper+QZ)")
        if not ({("photo", "HW"), ("video", "HW")} & pairs):
            missing.append("整改完成对照(_HW照片/视频)")
        if ("paper", "HW") not in pairs:
            missing.append("整改回复单/复工令翻拍(paper+HW)")
        if missing:
            raise CustomException(
                msg=f"隐患销项材料未齐备，缺少已固化证据：{'、'.join(missing)}",
                code=RET.CONFLICT.code,
                error_code=error_codes.RECTIFY_EVIDENCE_INCOMPLETE,
            )

    async def update_rectify_info(
        self, project_id: int, node_id: int, data: ProjectNodeRectifyInfoUpdateSchema
    ) -> ProjectNodeOutSchema:
        """pending_rectify 态受控更新 submit_note 与 rectify_deadline（严禁触碰 rectify_note）。"""
        tenant_id = self._require_tenant_id()
        project = await self._require_project(project_id)
        if project.status != ProjectStatus.IN_SUPERVISION:
            msg = (
                "当前项目处于筹备中，仅可预先配置节点，请将项目切换至在监后再更新整改信息"
                if project.status == ProjectStatus.PREPARING
                else "仅在监状态(0)项目允许更新待整改信息"
            )
            raise CustomException(
                msg=msg,
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )
        node = await self._require_node(project_id, node_id)
        if node.node_status != ProjectNodeStatus.PENDING_RECTIFY.value:
            raise CustomException(msg="仅待整改复查状态节点允许更新隐患说明或整改期限", code=RET.CONFLICT.code)

        actor_role, actor_hazards = await self._get_actor_appointment(project_id)
        self._enforce_duty_gate(
            actor_role=actor_role,
            actor_hazards=actor_hazards,
            min_duty_role=node.min_duty_role,
            category_code=node.category_code,
        )
        if actor_role == "SA" and node.submitted_by_user_id != self.auth.user.id:
            raise CustomException(
                msg="仅原留证人、对应危大类别专业监理工程师或本项目总监可更新隐患说明或整改期限",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )

        now = datetime.now(UTC)
        values: dict = {
            "lock_version": data.expected_lock_version + 1,
            "updated_time": now,
            "updated_id": self.auth.user.id,
        }
        updated_fields: list[str] = []
        if "submit_note" in data.model_fields_set:
            values["submit_note"] = data.submit_note
            updated_fields.append("submit_note")
        if "rectify_deadline" in data.model_fields_set:
            values["rectify_deadline"] = data.rectify_deadline
            updated_fields.append("rectify_deadline")

        res = await self.db.execute(
            update(BizProjectNodeModel)
            .where(
                BizProjectNodeModel.id == node.id,
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project_id,
                BizProjectNodeModel.is_deleted.is_(False),
                BizProjectNodeModel.node_status == ProjectNodeStatus.PENDING_RECTIFY.value,
                BizProjectNodeModel.lock_version == data.expected_lock_version,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise CustomException(msg="节点状态已被并发请求变更，请刷新后重试", code=RET.CONFLICT.code)
        self.db.expire(node)
        node = await self._require_node(project_id, node_id)

        await write_identity_audit(
            self.db,
            event_type="project_node_rectify_info_update",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={
                "project_id": project_id,
                "project_node_id": node.id,
                "node_code": node.node_code,
                "updated_fields": updated_fields,
                "actor_role": actor_role,
            },
        )
        out = ProjectNodeOutSchema.model_validate(node)
        await self.db.commit()
        return out

    async def rectify_close_project_node(
        self, project_id: int, node_id: int, data: ProjectNodeRectifyCloseSchema
    ) -> ProjectNodeOutSchema:
        """隐患整改复查销项闭合（pending_rectify → closed_rectified）。"""
        tenant_id = self._require_tenant_id()
        project = await self._require_project(project_id)
        if project.status != ProjectStatus.IN_SUPERVISION:
            msg = (
                "当前项目处于筹备中，仅可预先配置节点，请将项目切换至在监后再提交隐患整改销项"
                if project.status == ProjectStatus.PREPARING
                else "仅在监状态(0)项目允许提交整改闭合"
            )
            raise CustomException(
                msg=msg,
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )
        node = await self._require_node(project_id, node_id)
        if node.node_status != ProjectNodeStatus.PENDING_RECTIFY.value:
            raise CustomException(msg="仅待整改复查状态节点可执行整改闭合", code=RET.CONFLICT.code)

        actor_role, actor_hazards = await self._get_actor_appointment(project_id)
        self._enforce_duty_gate(
            actor_role=actor_role,
            actor_hazards=actor_hazards,
            min_duty_role=node.min_duty_role,
            category_code=node.category_code,
        )
        # E-01：SA 仅可对本人原留证节点（且仍在岗满足门槛）补拍销项，禁止跨人 SA 越权销项
        if actor_role == "SA" and node.submitted_by_user_id != self.auth.user.id:
            raise CustomException(
                msg="仅原留证人、对应危大类别专业监理工程师或本项目总监可提交本次隐患整改销项",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )

        # T-0036 DoD #5 / DEC-005 §六：销项前服务端强制校验 4 项已固化媒体齐备
        await self._require_rectify_close_evidence_complete(tenant_id, project_id, node.id)

        expected_version = (
            data.expected_lock_version if data.expected_lock_version is not None else node.lock_version
        )
        now = datetime.now(UTC)
        res = await self.db.execute(
            update(BizProjectNodeModel)
            .where(
                BizProjectNodeModel.id == node.id,
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project_id,
                BizProjectNodeModel.is_deleted.is_(False),
                BizProjectNodeModel.node_status == ProjectNodeStatus.PENDING_RECTIFY.value,
                BizProjectNodeModel.lock_version == expected_version,
            )
            .values(
                node_status=ProjectNodeStatus.CLOSED_RECTIFIED.value,
                rectified_by_user_id=self.auth.user.id,
                rectified_role=actor_role,
                rectified_at=now,
                rectify_note=data.rectify_note,
                lock_version=expected_version + 1,
                updated_time=now,
                updated_id=self.auth.user.id,
            )
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise CustomException(msg="节点状态已被并发请求变更，请刷新后重试", code=RET.CONFLICT.code)
        self.db.expire(node)
        node = await self._require_node(project_id, node_id)

        await write_identity_audit(
            self.db,
            event_type="project_node_rectify_close",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={
                "project_id": project_id,
                "project_node_id": node.id,
                "node_code": node.node_code,
                "node_status": node.node_status,
                "actor_role": actor_role,
            },
        )
        out = ProjectNodeOutSchema.model_validate(node)
        await self.db.commit()
        return out

    async def add_review(
        self, project_id: int, node_id: int, data: ProjectNodeReviewCreateSchema
    ) -> ProjectNodeReviewOutSchema:
        """总监(SZ)追加审查批注（已停工/已竣工仍允许；绝不回退或修改节点四态）。"""
        tenant_id = self._require_tenant_id()
        project = await self._require_project(project_id)
        node = await self._require_node(project_id, node_id)

        actor_role, _ = await self._get_actor_appointment(project_id)
        if actor_role != "SZ":
            raise CustomException(
                msg="仅本项目在任总监(SZ)可追加审查批注",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )

        # 批注插入前原子推进未删节点 lock_version，与作废（同校验 lock_version）串行化，
        # 避免节点已作废后仍落入孤儿批注。
        expected_version = node.lock_version
        now = datetime.now(UTC)
        res = await self.db.execute(
            update(BizProjectNodeModel)
            .where(
                BizProjectNodeModel.id == node.id,
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project_id,
                BizProjectNodeModel.is_deleted.is_(False),
                BizProjectNodeModel.lock_version == expected_version,
            )
            .values(
                lock_version=expected_version + 1,
                updated_time=now,
                updated_id=self.auth.user.id,
            )
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise CustomException(msg="节点状态已被并发请求变更，请刷新后重试", code=RET.CONFLICT.code)

        review = BizProjectNodeReviewModel(
            tenant_id=tenant_id,
            project_id=project_id,
            project_node_id=node.id,
            reviewer_user_id=self.auth.user.id,
            reviewer_role="SZ",
            review_type="annotation",
            content=data.content,
            project_status_at_review=project.status,
        )
        self.db.add(review)
        await self.db.flush()
        await write_identity_audit(
            self.db,
            event_type="project_node_review",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={
                "project_id": project_id,
                "project_node_id": node.id,
                "review_id": review.id,
                "project_status_at_review": project.status,
            },
        )
        out = ProjectNodeReviewOutSchema.model_validate(review)
        await self.db.commit()
        return out

    async def _has_linked_evidence(self, tenant_id: int, node: BizProjectNodeModel) -> bool:
        """判定节点是否已关联任何提交/批注/媒体证据（草稿或已固化媒体任一存在即禁止空白作废）。"""
        if node.submitted_at is not None or node.submitted_by_user_id is not None:
            return True
        review_exists = await self.db.scalar(
            select(BizProjectNodeReviewModel.id)
            .where(
                BizProjectNodeReviewModel.tenant_id == tenant_id,
                BizProjectNodeReviewModel.project_node_id == node.id,
                BizProjectNodeReviewModel.is_deleted.is_(False),
            )
            .limit(1)
        )
        if review_exists is not None:
            return True
        media_exists = await self.db.scalar(
            select(BizEvidenceMediaModel.id)
            .where(
                BizEvidenceMediaModel.tenant_id == tenant_id,
                BizEvidenceMediaModel.project_node_id == node.id,
                BizEvidenceMediaModel.is_deleted.is_(False),
                BizEvidenceMediaModel.status.in_(("draft", "sealed")),
            )
            .limit(1)
        )
        return media_exists is not None

    async def void_project_node(
        self, project_id: int, node_id: int, data: ProjectNodeVoidSchema | None = None
    ) -> ProjectNodeVoidOutSchema:
        """作废空白待留证任务（BR-34：仅原选加人或本项目 SZ、仅限零证据 pending 节点，记审计）。"""
        tenant_id = self._require_tenant_id()
        project = await self._require_project(project_id)
        if project.status in (ProjectStatus.STOPPED, ProjectStatus.COMPLETED):
            raise CustomException(
                msg="项目处于已停工或已竣工状态，禁止作废项目节点",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )
        actor_role, _ = await self._get_actor_appointment(project_id)
        node = await self._require_node(project_id, node_id)
        if actor_role != "SZ" and node.created_id != self.auth.user.id:
            raise CustomException(
                msg="仅原选加人或本项目总监(SZ)可作废空白待留证节点",
                code=RET.FORBIDDEN.code,
                error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
            )
        if node.node_status != ProjectNodeStatus.PENDING.value or await self._has_linked_evidence(tenant_id, node):
            raise CustomException(
                msg="仅尚未上传任何证据的空白待留证节点允许作废移除",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_NODE_VOID_FORBIDDEN,
            )

        expected_version = (
            data.expected_lock_version if (data and data.expected_lock_version is not None) else node.lock_version
        )
        now = datetime.now(UTC)
        res = await self.db.execute(
            update(BizProjectNodeModel)
            .where(
                BizProjectNodeModel.id == node.id,
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project_id,
                BizProjectNodeModel.is_deleted.is_(False),
                BizProjectNodeModel.node_status == ProjectNodeStatus.PENDING.value,
                BizProjectNodeModel.submitted_by_user_id.is_(None),
                BizProjectNodeModel.submitted_at.is_(None),
                BizProjectNodeModel.lock_version == expected_version,
            )
            .values(
                is_deleted=True,
                deleted_time=now,
                deleted_id=self.auth.user.id,
                updated_time=now,
                updated_id=self.auth.user.id,
                lock_version=expected_version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise CustomException(msg="节点状态已被并发请求变更，无法作废，请刷新后重试", code=RET.CONFLICT.code)

        reason = data.reason.strip() if (data and data.reason and data.reason.strip()) else None
        await write_identity_audit(
            self.db,
            event_type="project_node_void",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            reason=reason,
            detail={
                "project_id": project_id,
                "project_node_id": node.id,
                "node_code": node.node_code,
                "site_part": node.site_part,
                "actor_role": actor_role,
            },
        )
        out = ProjectNodeVoidOutSchema(
            id=node.id,
            project_id=project_id,
            node_code=node.node_code,
            site_part=node.site_part,
            voided=True,
        )
        await self.db.commit()
        return out

    async def list_reviews(self, project_id: int, node_id: int) -> list[ProjectNodeReviewOutSchema]:
        """查看项目节点总监审查批注。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(project_id)
        node = await self._require_node(project_id, node_id)

        if not await has_any_permission(self.db, {"project_manage", "tenant_evidence_export"}):
            actor_role, actor_hazards = await self._get_actor_appointment(project_id)
            if actor_role == "SP":
                # 只读放行：SP 仅按绑定危大类校验，不受节点 min_duty_role=SZ 门槛拦截
                if node.category_code not in actor_hazards:
                    raise CustomException(
                        msg=f"专监(SP)仅可查看本人负责危大类的审查批注，无权查看类别 {node.category_code}",
                        code=RET.FORBIDDEN.code,
                        error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
                    )
            else:
                self._enforce_duty_gate(
                    actor_role=actor_role,
                    actor_hazards=actor_hazards,
                    min_duty_role=node.min_duty_role,
                    category_code=node.category_code,
                )
                if (
                    actor_role == "SA"
                    and node.node_status != ProjectNodeStatus.PENDING.value
                    and node.submitted_by_user_id != self.auth.user.id
                ):
                    raise CustomException(
                        msg="监理员仅可查看本人已留证节点的审查批注",
                        code=RET.FORBIDDEN.code,
                        error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN,
                    )

        rows = list(
            (
                await self.db.scalars(
                    select(BizProjectNodeReviewModel)
                    .where(
                        BizProjectNodeReviewModel.tenant_id == tenant_id,
                        BizProjectNodeReviewModel.project_id == project_id,
                        BizProjectNodeReviewModel.project_node_id == node_id,
                        BizProjectNodeReviewModel.is_deleted.is_(False),
                    )
                    .order_by(BizProjectNodeReviewModel.created_time, BizProjectNodeReviewModel.id)
                )
            ).all()
        )
        return [ProjectNodeReviewOutSchema.model_validate(row) for row in rows]
