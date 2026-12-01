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
from sqlalchemy.ext.asyncio import AsyncSession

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
        duplicated = await self.db.scalar(
            select(BizTenantNodeExtModel.id).where(
                BizTenantNodeExtModel.tenant_id == tenant_id,
                BizTenantNodeExtModel.node_code == data.node_code,
                BizTenantNodeExtModel.is_deleted.is_(False),
            )
        )
        if duplicated is not None:
            raise CustomException(msg=f"扩展节点编号已存在: {data.node_code}", code=RET.DATAEXIST.code)
        volume = data.volume
        ext = BizTenantNodeExtModel(
            tenant_id=tenant_id,
            node_code=data.node_code,
            volume=volume,
            category_code=str(CATEGORY_BY_VOLUME[volume]),
            stage_code=data.stage_code,
            capture_mode=str(data.capture_mode),
            process_name=data.process_name,
            risk_desc=data.risk_desc,
            supervision_duty=data.supervision_duty,
            capture_timing=data.capture_timing,
            capture_content=data.capture_content,
            related_documents=data.related_documents,
            base_version_id=base_version_id,
            status=0,
        )
        self.db.add(ext)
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

    async def _get_active_locks(self, tenant_id: int, project_id: int) -> list[BizProjectBaselineLockModel]:
        """当前生效锁定行（可能多行只用于冲突检测，绝不随机取一）。"""
        return list(
            (
                await self.db.scalars(
                    select(BizProjectBaselineLockModel).where(
                        BizProjectBaselineLockModel.tenant_id == tenant_id,
                        BizProjectBaselineLockModel.project_id == project_id,
                        BizProjectBaselineLockModel.status == 0,
                        BizProjectBaselineLockModel.is_deleted.is_(False),
                    )
                )
            ).all()
        )

    async def _get_active_lock(self, tenant_id: int, project_id: int) -> BizProjectBaselineLockModel | None:
        """锁后当前读：存在多条生效行视为数据冲突（不随机取一掩盖脏数据）。"""
        locks = await self._get_active_locks(tenant_id, project_id)
        if len(locks) > 1:
            raise CustomException(
                msg=f"项目 {project_id} 存在多条生效基线锁定，数据冲突", code=RET.CONFLICT.code
            )
        return locks[0] if locks else None

    async def _lock_project_row(self, tenant_id: int, project_id: int) -> None:
        """项目行锁（锁序第一环）：先锁定真实 BizProjectModel 行，跨租户/不存在统一稳定 404。

        MySQL/PostgreSQL 用 ``SELECT ... FOR UPDATE`` 取得行锁；SQLite 无该语法，
        统一再用「取值不变的 UPDATE」取得写锁（与 ``tenant/project/service.py`` 同法），
        这样并发换锁在三种方言下都被串行化。
        """
        conditions = (
            BizProjectModel.id == project_id,
            BizProjectModel.tenant_id == tenant_id,
            BizProjectModel.is_deleted.is_(False),
        )
        if self.db.get_bind().dialect.name != "sqlite":
            locked = await self.db.scalar(select(BizProjectModel.id).where(*conditions).with_for_update())
            if locked is None:
                raise CustomException(msg=f"项目不存在或不属于当前租户: {project_id}", code=RET.NOT_FOUND.code)
        result = await self.db.execute(update(BizProjectModel).where(*conditions).values(status=BizProjectModel.status))
        if result.rowcount != 1:
            raise CustomException(msg=f"项目不存在或不属于当前租户: {project_id}", code=RET.NOT_FOUND.code)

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

    async def lock(self, tenant_id: int, project_id: int, baseline_version_id: int) -> BaselineLockOutSchema:
        """锁定/换锁基线版本：项目行锁串行化，锁后复查生效行；换版追加历史行，绝不复活旧行。"""
        started_at = datetime.now(UTC)
        await self._lock_project_row(tenant_id, project_id)
        version = await self.db.get(PlatNodeBaselineVersionModel, baseline_version_id)
        if version is None or version.is_deleted:
            raise CustomException(msg=f"平台基线版本不存在: {baseline_version_id}", code=RET.NOT_FOUND.code)
        if version.status != 1:
            raise CustomException(msg=f"只能锁定已发布基线版本（{version.version_code} 未发布）", code=RET.CONFLICT.code)
        active = await self._get_active_lock(tenant_id, project_id)
        if active is not None:
            if active.baseline_version_id == baseline_version_id:
                # 同版本重复锁定幂等；但先结束已获得的行锁事务，避免调用方悬挂写事务
                out = BaselineLockOutSchema.model_validate(active)
                await self.db.commit()
                return out
            locked_time = active.locked_time
            if locked_time is not None:
                if locked_time.tzinfo is None:
                    locked_time = locked_time.replace(tzinfo=UTC)
                if locked_time >= started_at:
                    # 当前生效行由并发请求在本次请求开始后写入：串行化后若直接替换会静默覆盖并发意图
                    raise CustomException(
                        msg="项目基线锁定已被并发请求变更，请重试", code=RET.CONFLICT.code
                    )
            active.status = 1
            active.replaced_time = datetime.now(UTC)
            await self.db.flush()
        lock = BizProjectBaselineLockModel(
            tenant_id=tenant_id, project_id=project_id, baseline_version_id=baseline_version_id, status=0
        )
        self.db.add(lock)
        await self.db.flush()
        out = BaselineLockOutSchema.model_validate(lock)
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
