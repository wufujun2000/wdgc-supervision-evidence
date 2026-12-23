"""项目与项目任命服务（ADR-001 / 评审 T-08）。

项目角色只按项目任命生效：同一成员可在不同项目担任何职；
SP 必须绑定危大类别，SZ/SA 禁止携带危大集合；卸任保留历史任命，不改写历史归属。

T-08 基数与并发约束（专家联审定调）：
- 每项目同一时刻最多 1 名在任 SZ（总监唯一责任制）；
- 同一成员在同一项目同一时刻仅 1 条在任任命；
- 任命/换任/卸任统一「项目行锁 → 成员行锁 → 锁后当前读复查」锁序，原子事务内
  先卸任旧任命（保留角色/危大范围快照）再建立新任命；并发仅一成，重复请求幂等。
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.base_crud import TenantCRUDBase
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext, cleared_tenant_context
from app.core.tenant_permission import HAZARD_CODES, has_any_permission, require_permission, require_project_role
from app.modules.platform.member.crud import MemberIsolatedCRUD
from app.modules.platform.member.service import for_update_suffix, lock_member_for_update, write_identity_audit
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel
from app.modules.system.user.model import UserModel
from app.modules.tenant.member.model import BizTenantMemberModel
from app.modules.tenant.node_ext.service import ProjectBaselineLockService
from app.utils.password_util import mask_mobile

from .model import BizProjectMemberHazardModel, BizProjectMemberModel, BizProjectModel
from .schema import (
    ProjectAssignSchema,
    ProjectCreateSchema,
    ProjectMemberOutSchema,
    ProjectOutSchema,
    ProjectReplaceSchema,
    ProjectStatus,
    ProjectStatusChangeSchema,
    ProjectUpdateSchema,
)


class ProjectCRUD(TenantCRUDBase[BizProjectModel, ProjectCreateSchema, ProjectCreateSchema]):
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        super().__init__(model=BizProjectModel, auth=auth, db=db)


class ProjectMemberCRUD(TenantCRUDBase[BizProjectMemberModel, ProjectAssignSchema, ProjectAssignSchema]):
    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        super().__init__(model=BizProjectMemberModel, auth=auth, db=db)


class TenantProjectService:
    """租户侧项目与任命服务（项目上下文全部由服务端校验）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def _director_mobile_map(self, project_ids: list[int]) -> dict[int, str | None]:
        """批量解析各项目当前在任总监（SZ）手机号原值，供 ProjectOutSchema 统一脱敏输出。"""
        if not project_ids:
            return {}
        tenant_id = TenantRequestContext.require_tenant_id()
        rows = (
            await self.db.execute(
                select(BizProjectMemberModel.project_id, UserModel.mobile)
                .join(BizTenantMemberModel, BizTenantMemberModel.id == BizProjectMemberModel.member_id)
                .join(UserModel, UserModel.id == BizTenantMemberModel.user_id)
                .where(
                    BizProjectMemberModel.tenant_id == tenant_id,
                    BizProjectMemberModel.project_id.in_(project_ids),
                    BizProjectMemberModel.role_code == "SZ",
                    BizProjectMemberModel.status == 0,
                    BizProjectMemberModel.is_deleted.is_(False),
                    BizTenantMemberModel.tenant_id == tenant_id,
                    BizTenantMemberModel.status == 0,
                    BizTenantMemberModel.is_deleted.is_(False),
                    UserModel.is_deleted.is_(False),
                )
                .order_by(BizProjectMemberModel.id)
            )
        ).all()
        mobiles: dict[int, str | None] = {}
        for project_id, mobile in rows:
            mobiles.setdefault(int(project_id), mobile)
        return mobiles

    @staticmethod
    def _project_out(project: BizProjectModel, director_mobile: str | None = None) -> ProjectOutSchema:
        out = ProjectOutSchema.model_validate(project)
        return out.model_copy(update={"director_mobile": mask_mobile(director_mobile)})

    async def create_project(self, data: ProjectCreateSchema) -> ProjectOutSchema:
        await require_permission(self.db, "project_manage")
        crud = ProjectCRUD(self.auth, self.db)
        project_code = data.project_code or f"PRJ-{datetime.now(UTC).year}-{uuid.uuid4().hex[:8].upper()}"
        if await crud.get(project_code=project_code):
            raise CustomException(msg="项目编码已存在", code=RET.DATAEXIST.code)
        project = await crud.create(
            data={
                "project_code": project_code,
                "name": data.name,
                "short_name": data.short_name,
                "status": int(data.status),
                "project_record_no": data.project_record_no,
                "region_province": data.region_province,
                "region_city": data.region_city,
                "region_district": data.region_district,
                "address": data.address,
                "owner_org_name": data.owner_org_name,
                "general_contractor_name": data.general_contractor_name,
                "planned_start_date": data.planned_start_date,
                "planned_completion_date": data.planned_completion_date,
                "actual_start_date": data.actual_start_date,
                "description": data.description,
            }
        )
        # m-05：EXPIRE_ON_COMMIT=True 时 commit 后属性过期，先生成响应再提交
        out = self._project_out(project)
        project_id = project.id
        project_tenant_id = project.tenant_id
        project_code_val = project.project_code
        project_name_val = project.name
        project_status_val = project.status

        with cleared_tenant_context():
            latest_version_id = await self.db.scalar(
                select(PlatNodeBaselineVersionModel.id)
                .where(
                    PlatNodeBaselineVersionModel.status == 1,
                    PlatNodeBaselineVersionModel.is_deleted.is_(False),
                )
                .order_by(PlatNodeBaselineVersionModel.published_time.desc(), PlatNodeBaselineVersionModel.id.desc())
                .limit(1)
            )
        locked_baseline_version_id: int | None = None
        if latest_version_id is not None:
            lock_out = await ProjectBaselineLockService(self.db).lock(
                project_tenant_id,
                project_id,
                int(latest_version_id),
                expected_lock_version=0,
                commit=False,
            )
            locked_baseline_version_id = lock_out.baseline_version_id

        await write_identity_audit(
            self.db,
            event_type="project_create",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=project_tenant_id,
            detail={
                "project_id": project_id,
                "project_code": project_code_val,
                "name": project_name_val,
                "status": project_status_val,
                "baseline_version_id": locked_baseline_version_id,
            },
        )
        await self.db.commit()
        return out

    async def get_project(self, project_id: int) -> ProjectOutSchema:
        project = await ProjectCRUD(self.auth, self.db).get(id=project_id)
        if not project:
            raise CustomException(msg="无权访问该项目", code=RET.FORBIDDEN.code)
        if not await has_any_permission(
            self.db,
            {"project_manage", "project_member_assign", "tenant_node_ext_manage", "tenant_evidence_export"},
        ):
            await require_project_role(self.db, project_id)
        mobiles = await self._director_mobile_map([project.id])
        return self._project_out(project, mobiles.get(project.id))

    async def update_project(self, project_id: int, data: ProjectUpdateSchema) -> ProjectOutSchema:
        """编辑项目基础字段（project_code 不可修改；已竣工项目禁止编辑）。"""
        await require_permission(self.db, "project_manage")
        locked = await self._lock_project(project_id)
        if locked["status"] == ProjectStatus.COMPLETED:
            raise CustomException(
                msg="已竣工项目禁止修改基础信息",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_COMPLETED_IRREVERSIBLE,
            )
        project = await ProjectCRUD(self.auth, self.db).get_or_404(id=project_id, msg="项目不存在")
        payload = data.model_dump(exclude_unset=True)
        effective_planned_start = (
            payload["planned_start_date"] if "planned_start_date" in payload else project.planned_start_date
        )
        effective_planned_completion = (
            payload["planned_completion_date"]
            if "planned_completion_date" in payload
            else project.planned_completion_date
        )
        if (
            effective_planned_start is not None
            and effective_planned_completion is not None
            and effective_planned_completion < effective_planned_start
        ):
            raise CustomException(msg="计划竣工日期不能早于计划开工日期", code=RET.ERROR.code)
        for field in (
            "name",
            "short_name",
            "project_record_no",
            "region_province",
            "region_city",
            "region_district",
            "address",
            "owner_org_name",
            "general_contractor_name",
            "planned_start_date",
            "planned_completion_date",
            "actual_start_date",
            "description",
        ):
            if field in payload:
                setattr(project, field, payload[field])
        await self.db.flush()
        await write_identity_audit(
            self.db,
            event_type="project_update",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=project.tenant_id,
            detail={"project_id": project.id, "updated_fields": sorted(payload.keys())},
        )
        mobiles = await self._director_mobile_map([project.id])
        out = self._project_out(project, mobiles.get(project.id))
        await self.db.commit()
        return out

    async def change_project_status(self, project_id: int, data: ProjectStatusChangeSchema) -> ProjectOutSchema:
        """项目四态流转（DEC-005）：已竣工不可回退，转已竣工须填实际竣工日期（>= 实开日期）。"""
        await require_permission(self.db, "project_manage")
        locked = await self._lock_project(project_id)
        if locked["status"] == ProjectStatus.COMPLETED:
            raise CustomException(
                msg="项目已竣工，不可回退或再次变更状态",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_COMPLETED_IRREVERSIBLE,
            )
        project = await ProjectCRUD(self.auth, self.db).get_or_404(id=project_id, msg="项目不存在")
        old_status = project.status
        completion_date = data.actual_completion_date or project.actual_completion_date
        if data.status == ProjectStatus.COMPLETED:
            if completion_date is None:
                raise CustomException(msg="项目流转至已竣工状态必须填写实际竣工日期", code=RET.ERROR.code)
            if project.actual_start_date is not None and completion_date < project.actual_start_date:
                raise CustomException(msg="实际竣工日期不能早于实际开工日期", code=RET.ERROR.code)
            project.actual_completion_date = completion_date
        project.status = int(data.status)
        await self.db.flush()
        await write_identity_audit(
            self.db,
            event_type="project_status_change",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=project.tenant_id,
            reason=data.reason,
            detail={
                "project_id": project.id,
                "old_status": old_status,
                "new_status": int(data.status),
                "actual_completion_date": completion_date.isoformat() if completion_date else None,
            },
        )
        mobiles = await self._director_mobile_map([project.id])
        out = self._project_out(project, mobiles.get(project.id))
        await self.db.commit()
        return out

    async def list_projects(self) -> list[ProjectOutSchema]:
        """B-01/T-06：Owner 及获项目/任命/扩展/出证管理权限管理员看本企全量项目；普通成员仅看本人当前有在任任命的项目。"""
        if await has_any_permission(
            self.db,
            {"project_manage", "project_member_assign", "tenant_node_ext_manage", "tenant_evidence_export"},
        ):
            projects = await ProjectCRUD(self.auth, self.db).get_list()
            mobile_map = await self._director_mobile_map([project.id for project in projects])
            return [self._project_out(project, mobile_map.get(project.id)) for project in projects]
        context = TenantRequestContext.get()
        if context is None or context.tenant_id is None or context.member_id is None:
            raise CustomException(msg="缺少租户成员上下文", code=RET.FORBIDDEN.code)
        projects = (
            (
                await self.db.execute(
                    select(BizProjectModel)
                    .join(BizProjectMemberModel, BizProjectMemberModel.project_id == BizProjectModel.id)
                    .where(
                        BizProjectModel.tenant_id == context.tenant_id,
                        BizProjectModel.is_deleted == False,  # noqa: E712
                        BizProjectMemberModel.tenant_id == context.tenant_id,
                        BizProjectMemberModel.member_id == context.member_id,
                        BizProjectMemberModel.status == 0,
                        BizProjectMemberModel.is_deleted == False,  # noqa: E712
                    )
                    .distinct()
                    .order_by(BizProjectModel.id)
                )
            )
            .scalars()
            .all()
        )
        mobile_map = await self._director_mobile_map([project.id for project in projects])
        return [self._project_out(project, mobile_map.get(project.id)) for project in projects]

    async def _member_out(self, appointment: BizProjectMemberModel) -> ProjectMemberOutSchema:
        out = ProjectMemberOutSchema.model_validate(appointment)
        out.hazard_codes = list(
            (
                await self.db.execute(
                    select(BizProjectMemberHazardModel.hazard_code).where(
                        BizProjectMemberHazardModel.project_member_id == appointment.id,
                        BizProjectMemberHazardModel.is_deleted == False,  # noqa: E712
                    )
                )
            )
            .scalars()
            .all()
        )
        # 显式预加载账号信息：member.user 关系懒加载在异步会话中会 MissingGreenlet
        member = await MemberIsolatedCRUD(self.auth, self.db).get(id=appointment.member_id, preload=["user"])
        if member and member.user:
            out.username = member.user.username
            out.name = member.user.name
        return out

    async def _lock_project(self, project_id: int):
        """项目行锁＋锁后当前读（T-08 锁序第一环）：串行化本项目全部任命变更。"""
        from sqlalchemy import text

        tenant_id = TenantRequestContext.require_tenant_id()
        await self.db.execute(
            text("UPDATE biz_project SET status = status WHERE id = :id AND tenant_id = :tid"),
            {"id": project_id, "tid": tenant_id},
        )
        row = (
            await self.db.execute(
                text(
                    "SELECT id, tenant_id, status FROM biz_project"
                    f" WHERE id = :id AND tenant_id = :tid AND is_deleted = FALSE{for_update_suffix(self.db)}"
                ),
                {"id": project_id, "tid": tenant_id},
            )
        ).mappings().first()
        if not row:
            raise CustomException(msg="项目不存在", code=RET.NOT_FOUND.code)
        return row

    async def _active_appointments(self, project_id: int, *, member_id: int | None = None, role_code: str | None = None):
        """锁后当前读：本项目在任任命（可按成员/角色过滤）。"""
        from sqlalchemy import text

        tenant_id = TenantRequestContext.require_tenant_id()
        clauses = ""
        params: dict = {"pid": project_id, "tid": tenant_id}
        if member_id is not None:
            clauses += " AND member_id = :mid"
            params["mid"] = member_id
        if role_code is not None:
            clauses += " AND role_code = :role"
            params["role"] = role_code
        rows = (
            await self.db.execute(
                text(
                    "SELECT id, member_id, role_code FROM biz_project_member"
                    " WHERE project_id = :pid AND tenant_id = :tid AND status = 0 AND is_deleted = FALSE"
                    f"{clauses} ORDER BY id{for_update_suffix(self.db)}"
                ),
                params,
            )
        ).mappings().all()
        return rows

    async def _hazard_codes_of(self, appointment_id: int) -> list[str]:
        return list(
            (
                await self.db.execute(
                    select(BizProjectMemberHazardModel.hazard_code).where(
                        BizProjectMemberHazardModel.project_member_id == appointment_id,
                        BizProjectMemberHazardModel.is_deleted == False,  # noqa: E712
                    )
                )
            )
            .scalars()
            .all()
        )

    @staticmethod
    def _validate_role_hazards(role_code: str, hazard_codes: list[str]) -> list[str]:
        hazard_codes = list(dict.fromkeys(hazard_codes))
        if role_code == "SP":
            if not hazard_codes:
                raise CustomException(msg="专监(SP)必须绑定至少一个危大类别", code=RET.FORBIDDEN.code)
            invalid = [code for code in hazard_codes if code not in HAZARD_CODES]
            if invalid:
                raise CustomException(msg=f"危大类别编码无效: {invalid}", code=RET.FORBIDDEN.code)
        elif hazard_codes:
            raise CustomException(msg="总监(SZ)/监理员(SA)不绑定危大类别集合", code=RET.FORBIDDEN.code)
        return hazard_codes

    async def _create_appointment(self, project_id: int, member_id: int, role_code: str, hazard_codes: list[str]) -> int:
        appointment = await ProjectMemberCRUD(self.auth, self.db).create(
            data={"project_id": project_id, "member_id": member_id, "role_code": role_code, "status": 0}
        )
        for code in hazard_codes:
            self.db.add(BizProjectMemberHazardModel(tenant_id=appointment.tenant_id, project_member_id=appointment.id, hazard_code=code))
        await self.db.flush()
        return appointment.id

    @staticmethod
    def _require_project_writable(project_status: int, *, action: str) -> None:
        if project_status in (ProjectStatus.STOPPED, ProjectStatus.COMPLETED):
            raise CustomException(
                msg=f"项目处于已停工或已竣工状态，禁止执行{action}",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )

    async def assign(self, project_id: int, data: ProjectAssignSchema) -> ProjectMemberOutSchema:
        """任命项目成员（T-08）：项目行锁串行化；幂等重复任命返回现状；冲突 409。"""
        await require_permission(self.db, "project_member_assign")
        project = await self._lock_project(project_id)
        self._require_project_writable(project["status"], action="项目任命")
        tenant_id = project["tenant_id"]
        # 锁序第二环：成员行锁＋锁后复查成员/账号状态（任命与成员停用并发安全）
        member = await lock_member_for_update(self.db, data.member_id, tenant_id)
        if not member or member["is_deleted"]:
            raise CustomException(msg="成员不存在", code=RET.NOT_FOUND.code)
        if member["status"] != 0 or member["user_status"] != 0:
            raise CustomException(msg="停用成员不能被任命项目角色", code=RET.FORBIDDEN.code)
        hazard_codes = self._validate_role_hazards(data.role_code, data.hazard_codes)

        existing = await self._active_appointments(project_id, member_id=data.member_id)
        if existing:
            current = existing[0]
            same = current["role_code"] == data.role_code and (
                data.role_code != "SP" or sorted(await self._hazard_codes_of(current["id"])) == sorted(hazard_codes)
            )
            if same:
                # 幂等：同成员同项目同角色（SP 含相同危大集合）重复提交返回现状，不重复建行
                out = await self._member_out(await ProjectMemberCRUD(self.auth, self.db).get_or_404(id=current["id"]))
                await self.db.commit()
                return out
            raise CustomException(
                msg="该成员在本项目已有有效任命，请先卸任或使用换任/调岗",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_APPOINTMENT_ACTIVE_EXISTS,
            )
        if data.role_code == "SZ" and await self._active_appointments(project_id, role_code="SZ"):
            raise CustomException(
                msg="本项目已有在任总监，请使用换任操作变更总监",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_SZ_ALREADY_ACTIVE,
            )

        appointment_id = await self._create_appointment(project_id, data.member_id, data.role_code, hazard_codes)
        await write_identity_audit(
            self.db,
            event_type="appointment_assign",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            member_id=data.member_id,
            user_id=member["user_id"],
            detail={
                "project_id": project_id,
                "role_code": data.role_code,
                "hazard_codes": hazard_codes,
                "appointment_id": appointment_id,
            },
        )
        out = await self._member_out(await ProjectMemberCRUD(self.auth, self.db).get_or_404(id=appointment_id))
        await self.db.commit()
        return out

    async def replace_assignment(self, project_id: int, data: ProjectReplaceSchema) -> ProjectMemberOutSchema:
        """换任/调岗（T-08 原子状态流）：先卸任旧任命（留快照）→ 建立新任命 → 审计。

        覆盖：总监换任（他人接任 SZ）、同项目角色调岗（如专监升总监）、卸任后再任命。
        同一事务内锁定项目与成员，历史任命行与危大范围快照不改写。
        """
        from sqlalchemy import text

        await require_permission(self.db, "project_member_assign")
        project = await self._lock_project(project_id)
        self._require_project_writable(project["status"], action="项目换任")
        tenant_id = project["tenant_id"]
        member = await lock_member_for_update(self.db, data.member_id, tenant_id)
        if not member or member["is_deleted"]:
            raise CustomException(msg="成员不存在", code=RET.NOT_FOUND.code)
        if member["status"] != 0 or member["user_status"] != 0:
            raise CustomException(msg="停用成员不能被任命项目角色", code=RET.FORBIDDEN.code)
        hazard_codes = self._validate_role_hazards(data.role_code, data.hazard_codes)

        retired: list[dict] = []
        own_active = await self._active_appointments(project_id, member_id=data.member_id)
        if own_active:
            current = own_active[0]
            same = current["role_code"] == data.role_code and (
                data.role_code != "SP" or sorted(await self._hazard_codes_of(current["id"])) == sorted(hazard_codes)
            )
            # 幂等：目标状态已达成。SZ 需确认本项目除本人外无其他在任总监
            # （查询会包含本人，不能只看「有 SZ」就判定需要换任）。
            if same:
                if data.role_code != "SZ":
                    out = await self._member_out(await ProjectMemberCRUD(self.auth, self.db).get_or_404(id=current["id"]))
                    await self.db.commit()
                    return out
                other_sz = [
                    row
                    for row in await self._active_appointments(project_id, role_code="SZ")
                    if row["member_id"] != data.member_id
                ]
                if not other_sz:
                    out = await self._member_out(await ProjectMemberCRUD(self.auth, self.db).get_or_404(id=current["id"]))
                    await self.db.commit()
                    return out
            await self.db.execute(
                text("UPDATE biz_project_member SET status = 1 WHERE id = :id AND status = 0"), {"id": current["id"]}
            )
            retired.append({"appointment_id": current["id"], "member_id": current["member_id"], "role_code": current["role_code"]})
        if data.role_code == "SZ":
            for row in await self._active_appointments(project_id, role_code="SZ"):
                if row["member_id"] == data.member_id:
                    continue
                await self.db.execute(
                    text("UPDATE biz_project_member SET status = 1 WHERE id = :id AND status = 0"), {"id": row["id"]}
                )
                retired.append({"appointment_id": row["id"], "member_id": row["member_id"], "role_code": row["role_code"]})

        appointment_id = await self._create_appointment(project_id, data.member_id, data.role_code, hazard_codes)
        await write_identity_audit(
            self.db,
            event_type="appointment_replace",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            member_id=data.member_id,
            user_id=member["user_id"],
            reason=data.reason,
            detail={
                "project_id": project_id,
                "new_role_code": data.role_code,
                "new_hazard_codes": hazard_codes,
                "retired": retired,
                "new_appointment_id": appointment_id,
            },
        )
        out = await self._member_out(await ProjectMemberCRUD(self.auth, self.db).get_or_404(id=appointment_id))
        await self.db.commit()
        return out

    async def list_project_members(self, project_id: int) -> list[ProjectMemberOutSchema]:
        # 跨租户前置校验：即便他租户 Owner 拥有 project_member_assign，也不得访问非本租户项目
        if not await ProjectCRUD(self.auth, self.db).get(id=project_id):
            raise CustomException(msg="无权访问该项目成员列表", code=RET.FORBIDDEN.code)
        # B-01：Owner 或获 project_member_assign 权限管理员可打开 P-TEN-05 查看本项目任命名单；其余仅在任项目成员可读
        if not await has_any_permission(self.db, {"project_member_assign"}):
            await require_project_role(self.db, project_id)
        appointments = await ProjectMemberCRUD(self.auth, self.db).get_list(search={"project_id": project_id})
        return [await self._member_out(appointment) for appointment in appointments]

    async def disable_project_member(self, project_id: int, appointment_id: int) -> None:
        """卸任（T-08）：项目行锁串行化；任命行保留历史快照，重复卸任幂等。"""
        from sqlalchemy import text

        await require_permission(self.db, "project_member_assign")
        project = await self._lock_project(project_id)
        self._require_project_writable(project["status"], action="项目卸任")
        appointment = await ProjectMemberCRUD(self.auth, self.db).get_or_404(id=appointment_id, msg="任命不存在")
        if appointment.project_id != project_id:
            raise CustomException(msg="任命不属于当前项目", code=RET.NOT_FOUND.code)
        res = await self.db.execute(
            text("UPDATE biz_project_member SET status = 1 WHERE id = :id AND status = 0"), {"id": appointment.id}
        )
        if res.rowcount:
            await write_identity_audit(
                self.db,
                event_type="appointment_disable",
                source="tenant",
                operator_user_id=self.auth.user.id,
                tenant_id=project["tenant_id"],
                member_id=appointment.member_id,
                detail={"project_id": project_id, "appointment_id": appointment.id, "role_code": appointment.role_code},
            )
        await self.db.commit()
