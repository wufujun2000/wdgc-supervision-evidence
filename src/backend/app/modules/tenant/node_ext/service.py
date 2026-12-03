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

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel
from app.modules.platform.node_library.schema import StandardNodeOutSchema
from app.modules.platform.node_library.service import BaselineService
from app.modules.tenant.node_ext.model import BizProjectBaselineLockModel, BizTenantNodeExtModel
from app.modules.tenant.node_ext.schema import (
    AssembledNodeLibrarySchema,
    BaselineLockOutSchema,
    TenantNodeExtCreateSchema,
    TenantNodeExtOutSchema,
)
from app.modules.tenant.project.model import BizProjectModel
from evidence_contract import CATEGORY_BY_VOLUME


class TenantNodeExtService:
    """租户扩展节点服务（方案甲租户侧）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_extension(
        self, tenant_id: int, data: TenantNodeExtCreateSchema, *, base_version_id: int
    ) -> TenantNodeExtOutSchema:
        """创建扩展节点：编号唯一、基线版本必须已发布、册号/类别按编号派生。"""
        version = await self.db.get(PlatNodeBaselineVersionModel, base_version_id)
        if version is None or version.is_deleted:
            raise CustomException(msg=f"平台基线版本不存在: {base_version_id}", code=RET.NOT_FOUND.code)
        if version.status != 1:
            raise CustomException(msg=f"扩展节点须对照已发布基线版本（{version.version_code} 未发布）", code=RET.CONFLICT.code)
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
        await self.db.commit()
        return out

    async def update_extension_duty_role(
        self, tenant_id: int, node_code: str, min_duty_role: str | None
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
        """锁定/换锁基线版本：项目行锁串行化＋显式整数乐观锁 lock_version 冲突检测；不破坏外层托管事务。"""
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
            raise CustomException(msg=f"只能锁定已发布基线版本（{version.version_code} 未发布）", code=RET.CONFLICT.code)
        if not explicit_expected:
            self.db.expire_all()
        active = await self._get_active_lock(tenant_id, project_id, for_update=True)
        current_version = active.lock_version if active is not None else 0
        if current_version != expected_version:
            if not explicit_expected and active is not None and active.baseline_version_id == baseline_version_id:
                out = BaselineLockOutSchema.model_validate(active)
                if commit:
                    await self.db.commit()
                return out
            raise CustomException(
                msg="项目基线锁定已被并发请求变更，请重试", code=RET.CONFLICT.code
            )
        if active is not None:
            if active.baseline_version_id == baseline_version_id:
                out = BaselineLockOutSchema.model_validate(active)
                if commit:
                    await self.db.commit()
                return out
            active.status = 1
            active.replaced_time = datetime.now(UTC)
            await self.db.flush()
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
        return out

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
