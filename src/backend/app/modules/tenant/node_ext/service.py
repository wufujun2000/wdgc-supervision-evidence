"""租户扩展节点与项目基线锁定服务（ADR-002 D-6 方案甲落地）。

- 扩展节点：租户自维护、自标 V/P，平台不审核；仅本租户可见；创建时记录对照的
  已发布基线版本（base_version_id）供升级差异比对；E 命名空间与平台序号隔离，
  基线升级不会产生编号冲突。
- 项目锁版本：采集任务消费「项目锁定版本＋本租户启用扩展」；基线发布新版不静默
  改写已锁项目，换版经 relock 显式完成并保留历史锁定记录（证据可追溯当时节点快照）。
- 权限说明：B2/B3 控制器接入时叠加租户权限与项目上下文校验；本服务只管领域规则，
  tenant_id 一律由调用方（租户上下文）显式传入。
"""

from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext, cleared_tenant_context
from app.core.tenant_permission import has_any_permission, require_permission, require_project_role
from app.modules.platform.member.service import write_identity_audit
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
from app.modules.platform.node_library.schema import BaselineVersionOutSchema, StandardNodeOutSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.tenant.node_ext.model import BizProjectBaselineLockModel, BizTenantNodeExtModel
from app.modules.tenant.node_ext.schema import (
    AssembledNodeLibrarySchema,
    BaselineLockDetailOutSchema,
    BaselineLockOutSchema,
    BaselineNodeDiffItemSchema,
    ProjectBaselineDiffOutSchema,
    ProjectBaselineLockSummaryOutSchema,
    ProjectBaselineRelockOutSchema,
    ProjectBaselineRelockSchema,
    ProjectSelectableNodeCatalogOutSchema,
    ProjectSelectableNodeItemSchema,
    TenantNodeExtApiCreateSchema,
    TenantNodeExtCreateSchema,
    TenantNodeExtOutSchema,
)
from app.modules.tenant.project.model import BizProjectMemberHazardModel, BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project_node.model import BizProjectNodeModel
from evidence_contract import CATEGORY_BY_VOLUME, can_role_satisfy_duty


class TenantNodeExtService:
    """租户扩展节点服务（方案甲租户侧）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_extension(
        self, tenant_id: int, data: TenantNodeExtCreateSchema, *, base_version_id: int, commit: bool = True
    ) -> TenantNodeExtOutSchema:
        """创建扩展节点：编号唯一、基线版本必须已发布、册号/类别按编号派生。"""
        with cleared_tenant_context():
            version = await self.db.get(PlatNodeBaselineVersionModel, base_version_id)
        if version is None or version.is_deleted:
            raise CustomException(msg=f"平台基线版本不存在: {base_version_id}", code=RET.NOT_FOUND.code)
        if version.status != 1:
            raise CustomException(
                msg=f"扩展节点须对照已发布基线版本（{version.version_code} 未发布或已归档）",
                code=RET.CONFLICT.code,
            )
        duplicated = (
            await self.db.execute(
                select(BizTenantNodeExtModel.id, BizTenantNodeExtModel.is_deleted).where(
                    BizTenantNodeExtModel.tenant_id == tenant_id,
                    BizTenantNodeExtModel.node_code == data.node_code,
                )
            )
        ).first()
        if duplicated is not None:
            if duplicated.is_deleted:
                raise CustomException(
                    msg=f"扩展节点编号 {data.node_code} 已被历史删除行保留占用，请使用新编号",
                    code=RET.DATAEXIST.code,
                )
            raise CustomException(msg=f"扩展节点编号已存在: {data.node_code}", code=RET.DATAEXIST.code)
        volume = data.volume
        ext = BizTenantNodeExtModel(
            tenant_id=tenant_id,
            node_code=data.node_code,
            volume=volume,
            category_code=str(CATEGORY_BY_VOLUME[volume]),
            stage_code=data.stage_code,
            capture_mode=str(data.capture_mode),
            min_duty_role=str(data.min_duty_role) if data.min_duty_role else None,
            process_name=data.process_name,
            risk_desc=data.risk_desc,
            supervision_duty=data.supervision_duty,
            capture_timing=data.capture_timing,
            capture_content=data.capture_content,
            related_documents=data.related_documents,
            base_version_id=base_version_id,
            status=0,
        )
        try:
            async with self.db.begin_nested():
                self.db.add(ext)
                await self.db.flush()
        except IntegrityError as exc:
            raise CustomException(msg=f"扩展节点编号已存在: {data.node_code}", code=RET.DATAEXIST.code) from exc
        out = TenantNodeExtOutSchema.model_validate(ext)
        if commit:
            await self.db.commit()
        return out

    async def update_extension_duty_role(
        self, tenant_id: int, node_code: str, min_duty_role: str | None, *, commit: bool = True
    ) -> TenantNodeExtOutSchema:
        """租户手标扩展节点最低履职角色（SA/SP/SZ，系统不推导）。"""
        if min_duty_role is not None and min_duty_role not in {"SA", "SP", "SZ"}:
            raise CustomException(msg=f"最低履职角色仅允许 SA/SP/SZ: {min_duty_role!r}", code=RET.ERROR.code)
        ext = (
            await self.db.execute(
                select(BizTenantNodeExtModel).where(
                    BizTenantNodeExtModel.tenant_id == tenant_id,
                    BizTenantNodeExtModel.node_code == node_code,
                    BizTenantNodeExtModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if ext is None:
            raise CustomException(msg=f"扩展节点不存在: {node_code}", code=RET.NOT_FOUND.code)
        ext.min_duty_role = min_duty_role
        await self.db.flush()
        out = TenantNodeExtOutSchema.model_validate(ext)
        if commit:
            await self.db.commit()
        return out

    async def list_extensions(self, tenant_id: int, *, include_disabled: bool = False) -> list[BizTenantNodeExtModel]:
        stmt = select(BizTenantNodeExtModel).where(
            BizTenantNodeExtModel.tenant_id == tenant_id, BizTenantNodeExtModel.is_deleted.is_(False)
        )
        if not include_disabled:
            stmt = stmt.where(BizTenantNodeExtModel.status == 0)
        stmt = stmt.order_by(BizTenantNodeExtModel.volume, BizTenantNodeExtModel.node_code)
        return list((await self.db.scalars(stmt)).all())


class ProjectBaselineLockService:
    """项目基线版本锁定服务（采集任务版本锚点）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _get_active_locks(
        self, tenant_id: int, project_id: int, *, for_update: bool = False
    ) -> list[BizProjectBaselineLockModel]:
        """当前生效锁定行（可能多行只用于冲突检测，绝不随机取一）。"""
        stmt = select(BizProjectBaselineLockModel).where(
            BizProjectBaselineLockModel.tenant_id == tenant_id,
            BizProjectBaselineLockModel.project_id == project_id,
            BizProjectBaselineLockModel.status == 0,
            BizProjectBaselineLockModel.is_deleted.is_(False),
        )
        if for_update and self.db.get_bind().dialect.name != "sqlite":
            stmt = stmt.with_for_update()
        return list((await self.db.scalars(stmt)).all())

    async def _get_active_lock(
        self, tenant_id: int, project_id: int, *, for_update: bool = False
    ) -> BizProjectBaselineLockModel | None:
        """锁后当前读：存在多条生效行视为数据冲突（不随机取一掩盖脏数据）。"""
        locks = await self._get_active_locks(tenant_id, project_id, for_update=for_update)
        if len(locks) > 1:
            raise CustomException(
                msg=f"项目 {project_id} 存在多条生效基线锁定，数据冲突", code=RET.CONFLICT.code
            )
        return locks[0] if locks else None

    async def _lock_project_row(self, tenant_id: int, project_id: int) -> int:
        """项目行锁（锁序第一环）：先锁定真实 BizProjectModel 行，返回当前项目状态。"""
        conditions = (
            BizProjectModel.id == project_id,
            BizProjectModel.tenant_id == tenant_id,
            BizProjectModel.is_deleted.is_(False),
        )
        if self.db.get_bind().dialect.name != "sqlite":
            project_status = await self.db.scalar(select(BizProjectModel.status).where(*conditions).with_for_update())
            if project_status is None:
                raise CustomException(msg=f"项目不存在或不属于当前租户: {project_id}", code=RET.NOT_FOUND.code)
        result = await self.db.execute(update(BizProjectModel).where(*conditions).values(status=BizProjectModel.status))
        if result.rowcount != 1:
            raise CustomException(msg=f"项目不存在或不属于当前租户: {project_id}", code=RET.NOT_FOUND.code)
        project_status = await self.db.scalar(select(BizProjectModel.status).where(*conditions))
        if project_status is None:
            raise CustomException(msg=f"项目不存在或不属于当前租户: {project_id}", code=RET.NOT_FOUND.code)
        return int(project_status)

    async def _require_project(self, tenant_id: int, project_id: int) -> None:
        """只读校验项目归属当前租户（装配路径不写库，不额外加行锁）。"""
        project_id_found = await self.db.scalar(
            select(BizProjectModel.id).where(
                BizProjectModel.id == project_id,
                BizProjectModel.tenant_id == tenant_id,
                BizProjectModel.is_deleted.is_(False),
            )
        )
        if project_id_found is None:
            raise CustomException(msg=f"项目不存在或不属于当前租户: {project_id}", code=RET.NOT_FOUND.code)

    async def lock(
        self,
        tenant_id: int,
        project_id: int,
        baseline_version_id: int,
        *,
        expected_lock_version: int | None = None,
        commit: bool = True,
    ) -> BaselineLockOutSchema:
        """锁定/换锁基线版本：返回当前生效锁定快照（兼容既有调用方）。"""
        out, _prev, _changed = await self.lock_with_status(
            tenant_id,
            project_id,
            baseline_version_id,
            expected_lock_version=expected_lock_version,
            commit=commit,
        )
        return out

    async def lock_with_status(
        self,
        tenant_id: int,
        project_id: int,
        baseline_version_id: int,
        *,
        expected_lock_version: int | None = None,
        commit: bool = True,
    ) -> tuple[BaselineLockOutSchema, int | None, bool]:
        """锁定/换锁基线版本：项目行锁串行化＋锁内返回 (锁快照, 原版本ID, 是否发生真实切换)。"""
        if expected_lock_version is not None and expected_lock_version < 0:
            raise CustomException(msg="非法乐观锁版本号", code=RET.DATAERR.code)
        if expected_lock_version is None:
            pre_lock_active = await self._get_active_lock(tenant_id, project_id)
            expected_version = pre_lock_active.lock_version if pre_lock_active is not None else 0
            explicit_expected = False
        else:
            expected_version = expected_lock_version
            explicit_expected = True

        project_status = await self._lock_project_row(tenant_id, project_id)
        if project_status in (1, 3):  # 1:已停工 3:已竣工
            raise CustomException(
                msg="项目处于已停工或已竣工状态，禁止变更基线版本锁定",
                code=RET.CONFLICT.code,
                error_code=error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS,
            )
        version = await self.db.get(PlatNodeBaselineVersionModel, baseline_version_id)
        if version is None or version.is_deleted:
            raise CustomException(msg=f"平台基线版本不存在: {baseline_version_id}", code=RET.NOT_FOUND.code)
        if version.status != 1:
            raise CustomException(
                msg=f"只能锁定已发布基线版本（{version.version_code} 未发布或已归档）",
                code=RET.CONFLICT.code,
            )
        if not explicit_expected:
            self.db.expire_all()
        active = await self._get_active_lock(tenant_id, project_id, for_update=True)
        current_version = active.lock_version if active is not None else 0
        if current_version != expected_version:
            if not explicit_expected and active is not None and active.baseline_version_id == baseline_version_id:
                out = BaselineLockOutSchema.model_validate(active)
                if commit:
                    await self.db.commit()
                return out, active.baseline_version_id, False
            raise CustomException(
                msg="项目基线锁定已被并发请求变更，请重试", code=RET.CONFLICT.code
            )
        if active is not None:
            if active.baseline_version_id == baseline_version_id:
                out = BaselineLockOutSchema.model_validate(active)
                if commit:
                    await self.db.commit()
                return out, active.baseline_version_id, False
            previous_version_id: int | None = active.baseline_version_id
            active.status = 1
            active.replaced_time = datetime.now(UTC)
            await self.db.flush()
        else:
            previous_version_id = None
        lock = BizProjectBaselineLockModel(
            tenant_id=tenant_id,
            project_id=project_id,
            baseline_version_id=baseline_version_id,
            lock_version=current_version + 1,
            status=0,
        )
        try:
            async with self.db.begin_nested():
                self.db.add(lock)
                await self.db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="项目基线锁定已被并发请求变更，请重试", code=RET.CONFLICT.code) from exc
        out = BaselineLockOutSchema.model_validate(lock)
        if commit:
            await self.db.commit()
        return out, previous_version_id, True

    async def assemble_project_nodes(self, tenant_id: int, project_id: int) -> AssembledNodeLibrarySchema:
        """采集装配（D-6）：项目锁定版本启用节点 ∪ 本租户启用扩展；项目必须属于当前租户。"""
        await self._require_project(tenant_id, project_id)
        active = await self._get_active_lock(tenant_id, project_id)
        if active is None:
            raise CustomException(msg=f"项目 {project_id} 未锁定基线版本，无法装配采集节点", code=RET.CONFLICT.code)
        version = await self.db.get(PlatNodeBaselineVersionModel, active.baseline_version_id)
        if version is None:  # RESTRICT 外键下不可达，防御性兜底
            raise CustomException(msg="锁定的基线版本不存在", code=RET.NOT_FOUND.code)
        standard_nodes = await BaselineService(self.db).list_nodes(version.id)
        extensions = await TenantNodeExtService(self.db).list_extensions(tenant_id)
        return AssembledNodeLibrarySchema(
            project_id=project_id,
            baseline_version_id=version.id,
            baseline_version_code=version.version_code,
            standard_nodes=[StandardNodeOutSchema.model_validate(node) for node in standard_nodes],
            extension_nodes=[TenantNodeExtOutSchema.model_validate(ext) for ext in extensions],
        )


class TenantProjectBaselineService:
    """租户侧项目基线锁定查询、差异比对与换锁（relock）业务服务（DEC-005 §五）。"""

    _RELOCK_NOTE = "基线换锁严格仅作用于换锁后新选加的项目节点，既有项目节点快照保持不变。"

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @staticmethod
    def _require_tenant_id() -> int:
        return TenantRequestContext.require_tenant_id()

    async def _require_project(self, tenant_id: int, project_id: int) -> BizProjectModel:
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

    async def _require_read_access(self, project_id: int) -> None:
        if not await has_any_permission(self.db, {"project_manage", "tenant_node_ext_manage", "tenant_evidence_export"}):
            await require_project_role(self.db, project_id)

    async def _count_existing_nodes(self, tenant_id: int, project_id: int) -> int:
        count = await self.db.scalar(
            select(func.count(BizProjectNodeModel.id)).where(
                BizProjectNodeModel.tenant_id == tenant_id,
                BizProjectNodeModel.project_id == project_id,
                BizProjectNodeModel.is_deleted.is_(False),
            )
        )
        return int(count or 0)

    async def _load_version_map(self, version_ids: set[int]) -> dict[int, PlatNodeBaselineVersionModel]:
        if not version_ids:
            return {}
        with cleared_tenant_context():
            rows = (
                await self.db.scalars(
                    select(PlatNodeBaselineVersionModel).where(PlatNodeBaselineVersionModel.id.in_(version_ids))
                )
            ).all()
        return {row.id: row for row in rows}

    @staticmethod
    def _to_detail(
        lock: BizProjectBaselineLockModel | BaselineLockOutSchema,
        version_map: dict[int, PlatNodeBaselineVersionModel],
    ) -> BaselineLockDetailOutSchema:
        ver = version_map.get(lock.baseline_version_id)
        return BaselineLockDetailOutSchema(
            id=lock.id,
            project_id=lock.project_id,
            baseline_version_id=lock.baseline_version_id,
            lock_version=lock.lock_version,
            status=lock.status,
            locked_time=lock.locked_time,
            replaced_time=lock.replaced_time,
            baseline_version_code=ver.version_code if ver else f"v#{lock.baseline_version_id}",
            baseline_version_name=ver.name if ver else "",
        )

    async def list_published_versions(self, project_id: int) -> list[BaselineVersionOutSchema]:
        """列出可供本项目锁定/换锁的已发布平台标准基线版本。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(tenant_id, project_id)
        await self._require_read_access(project_id)
        with cleared_tenant_context():
            versions = await BaselineService(self.db).list_versions()
        return [item for item in versions if item.status == 1]

    async def get_lock_summary(self, project_id: int) -> ProjectBaselineLockSummaryOutSchema:
        """查询项目当前锁定基线与历史换锁台账。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(tenant_id, project_id)
        await self._require_read_access(project_id)

        locks = list(
            (
                await self.db.scalars(
                    select(BizProjectBaselineLockModel)
                    .where(
                        BizProjectBaselineLockModel.tenant_id == tenant_id,
                        BizProjectBaselineLockModel.project_id == project_id,
                        BizProjectBaselineLockModel.is_deleted.is_(False),
                    )
                    .order_by(BizProjectBaselineLockModel.lock_version.desc())
                )
            ).all()
        )
        version_map = await self._load_version_map({row.baseline_version_id for row in locks})
        details = [self._to_detail(row, version_map) for row in locks]
        active = next((item for item in details if item.status == 0), None)
        existing_node_count = await self._count_existing_nodes(tenant_id, project_id)
        return ProjectBaselineLockSummaryOutSchema(
            project_id=project_id,
            active=active,
            history=details,
            existing_node_count=existing_node_count,
        )

    async def diff_target_version(self, project_id: int, target_version_id: int) -> ProjectBaselineDiffOutSchema:
        """比对项目当前锁定版本与目标已发布基线版本差异（只读辅助决策）。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(tenant_id, project_id)
        await self._require_read_access(project_id)

        with cleared_tenant_context():
            target_ver = await self.db.get(PlatNodeBaselineVersionModel, target_version_id)
            if target_ver is None or target_ver.is_deleted:
                raise CustomException(msg=f"平台基线版本不存在: {target_version_id}", code=RET.NOT_FOUND.code)
            if target_ver.status != 1:
                raise CustomException(
                    msg=f"只能对比已发布基线版本（{target_ver.version_code} 未发布或已归档）",
                    code=RET.CONFLICT.code,
                )
            target_nodes = await BaselineService(self.db).list_nodes(target_ver.id)

        active = await ProjectBaselineLockService(self.db)._get_active_lock(tenant_id, project_id)
        current_ver: PlatNodeBaselineVersionModel | None = None
        current_nodes = []
        if active is not None:
            with cleared_tenant_context():
                current_ver = await self.db.get(PlatNodeBaselineVersionModel, active.baseline_version_id)
                if current_ver is not None:
                    current_nodes = await BaselineService(self.db).list_nodes(current_ver.id)

        cur_by_code = {n.node_code: n for n in current_nodes}
        tgt_by_code = {n.node_code: n for n in target_nodes}

        added: list[BaselineNodeDiffItemSchema] = []
        removed: list[BaselineNodeDiffItemSchema] = []
        changed: list[BaselineNodeDiffItemSchema] = []

        for code, node in tgt_by_code.items():
            if code not in cur_by_code:
                added.append(
                    BaselineNodeDiffItemSchema(
                        node_code=node.node_code,
                        category_code=node.category_code,
                        stage_code=node.stage_code,
                        capture_mode=node.capture_mode,
                        min_duty_role=node.min_duty_role,
                        process_name=node.process_name,
                    )
                )
                continue
            prev = cur_by_code[code]
            diff_fields: list[str] = []
            for field_name in ("min_duty_role", "capture_mode", "process_name", "stage_code", "category_code"):
                if getattr(prev, field_name) != getattr(node, field_name):
                    diff_fields.append(field_name)
            if diff_fields:
                changed.append(
                    BaselineNodeDiffItemSchema(
                        node_code=node.node_code,
                        category_code=node.category_code,
                        stage_code=node.stage_code,
                        capture_mode=node.capture_mode,
                        min_duty_role=node.min_duty_role,
                        process_name=node.process_name,
                        changed_fields=diff_fields,
                        previous_min_duty_role=prev.min_duty_role,
                        previous_capture_mode=prev.capture_mode,
                        previous_process_name=prev.process_name,
                    )
                )

        for code, prev in cur_by_code.items():
            if code not in tgt_by_code:
                removed.append(
                    BaselineNodeDiffItemSchema(
                        node_code=prev.node_code,
                        category_code=prev.category_code,
                        stage_code=prev.stage_code,
                        capture_mode=prev.capture_mode,
                        min_duty_role=prev.min_duty_role,
                        process_name=prev.process_name,
                    )
                )

        existing_rows = list(
            (
                await self.db.scalars(
                    select(BizProjectNodeModel.node_code).where(
                        BizProjectNodeModel.tenant_id == tenant_id,
                        BizProjectNodeModel.project_id == project_id,
                        BizProjectNodeModel.is_deleted.is_(False),
                    )
                )
            ).all()
        )
        affected_codes = sorted(
            {c for c in existing_rows if c in {n.node_code for n in removed} or c in {n.node_code for n in changed}}
        )

        return ProjectBaselineDiffOutSchema(
            project_id=project_id,
            current_version_id=current_ver.id if current_ver else None,
            current_version_code=current_ver.version_code if current_ver else None,
            target_version_id=target_ver.id,
            target_version_code=target_ver.version_code,
            added_nodes=added,
            removed_nodes=removed,
            changed_nodes=changed,
            existing_node_count=len(existing_rows),
            affected_existing_node_codes=affected_codes,
        )

    async def relock_project(
        self, project_id: int, data: ProjectBaselineRelockSchema
    ) -> ProjectBaselineRelockOutSchema:
        """为筹备中/在监项目切换锁定基线版本；严格仅作用于换锁后新选加节点，不改存量节点快照。"""
        await require_permission(self.db, "tenant_node_ext_manage")
        tenant_id = self._require_tenant_id()
        await self._require_project(tenant_id, project_id)

        lock_svc = ProjectBaselineLockService(self.db)
        new_lock, previous_version_id, changed = await lock_svc.lock_with_status(
            tenant_id,
            project_id,
            data.baseline_version_id,
            expected_lock_version=data.expected_lock_version,
            commit=False,
        )
        existing_node_count = await self._count_existing_nodes(tenant_id, project_id)
        version_map = await self._load_version_map({new_lock.baseline_version_id})

        if changed:
            await write_identity_audit(
                self.db,
                event_type="project_baseline_relock",
                source="tenant",
                operator_user_id=self.auth.user.id,
                tenant_id=tenant_id,
                reason=data.reason,
                detail={
                    "project_id": project_id,
                    "previous_baseline_version_id": previous_version_id,
                    "new_baseline_version_id": new_lock.baseline_version_id,
                    "lock_version": new_lock.lock_version,
                    "existing_node_count": existing_node_count,
                },
            )

        out = ProjectBaselineRelockOutSchema(
            lock=self._to_detail(new_lock, version_map),
            previous_baseline_version_id=previous_version_id,
            changed=changed,
            existing_node_count=existing_node_count,
            note=self._RELOCK_NOTE,
        )
        await self.db.commit()
        return out

    async def list_selectable_node_catalog(
        self,
        project_id: int,
        *,
        category_code: str | None = None,
        stage_code: str | None = None,
        capture_mode: str | None = None,
        node_source: str | None = None,
        keyword: str | None = None,
        only_selectable: bool = False,
    ) -> ProjectSelectableNodeCatalogOutSchema:
        """项目级选加目录只读接口（T-0036 DoD #7）：复用 assemble_project_nodes 并按角色裁剪。"""
        tenant_id = self._require_tenant_id()
        await self._require_project(tenant_id, project_id)
        appointment = await require_project_role(self.db, project_id)
        actor_role = appointment.role_code
        bound_hazards: set[str] = set()
        if actor_role == "SP":
            bound_hazards = set(
                (
                    await self.db.execute(
                        select(BizProjectMemberHazardModel.hazard_code).where(
                            BizProjectMemberHazardModel.tenant_id == tenant_id,
                            BizProjectMemberHazardModel.project_member_id == appointment.id,
                            BizProjectMemberHazardModel.is_deleted.is_(False),
                        )
                    )
                )
                .scalars()
                .all()
            )

        with cleared_tenant_context():
            assembled = await ProjectBaselineLockService(self.db).assemble_project_nodes(tenant_id, project_id)
            std_ids = [n.id for n in assembled.standard_nodes]
            std_meta_map: dict[int, tuple[str | None, str | None]] = {}
            if std_ids:
                meta_rows = (
                    await self.db.execute(
                        select(
                            PlatStandardNodeModel.id,
                            PlatStandardNodeModel.risk_desc,
                            PlatStandardNodeModel.sub_table_group,
                        ).where(PlatStandardNodeModel.id.in_(std_ids))
                    )
                ).all()
                std_meta_map = {int(r[0]): (r[1], r[2]) for r in meta_rows}

        ext_ids = [e.id for e in assembled.extension_nodes]
        ext_risk_map: dict[int, str | None] = {}
        if ext_ids:
            ext_rows = (
                await self.db.execute(
                    select(BizTenantNodeExtModel.id, BizTenantNodeExtModel.risk_desc).where(
                        BizTenantNodeExtModel.tenant_id == tenant_id,
                        BizTenantNodeExtModel.id.in_(ext_ids),
                    )
                )
            ).all()
            ext_risk_map = {int(r[0]): r[1] for r in ext_rows}

        def _visible_and_selectable(cat: str, min_duty: str | None) -> tuple[bool, bool]:
            if actor_role == "SZ":
                return True, bool(min_duty)
            if actor_role == "SP":
                if cat not in bound_hazards:
                    return False, False
                return True, bool(min_duty and can_role_satisfy_duty("SP", min_duty))
            if actor_role == "SA":
                if min_duty != "SA":
                    return False, False
                return True, True
            return False, False

        kw = keyword.strip().lower() if keyword and keyword.strip() else None
        items: list[ProjectSelectableNodeItemSchema] = []

        for std in assembled.standard_nodes:
            vis, sel = _visible_and_selectable(std.category_code, std.min_duty_role)
            if not vis:
                continue
            risk_desc, sub_table_group = std_meta_map.get(std.id, (None, None))
            items.append(
                ProjectSelectableNodeItemSchema(
                    node_source="baseline",
                    standard_node_id=std.id,
                    tenant_node_ext_id=None,
                    node_code=std.node_code,
                    category_code=std.category_code,
                    stage_code=std.stage_code,
                    capture_mode=std.capture_mode,
                    min_duty_role=std.min_duty_role,
                    process_name=std.process_name,
                    risk_desc=risk_desc,
                    sub_table_group=sub_table_group,
                    selectable=sel,
                )
            )

        for ext in assembled.extension_nodes:
            vis, sel = _visible_and_selectable(ext.category_code, ext.min_duty_role)
            if not vis:
                continue
            items.append(
                ProjectSelectableNodeItemSchema(
                    node_source="ext",
                    standard_node_id=None,
                    tenant_node_ext_id=ext.id,
                    node_code=ext.node_code,
                    category_code=ext.category_code,
                    stage_code=ext.stage_code,
                    capture_mode=ext.capture_mode,
                    min_duty_role=ext.min_duty_role,
                    process_name=ext.process_name,
                    risk_desc=ext_risk_map.get(ext.id),
                    sub_table_group=None,
                    selectable=sel,
                )
            )

        filtered: list[ProjectSelectableNodeItemSchema] = []
        for item in items:
            if category_code and item.category_code != category_code:
                continue
            if stage_code and item.stage_code != stage_code:
                continue
            if capture_mode and item.capture_mode != capture_mode:
                continue
            if node_source and item.node_source != node_source:
                continue
            if only_selectable and not item.selectable:
                continue
            if kw and kw not in item.node_code.lower() and kw not in item.process_name.lower():
                continue
            filtered.append(item)

        filtered.sort(key=lambda x: (x.category_code, 0 if x.node_source == "baseline" else 1, x.node_code))
        return ProjectSelectableNodeCatalogOutSchema(
            project_id=project_id,
            baseline_version_id=assembled.baseline_version_id,
            baseline_version_code=assembled.baseline_version_code,
            actor_role=actor_role,
            items=filtered,
        )


class TenantNodeExtApiService:
    """租户扩展节点 REST 控制器编排服务（统一校验 tenant_node_ext_manage 并写审计）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def list_extensions(self, *, include_disabled: bool = False) -> list[TenantNodeExtOutSchema]:
        tenant_id = TenantRequestContext.require_tenant_id()
        if include_disabled:
            await require_permission(self.db, "tenant_node_ext_manage")
        elif not await has_any_permission(
            self.db, {"tenant_node_ext_manage", "project_manage", "tenant_evidence_export"}
        ):
            context = TenantRequestContext.get()
            if context is None or context.member_id is None:
                raise CustomException(msg="缺少租户成员上下文", code=RET.FORBIDDEN.code)
            has_appt = await self.db.scalar(
                select(BizProjectMemberModel.id)
                .where(
                    BizProjectMemberModel.tenant_id == tenant_id,
                    BizProjectMemberModel.member_id == context.member_id,
                    BizProjectMemberModel.status == 0,
                    BizProjectMemberModel.is_deleted.is_(False),
                )
                .limit(1)
            )
            if has_appt is None:
                raise CustomException(msg="缺少租户扩展节点查阅权限", code=RET.FORBIDDEN.code)

        rows = await TenantNodeExtService(self.db).list_extensions(tenant_id, include_disabled=include_disabled)
        return [TenantNodeExtOutSchema.model_validate(row) for row in rows]

    async def create_extension(self, data: TenantNodeExtApiCreateSchema) -> TenantNodeExtOutSchema:
        await require_permission(self.db, "tenant_node_ext_manage")
        tenant_id = TenantRequestContext.require_tenant_id()
        out = await TenantNodeExtService(self.db).create_extension(
            tenant_id, data, base_version_id=data.base_version_id, commit=False
        )
        await write_identity_audit(
            self.db,
            event_type="tenant_node_ext_create",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={
                "ext_id": out.id,
                "node_code": out.node_code,
                "capture_mode": out.capture_mode,
                "min_duty_role": out.min_duty_role,
                "base_version_id": out.base_version_id,
            },
        )
        await self.db.commit()
        return out

    async def update_duty_role(self, node_code: str, min_duty_role: str | None) -> TenantNodeExtOutSchema:
        await require_permission(self.db, "tenant_node_ext_manage")
        tenant_id = TenantRequestContext.require_tenant_id()
        out = await TenantNodeExtService(self.db).update_extension_duty_role(
            tenant_id, node_code, min_duty_role, commit=False
        )
        await write_identity_audit(
            self.db,
            event_type="tenant_node_ext_duty_role",
            source="tenant",
            operator_user_id=self.auth.user.id,
            tenant_id=tenant_id,
            detail={"ext_id": out.id, "node_code": out.node_code, "min_duty_role": out.min_duty_role},
        )
        await self.db.commit()
        return out
