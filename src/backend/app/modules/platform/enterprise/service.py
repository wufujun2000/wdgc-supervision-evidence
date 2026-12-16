"""企业租户开通服务（平台域，仅超管）。

冻结必须清退该租户全部绑定用户的 Redis 会话（USER_SESSION/ACCESS/REFRESH 全套键），
配合 H-02 认证实时校验，做到「冻结即失效」。
"""

import uuid

from redis.asyncio.client import Redis
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.base_schema import AuthSchema, PageResultSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.tenant_context import cleared_tenant_context
from app.core.tenant_permission import PLATFORM_OWNER_TRANSFER_PERMISSION
from app.modules.platform.member.crud import MemberCRUD
from app.modules.platform.member.service import (
    SINGLE_ACTIVE_CONFLICT_MSG,
    ensure_not_platform_account,
    execute_owner_transfer,
    for_update_suffix,
    purge_user_sessions,
    write_identity_audit,
)
from app.modules.system.user.crud import UserCRUD
from app.modules.tenant.member.model import BizTenantMemberModel
from app.utils.common_util import search_to_dict

from .crud import EnterpriseCRUD
from .schema import EnterpriseCreateSchema, EnterpriseOutSchema, EnterpriseProvisionOutSchema, EnterpriseQueryParam, EnterpriseUpdateSchema


class EnterpriseService:
    """企业租户开通服务：创建（可带管理员绑定）/分页/详情/更新/冻结/解冻/绑定管理。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    def _require_superadmin(self) -> None:
        if not self.auth.user.is_superuser:
            raise CustomException(msg="仅平台管理员可操作", code=RET.FORBIDDEN.code)

    def _require_read_permission(self) -> None:
        if self.auth.user.is_superuser or PLATFORM_OWNER_TRANSFER_PERMISSION in self.auth.permissions:
            return
        raise CustomException(msg="仅平台管理员或所有权移交专员可读取", code=RET.FORBIDDEN.code)

    async def create(self, data: EnterpriseCreateSchema, redis: Redis) -> EnterpriseProvisionOutSchema:
        """开通租户（ADR-001）：同事务完成企业＋首名成员＋唯一 Owner＋审计，失败整体回滚。

        DEC-002 入口①：绑定已有账号须过「在职单企业唯一校验」（账号行锁＋锁后复查），
        冲突则整笔开通事务失败回滚，严禁生成无拥有者企业。
        """
        self._require_superadmin()
        purge_ids: set[int] = set()
        with cleared_tenant_context():
            crud = EnterpriseCRUD(self.auth, self.db)

            admin_user = None
            if data.admin_user_id is not None:
                admin_user = await UserCRUD(self.auth, self.db).get(id=data.admin_user_id)
                if not admin_user:
                    raise CustomException(msg="绑定用户不存在", code=RET.NOT_FOUND.code)
                await ensure_not_platform_account(self.db, admin_user.id, is_superuser=admin_user.is_superuser)
                if admin_user.status != 0:
                    raise CustomException(msg="绑定账号已停用，不能成为企业拥有者", code=RET.FORBIDDEN.code)
                from app.modules.platform.member.service import ensure_single_active_membership

                await ensure_single_active_membership(self.db, data.admin_user_id)

            enterprise_code = data.enterprise_code or f"ENT-{uuid.uuid4().hex[:8].upper()}"
            if await crud.get(enterprise_code=enterprise_code):
                raise CustomException(msg="企业编码已存在", code=RET.DATAEXIST.code)
            if data.credit_code and await crud.get(credit_code=data.credit_code):
                raise CustomException(msg="统一社会信用代码已存在", code=RET.DATAEXIST.code)

            enterprise = await crud.create(
                data={
                    "enterprise_code": enterprise_code,
                    "name": data.name,
                    "credit_code": data.credit_code,
                    "description": data.description,
                    "status": 1,
                }
            )

            admin_user_id = data.admin_user_id
            admin_username: str | None = None
            admin_initial_password: str | None = None
            if data.admin_account:
                # 一步开通：先建账号再建成员；username 重复等任何失败都在请求事务内整体回滚
                from app.modules.platform.member.service import create_login_account

                new_user, admin_initial_password = await create_login_account(self.auth, self.db, data.admin_account)
                admin_user_id = new_user.id
                admin_username = new_user.username
            from app.modules.platform.member.service import generate_tenant_emp_no

            emp_no = await generate_tenant_emp_no(self.db, enterprise.id)
            # ADR-001：首名成员＋唯一 Owner＋开通审计（任一步失败整体回滚，不留无 Owner 可用租户）
            try:
                async with self.db.begin_nested():
                    member = await MemberCRUD(self.auth, self.db).create(
                        data={"tenant_id": enterprise.id, "user_id": admin_user_id, "emp_no": emp_no, "status": 0}
                    )
            except IntegrityError as exc:
                if "uq_biz_tenant_member_active_user_guard" in str(exc):
                    raise CustomException(
                        msg=SINGLE_ACTIVE_CONFLICT_MSG,
                        code=RET.CONFLICT.code,
                        error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
                    ) from exc
                raise
            await execute_owner_transfer(
                self.db,
                redis,
                tenant_id=enterprise.id,
                target_member_id=member.id,
                operator_user_id=self.auth.user.id,
                source="platform",
                reason="开通租户初始化企业拥有者",
                defer_session_purge=True,
                purge_user_ids_out=purge_ids,
            )
            if not admin_username:
                admin_user = await UserCRUD(self.auth, self.db).get(id=admin_user_id)
                admin_username = admin_user.username if admin_user else None
            enterprise_out = await self.detail(enterprise.id)
            # 写后读竞态：db_getter 在响应后才提交，开通后续调用（登录/授权）须读到已提交状态；
            # session.begin() 上下文内 commit 后不得再查询，故提交放在所有读取之后。
            await self.db.commit()
        if purge_ids:
            await purge_user_sessions(redis, purge_ids)
        return EnterpriseProvisionOutSchema(
            **enterprise_out.model_dump(),
            admin_user_id=admin_user_id,
            admin_username=admin_username,
            admin_initial_password=admin_initial_password,
        )

    async def detail(self, id: int) -> EnterpriseOutSchema:
        self._require_read_permission()
        enterprise = await EnterpriseCRUD(self.auth, self.db).get_or_404(id=id, msg="企业租户不存在")
        return EnterpriseOutSchema.model_validate(enterprise)

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: EnterpriseQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[EnterpriseOutSchema]:
        self._require_read_permission()
        offset = (page_no - 1) * page_size
        return await EnterpriseCRUD(self.auth, self.db).page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"id": "asc"}],
            search=search_to_dict(search),
            out_schema=EnterpriseOutSchema,
        )

    async def update(self, id: int, data: EnterpriseUpdateSchema) -> EnterpriseOutSchema:
        """更新企业基本信息；状态变更只走 freeze/unfreeze（Schema 不接受 status）。"""
        self._require_superadmin()
        crud = EnterpriseCRUD(self.auth, self.db)
        await crud.get_or_404(id=id, msg="企业租户不存在")
        if data.credit_code:
            exist = await crud.get(credit_code=data.credit_code)
            if exist and exist.id != id:
                raise CustomException(msg="统一社会信用代码已存在", code=RET.DATAEXIST.code)
        await crud.update(id=id, data=data.model_dump(exclude_unset=True, exclude_none=True))
        result = await self.detail(id)
        await self.db.commit()
        return result

    async def freeze(self, id: int, redis: Redis) -> EnterpriseOutSchema:
        """冻结企业租户（status=0）并在提交后清退本企在任成员会话（B-02：不得误踢已离职老员工）。"""
        self._require_superadmin()
        with cleared_tenant_context():
            crud = EnterpriseCRUD(self.auth, self.db)
            await crud.get_or_404(id=id, msg="企业租户不存在")
            active_user_ids = await self._collect_active_tenant_user_ids(id)
            await crud.update(id=id, data={"status": 0})
            await write_identity_audit(
                self.db,
                event_type="enterprise_freeze",
                source="platform",
                operator_user_id=self.auth.user.id,
                tenant_id=id,
                reason="平台冻结企业租户",
                detail={"active_user_count": len(active_user_ids)},
            )
            result = await self.detail(id)
            await self.db.commit()
        purged = await purge_user_sessions(redis, active_user_ids)
        logger.info(f"企业租户已冻结: id={id}, 清退会话数={purged}")
        return result

    async def unfreeze(self, id: int) -> EnterpriseOutSchema:
        """解冻企业租户（status=1）；用户需重新登录（冻结时会话已清退）。

        DEC-002 防死锁守卫：企业无有效拥有者（冻结光杆 Owner 已受控释放）时严禁直接解冻，
        必须走原子操作「补设拥有者并解冻」。
        """
        self._require_superadmin()
        with cleared_tenant_context():
            crud = EnterpriseCRUD(self.auth, self.db)
            await crud.get_or_404(id=id, msg="企业租户不存在")
            # 锁后当前读复查：与冻结释放/补设解冻共用企业行锁，避免并发产生「启用中无 Owner」企业
            from app.modules.platform.member.service import get_current_owner_row, get_enterprise_status_row

            await get_enterprise_status_row(self.db, id, for_update=True)
            owner = await get_current_owner_row(self.db, id, for_update=True)
            if not owner:
                raise CustomException(
                    msg="企业无有效拥有者，禁止直接解冻，请使用「补设拥有者并解冻」原子操作",
                    code=RET.CONFLICT.code,
                    error_code=error_codes.ENTERPRISE_OWNER_MISSING,
                )
            owner_state = (
                await self.db.execute(
                    text(
                        "SELECT m.status AS member_status, m.is_deleted AS member_deleted,"
                        " u.status AS user_status, u.is_deleted AS user_deleted"
                        " FROM biz_tenant_member m JOIN sys_user u ON u.id = m.user_id"
                        " WHERE m.id = :mid AND m.tenant_id = :tid"
                        f"{for_update_suffix(self.db)}"
                    ),
                    {"mid": owner["member_id"], "tid": id},
                )
            ).mappings().first()
            if (
                not owner_state
                or owner_state["member_deleted"]
                or int(owner_state["member_status"]) != 0
                or owner_state["user_deleted"]
                or int(owner_state["user_status"]) != 0
            ):
                raise CustomException(
                    msg="企业当前拥有者账号或成员已停用，禁止直接解冻，请先恢复账号或使用「补设拥有者并解冻」原子操作",
                    code=RET.CONFLICT.code,
                    error_code=error_codes.ENTERPRISE_OWNER_MISSING,
                )
            await crud.update(id=id, data={"status": 1})
            await write_identity_audit(
                self.db,
                event_type="enterprise_unfreeze",
                source="platform",
                operator_user_id=self.auth.user.id,
                tenant_id=id,
                member_id=owner["member_id"],
                reason="平台解冻企业租户",
            )
            result = await self.detail(id)
            await self.db.commit()
            return result

    async def _collect_active_tenant_user_ids(self, tenant_id: int) -> set[int]:
        """仅收集本企在任（status=0 且未软删）成员 user_id，避免误踢已离职并在他企任职的员工。"""
        with cleared_tenant_context():
            rows = (
                await self.db.execute(
                    select(BizTenantMemberModel.user_id).where(
                        BizTenantMemberModel.tenant_id == tenant_id,
                        BizTenantMemberModel.status == 0,
                        BizTenantMemberModel.is_deleted == False,  # noqa: E712
                    )
                )
            ).scalars().all()
            return set(rows)

    async def _purge_tenant_sessions(self, redis: Redis, tenant_id: int) -> int:
        """清退本企在任成员的 Redis 会话（兼容保留；仅查 status=0）。"""
        user_ids = await self._collect_active_tenant_user_ids(tenant_id)
        return await purge_user_sessions(redis, user_ids)
