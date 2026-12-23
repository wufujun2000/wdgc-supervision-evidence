import time
from collections.abc import Sequence
from typing import Any

from fastapi import UploadFile
from sqlalchemy import bindparam, select, text
from sqlalchemy import delete as sa_delete
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.config.setting import settings
from app.core.base_schema import AuthSchema, BatchSetAvailable, PageResultSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.system.dept.crud import DeptCRUD
from app.modules.system.menu.crud import MenuCRUD
from app.modules.system.menu.schema import MenuOutSchema, MenuTreeOutSchema
from app.modules.system.position.crud import PositionCRUD
from app.modules.system.role.crud import RoleCRUD
from app.utils.common_util import search_to_dict, traversal_to_tree
from app.utils.excel_util import ExcelUtil
from app.utils.password_util import PwdUtil, mask_mobile

from .crud import UserCRUD
from .model import UserModel
from .schema import (
    CurrentUserOutSchema,
    CurrentUserUpdateSchema,
    ResetPasswordSchema,
    UserChangePasswordSchema,
    UserCreateSchema,
    UserForgetPasswordSchema,
    UserOutSchema,
    UserQueryParam,
    UserRegisterSchema,
    UserUpdateSchema,
)

# 用户管理列表/详情预加载
_USER_PRELOAD = ["dept", "roles", "positions"]

# 当前用户信息预加载：需完整嵌套关联
_USER_CURRENT_PRELOAD = ["dept", "positions", "roles.menus", "roles.depts"]


class UserService:
    """用户管理服务"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    async def detail(self, id: int) -> UserOutSchema:
        user = await UserCRUD(self.auth, self.db).get_or_404(id=id, preload=_USER_PRELOAD)
        result = UserOutSchema.model_validate(user)
        if user.dept:
            result.dept_name = user.dept.name
        result.role_ids = [r.id for r in user.roles]
        result.position_ids = [p.id for p in user.positions]
        return result

    async def get_list(
        self,
        search: UserQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> list[UserOutSchema]:
        user_list = await UserCRUD(self.auth, self.db).get_list(search=search_to_dict(search), order_by=order_by, preload=_USER_PRELOAD)
        result = [UserOutSchema.model_validate(user) for user in user_list]
        for user, item in zip(user_list, result, strict=True):
            if user.dept:
                item.dept_name = user.dept.name
            item.role_ids = [r.id for r in user.roles]
            item.position_ids = [p.id for p in user.positions]
        return result

    async def page(
        self,
        page_no: int,
        page_size: int,
        search: UserQueryParam | None = None,
        order_by: list[dict[str, str]] | None = None,
    ) -> PageResultSchema[UserOutSchema]:
        offset = (page_no - 1) * page_size
        page_result = await UserCRUD(self.auth, self.db).page(
            offset=offset,
            limit=page_size,
            order_by=order_by or [{"id": "asc"}],
            search=search_to_dict(search),
            preload=_USER_PRELOAD,
        )
        items: list[UserOutSchema] = []
        for user in page_result.items:
            item = UserOutSchema.model_validate(user)
            if user.dept:
                item.dept_name = user.dept.name
            item.role_ids = [r.id for r in user.roles]
            item.position_ids = [p.id for p in user.positions]
            items.append(item)
        page_result.items = items
        return page_result  # type: ignore[return-value]

    async def create(self, data: UserCreateSchema) -> UserOutSchema:
        if data.is_superuser:
            raise CustomException(msg="不允许创建超级管理员")
        if await UserCRUD(self.auth, self.db).get(username=data.username):
            raise CustomException(msg="已存在相同用户名称的账号")
        if data.mobile:
            await self._ensure_mobile_available(self.db, data.mobile)

        if data.dept_id and not await DeptCRUD(self.auth, self.db).get(id=data.dept_id):
            raise CustomException(msg="该数据不存在")

        if data.password:
            data.password = await PwdUtil.ahash_password(password=data.password)

        create_data = data.model_dump(exclude_none=True, exclude={"role_ids", "position_ids"})
        new_user = await UserCRUD(self.auth, self.db).create(data=create_data)
        await self._set_user_roles(user_ids=[new_user.id], role_ids=data.role_ids or [])
        await self._set_user_positions(user_ids=[new_user.id], position_ids=data.position_ids or [])
        return await self.detail(id=new_user.id)

    async def _reject_if_current_owner(self, user_ids: list[int]) -> None:
        """先按成员 ID 顺序锁成员，再以系统级裸 SQL 当前读拒绝现任 Owner。"""
        if not user_ids:
            return
        from sqlalchemy import bindparam, text

        ids = sorted(set(user_ids))
        expanding_ids = bindparam("ids", expanding=True)
        member_ids = (
            (
                await self.db.execute(
                    text("SELECT id FROM biz_tenant_member WHERE user_id IN :ids ORDER BY id").bindparams(expanding_ids),
                    {"ids": ids},
                )
            )
            .scalars()
            .all()
        )
        if not member_ids:
            # 无成员时不存在现任 Owner；写后 NOT EXISTS 守卫覆盖预检后新建首成员/Owner 的竞态。
            return
        for member_id in member_ids:
            await self.db.execute(text("UPDATE biz_tenant_member SET status = status WHERE id = :id"), {"id": member_id})

        suffix = " FOR UPDATE" if self.db.get_bind().dialect.name in {"mysql", "postgresql"} else ""
        rows = await self.db.execute(
            text(
                "SELECT o.tenant_id FROM sys_user u"
                " JOIN biz_tenant_member m ON m.user_id = u.id"
                " JOIN biz_tenant_owner o ON o.member_id = m.id"
                " WHERE u.id IN :ids AND o.is_deleted = FALSE ORDER BY o.tenant_id"
                f"{suffix}"
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": ids},
        )
        if rows.first():
            raise CustomException(msg="账号是当前企业拥有者，须先移交所有权后再停用/删除", code=RET.FORBIDDEN.code)

    async def _assert_no_owner_after_write(self, user_ids: list[int]) -> None:
        """写入后以当前读复核 NOT EXISTS；首成员/Owner 在预检后提交也必须整体回滚。"""
        if not user_ids:
            return
        from sqlalchemy import bindparam, text

        ids = sorted(set(user_ids))
        suffix = " FOR UPDATE" if self.db.get_bind().dialect.name in {"mysql", "postgresql"} else ""
        allowed_ids = (
            (
                await self.db.execute(
                    text(
                        "SELECT u.id FROM sys_user u WHERE u.id IN :ids"
                        " AND NOT EXISTS ("
                        "SELECT 1 FROM biz_tenant_member m JOIN biz_tenant_owner o ON o.member_id = m.id"
                        " WHERE m.user_id = u.id AND o.is_deleted = FALSE"
                        f" ) ORDER BY u.id{suffix}"
                    ).bindparams(bindparam("ids", expanding=True)),
                    {"ids": ids},
                )
            )
            .scalars()
            .all()
        )
        if len(allowed_ids) != len(ids):
            raise CustomException(msg="账号已成为企业拥有者，须先移交所有权后再停用/删除", code=RET.FORBIDDEN.code)

    @staticmethod
    async def _ensure_mobile_available(db, mobile: str, *, exclude_id: int | None = None) -> None:
        """T-03：规范化手机号全平台唯一（友好预检；数据库唯一约束兜底并发）。

        与 uq_sys_user_mobile 同口径：软删账号仍占用其手机号（与 username 唯一先例一致），
        释放须先清空该账号手机号。
        """
        from app.common import error_codes

        stmt = select(UserModel.id).where(UserModel.mobile == mobile)
        if exclude_id is not None:
            stmt = stmt.where(UserModel.id != exclude_id)
        if (await db.execute(stmt)).scalars().first() is not None:
            raise CustomException(
                msg="该手机号已被其他账号使用",
                code=RET.CONFLICT.code,
                error_code=error_codes.MOBILE_ALREADY_EXISTS,
            )

    async def update(self, id: int, data: UserUpdateSchema, redis: Any = None) -> UserOutSchema:
        target_user = await UserCRUD(self.auth, self.db).get(id=id)
        if not target_user:
            raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
        if getattr(target_user, "is_superuser", False):
            raise CustomException(msg="超级管理员账号不允许通过通用更新接口修改", code=RET.FORBIDDEN.code)

        if data.username:
            if exist_user := await UserCRUD(self.auth, self.db).get(username=data.username):
                if exist_user.id != id:
                    raise CustomException(msg="更新失败，账号已存在")

        if data.mobile:
            await self._ensure_mobile_available(self.db, data.mobile, exclude_id=id)
        if data.email:
            if exist_email := await UserCRUD(self.auth, self.db).get(email=data.email):
                if exist_email.id != id:
                    raise CustomException(msg="该数据已存在")

        if data.dept_id:
            dept = await DeptCRUD(self.auth, self.db).get(id=data.dept_id)
            if not dept:
                raise CustomException(msg="该数据不存在")
            if dept.status == 1:
                raise CustomException(msg="部门已被禁用")

        update_data = data.model_dump(exclude_unset=True, exclude_none=True, exclude={"role_ids", "position_ids", "password"})
        if data.status == 1:
            await self._reject_if_current_owner([id])
        await UserCRUD(self.auth, self.db).update(id=id, data=update_data)
        if data.status == 1:
            await self._assert_no_owner_after_write([id])
        await self._set_user_roles(user_ids=[id], role_ids=data.role_ids or [])
        await self._set_user_positions(user_ids=[id], position_ids=data.position_ids or [])

        result = await self.detail(id=id)
        if data.status == 1 and isinstance(self.db, AsyncSession):
            await self.db.commit()
            if redis is not None:
                from app.modules.platform.member.service import purge_user_sessions

                await purge_user_sessions(redis, {id})
        return result

    async def delete(self, ids: list[int], redis: Any = None) -> None:
        if not ids:
            raise CustomException(msg="删除失败，删除对象不能为空")
        users = await UserCRUD(self.auth, self.db).get_list(search={"id": ("in", ids)}, preload=["roles", "positions"])
        user_map = {u.id: u for u in users}
        errors: list[str] = []
        for uid in ids:
            user = user_map.get(uid)
            if not user:
                errors.append(f"用户[{uid}]不存在")
                continue
            if user.is_superuser:
                errors.append(f"用户[{uid}]是超级管理员，不能删除")
                continue
            if self.auth.user.id == uid:
                errors.append("不能删除当前登陆用户")
                continue
        if errors:
            raise CustomException(msg="; ".join(errors))

        # 先解除角色/岗位关联，再删除用户
        await UserCRUD(self.auth, self.db).set_user_roles(user_objs=users, role_objs=[])
        await UserCRUD(self.auth, self.db).set_user_positions(user_objs=users, position_objs=[])
        await self._reject_if_current_owner(ids)
        await UserCRUD(self.auth, self.db).delete(ids=ids)
        if isinstance(self.db, AsyncSession):
            from app.core.tenant_context import cleared_tenant_context
            from app.modules.platform.member.service import write_identity_audit
            from app.modules.system.auth.model import SysUserWxBindingModel
            from app.modules.tenant.member.model import BizTenantAdminModel, BizTenantAdminPermissionModel, BizTenantMemberModel
            from app.modules.tenant.project.model import BizProjectMemberModel

            unique_ids = sorted(set(ids))
            with cleared_tenant_context():
                member_rows = (
                    (await self.db.execute(select(BizTenantMemberModel.id).where(BizTenantMemberModel.user_id.in_(unique_ids))))
                    .scalars()
                    .all()
                )
                if member_rows:
                    await self.db.execute(
                        sa_delete(BizTenantAdminPermissionModel).where(BizTenantAdminPermissionModel.member_id.in_(member_rows))
                    )
                    await self.db.execute(sa_delete(BizTenantAdminModel).where(BizTenantAdminModel.member_id.in_(member_rows)))
                    await self.db.execute(
                        sa_update(BizProjectMemberModel)
                        .where(BizProjectMemberModel.member_id.in_(member_rows), BizProjectMemberModel.status == 0)
                        .values(status=1)
                    )
                    await self.db.execute(
                        sa_update(BizTenantMemberModel)
                        .where(BizTenantMemberModel.id.in_(member_rows), BizTenantMemberModel.status == 0)
                        .values(status=1)
                    )
                await self.db.execute(sa_delete(SysUserWxBindingModel).where(SysUserWxBindingModel.user_id.in_(unique_ids)))
                ts = int(time.time())
                for uid in unique_ids:
                    archived_username = f"del_{uid}_{ts}"[:32]
                    await self.db.execute(
                        sa_update(UserModel).where(UserModel.id == uid).values(username=archived_username, mobile=None)
                    )
                    await write_identity_audit(
                        self.db,
                        event_type="user_delete",
                        source="platform",
                        operator_user_id=self.auth.user.id if getattr(self.auth, "user", None) else None,
                        user_id=uid,
                        reason="平台软删账号并释放手机号/用户名占用",
                        detail={"member_count": len(member_rows)},
                    )
        await self._assert_no_owner_after_write(ids)
        if isinstance(self.db, AsyncSession):
            await self.db.commit()
            if redis is not None:
                from app.modules.platform.member.service import purge_user_sessions

                await purge_user_sessions(redis, set(ids))

    async def _load_users(self, user_ids: list[int], preload: list[str]) -> Sequence[UserModel]:
        """加载用户并校验存在性。"""
        if not user_ids:
            raise CustomException(msg="用户ID列表不能为空")
        users = await UserCRUD(self.auth, self.db).get_list(search={"id": ("in", user_ids)}, preload=preload)
        if len(users) != len(set(user_ids)):
            missing = sorted(set(user_ids) - {u.id for u in users})
            raise CustomException(msg=f"用户不存在: {missing}")
        return users

    async def _set_user_roles(self, user_ids: list[int], role_ids: list[int]) -> None:
        """替换用户角色关联：service 校验角色存在性、启用状态及平台/租户域隔离，CRUD 仅负责持久化。"""
        if not role_ids:
            return
        users = await self._load_users(user_ids, preload=["roles"])
        roles = await RoleCRUD(self.auth, self.db).get_list(search={"id": ("in", role_ids)})
        missing = set(role_ids) - {r.id for r in roles}
        if missing:
            raise CustomException(msg=f"角色不存在: {sorted(missing)}")
        if any(role.status != 0 for role in roles):
            raise CustomException(msg="部分角色已被禁用")
        # M-01：双向域隔离——禁止向在任租户成员分配平台角色（SUPERADMIN/SYSADMIN 或含 module_platform:* 权限）
        platform_codes = {"SUPER_ADMIN", "SUPERADMIN", "ADMIN", "SYSADMIN"}
        normalized_platform_codes = {code.strip().upper() for code in platform_codes}
        assigns_platform_role = any(
            str(getattr(role, "code", None) or "").strip().upper() in normalized_platform_codes for role in roles
        )
        if not assigns_platform_role:
            has_platform_menu = (
                await self.db.execute(
                    text(
                        "SELECT 1 FROM sys_role_menus rm"
                        " JOIN sys_menu m ON m.id = rm.menu_id AND m.is_deleted = FALSE"
                        " WHERE rm.role_id IN :rids AND m.permission LIKE 'module_platform:%'"
                        " LIMIT 1"
                    ).bindparams(bindparam("rids", expanding=True)),
                    {"rids": list(role_ids)},
                )
            ).scalar()
            assigns_platform_role = has_platform_menu is not None
        if assigns_platform_role:
            active_tenant_member = (
                await self.db.execute(
                    text(
                        "SELECT 1 FROM biz_tenant_member"
                        " WHERE user_id IN :uids AND status = 0 AND is_deleted = FALSE"
                        " LIMIT 1"
                    ).bindparams(bindparam("uids", expanding=True)),
                    {"uids": list(user_ids)},
                )
            ).scalar()
            if active_tenant_member is not None:
                raise CustomException(
                    msg="在职租户成员账号禁止分配平台角色（平台域与租户域严格隔离）",
                    code=RET.FORBIDDEN.code,
                    error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
                )
        await UserCRUD(self.auth, self.db).set_user_roles(user_objs=users, role_objs=roles)

    async def _set_user_positions(self, user_ids: list[int], position_ids: list[int]) -> None:
        """替换用户岗位关联：service 校验岗位存在性与启用状态，CRUD 仅负责持久化。"""
        if not position_ids:
            return
        users = await self._load_users(user_ids, preload=["positions"])
        positions = await PositionCRUD(self.auth, self.db).get_list(search={"id": ("in", position_ids)})
        missing = set(position_ids) - {p.id for p in positions}
        if missing:
            raise CustomException(msg=f"岗位不存在: {sorted(missing)}")
        if any(position.status != 0 for position in positions):
            raise CustomException(msg="部分岗位已被禁用")
        await UserCRUD(self.auth, self.db).set_user_positions(user_objs=users, position_objs=positions)

    async def current_info(self, check_data_scope: bool = True) -> CurrentUserOutSchema:
        user_id = self.auth.user.id
        if not user_id:
            raise CustomException(msg="该数据不存在")

        if not check_data_scope:
            # 轻量模式：只刷新菜单/权限，不加载用户嵌套数据
            menus_raw = await self._load_menus()
            menu_tree = [MenuTreeOutSchema(**item) for item in traversal_to_tree([menu.model_dump(mode="json") for menu in menus_raw])]
            return CurrentUserOutSchema(
                menus=menu_tree,
                tenant_id=self.auth.user.tenant_id,
                pwd_must_change=bool(getattr(self.auth.user, "pwd_must_change", False)),
            )

        user = await UserCRUD(self.auth, self.db).get(id=user_id, preload=_USER_CURRENT_PRELOAD)
        if user is None:
            raise CustomException(msg="该数据不存在")
        user_dict = CurrentUserOutSchema.model_validate(user)
        # UserModel 无 tenant_id 列：租户归属来自认证上下文（经绑定解析），须显式透传
        user_dict.tenant_id = self.auth.user.tenant_id
        if user.dept:
            user_dict.dept_name = user.dept.name
        user_dict.is_superuser = user.is_superuser

        menu_tree = [MenuTreeOutSchema(**item) for item in traversal_to_tree([menu.model_dump(mode="json") for menu in await self._load_menus()])]
        user_dict.menus = menu_tree
        return user_dict

    async def _load_menus(self) -> list[MenuOutSchema]:
        """加载当前用户的菜单列表（不含树形转换）"""
        _pc_only = {"scope": "web"}
        if self.auth.user.is_superuser:
            menu_all = await MenuCRUD(self.auth, self.db).get_list(
                search={"type": ("in", [1, 2, 3, 4]), "status": 0, **_pc_only},
                order_by=[{"order": "asc"}],
            )
            return [MenuOutSchema.model_validate(menu) for menu in menu_all]
        else:
            menu_ids = set(self.auth.menu_ids)
            if not menu_ids:
                return []
            return [
                MenuOutSchema.model_validate(menu)
                for menu in await MenuCRUD(self.auth, self.db).get_list(
                    search={"id": ("in", list(menu_ids)), **_pc_only},
                    order_by=[{"order": "asc"}],
                )
            ]

    async def update_current_info(self, data: CurrentUserUpdateSchema) -> UserOutSchema:
        user_id = self.auth.user.id
        if not user_id:
            raise CustomException(msg="该数据不存在")

        current_user = await UserCRUD(self.auth, self.db).get(id=user_id)
        if data.mobile is not None:
            current_mobile = getattr(current_user, "mobile", None) if current_user else None
            if data.mobile != current_mobile:
                raise CustomException(msg="一期暂不支持自助修改手机号，请联系管理员处理", code=RET.FORBIDDEN.code)
        if data.email:
            if exist_email := await UserCRUD(self.auth, self.db).get(email=data.email):
                if exist_email.id != user_id:
                    raise CustomException(msg="该数据已存在")

        update_payload = data.model_dump(exclude_unset=True, exclude={"mobile"})
        if update_payload:
            await UserCRUD(self.auth, self.db).update(id=user_id, data=update_payload)
        return await self.detail(id=user_id)

    async def set_available(self, data: BatchSetAvailable, redis: Any = None) -> None:
        users = await UserCRUD(self.auth, self.db).get_list(search={"id": ("in", data.ids)})
        for user in users:
            if user.is_superuser:
                raise CustomException(msg="超级管理员状态不能修改")
        if data.status == 1:
            await self._reject_if_current_owner(data.ids)
        await UserCRUD(self.auth, self.db).set(ids=data.ids, status=data.status)
        if data.status == 1:
            await self._assert_no_owner_after_write(data.ids)
            if isinstance(self.db, AsyncSession):
                await self.db.commit()
                if redis is not None:
                    from app.modules.platform.member.service import purge_user_sessions

                    await purge_user_sessions(redis, set(data.ids))

    async def change_password(self, data: UserChangePasswordSchema, redis=None) -> UserOutSchema:
        """修改本人密码：接入账号级 5 错防暴破；新密码不得与旧密码或手机号相同；改密后清旧会话。"""
        user_id = self.auth.user.id
        if not user_id:
            raise CustomException(msg="该数据不存在")

        user = await UserCRUD(self.auth, self.db).get_or_404(id=user_id)
        if redis is not None:
            from app.modules.system.auth.service import check_password_lock, register_password_failure

            await check_password_lock(redis, user.id)
        if not await PwdUtil.averify_password(plain_password=data.old_password, password_hash=user.password):
            if redis is not None:
                await register_password_failure(redis, user.id)
            raise CustomException(msg="原密码输入错误")
        if data.new_password == data.old_password:
            raise CustomException(msg="新密码不能与原密码相同")
        if getattr(user, "mobile", None) and data.new_password == user.mobile:
            raise CustomException(msg="新密码不能与绑定手机号相同")

        new_password_hash = await PwdUtil.ahash_password(password=data.new_password)
        await UserCRUD(self.auth, self.db).change_password(id=user_id, password_hash=new_password_hash)
        if user.pwd_must_change:
            user.pwd_must_change = False
            await self.db.flush()
        result = await self.detail(id=user_id)
        await self.db.commit()
        # 旧会话（含本会话）全部失效，强制以新密码重新登录；同时清除防暴破计数/锁
        if redis is not None:
            from app.modules.platform.member.service import purge_user_sessions
            from app.modules.system.auth.service import clear_password_failures

            await purge_user_sessions(redis, {user_id})
            await clear_password_failures(redis, user.id)
        return result

    async def reset_password(self, data: ResetPasswordSchema, redis=None) -> UserOutSchema:
        """S-02 封窗：停用开源通用明文重置密码入口，统一收口至平台超级管理员受控重置。"""
        raise CustomException(
            msg="通用重置密码接口已停用，请联系平台超级管理员通过受控重置入口办理",
            code=RET.FORBIDDEN.code,
        )

    async def forget_password(self, data: UserForgetPasswordSchema) -> None:
        """接受忘记密码申请，但不根据用户名直接改密。

        未登录调用方不得设置新密码。管理员请使用平台受控重置接口。
        无论账号是否存在、是否停用、是否超管，均不返回可区分信息（防用户枚举）。
        """
        user = await UserCRUD(self.auth, self.db).get(username=data.username)
        if user is not None and user.status == 0 and not user.is_superuser:
            logger.info("password reset requested for username={}", data.username)
        return None

    async def register(self, data: UserRegisterSchema) -> UserOutSchema:
        """S-03 封窗：公网自助注册门禁关闭时拒绝请求。"""
        if not settings.PUBLIC_REGISTER_ENABLE:
            raise CustomException(msg="系统已关闭公网自助注册，请联系平台或企业管理员开通账号", code=RET.FORBIDDEN.code)
        exists_user = await UserCRUD(self.auth, self.db).get(username=data.username)
        if exists_user:
            raise CustomException(msg="已存在相同用户名称的账号")

        create_data = UserCreateSchema(
            username=data.username,
            password=data.password,
            email=data.email,
            name=data.name or data.username,
            status=0,
        )
        create_data_dict = create_data.model_dump(exclude_none=True, exclude={"role_ids", "position_ids"})
        create_data_dict["password"] = await PwdUtil.ahash_password(password=data.password)
        new_user = await UserCRUD(self.auth, self.db).create(data=create_data_dict)
        if not new_user:
            raise CustomException(msg="注册失败")
        # 注册时 auth 无用户，created_id/updated_id 未设置，补充为自身ID
        await UserCRUD(self.auth, self.db).set([new_user.id], created_id=new_user.id, updated_id=new_user.id)
        logger.info(f"新用户注册成功: {data.username}")
        return await self.detail(id=new_user.id)

    @staticmethod
    def _import_gender(value: Any) -> str:
        """导入模板使用中文性别，落库统一为 0/1/2（缺省为 2 未知）。"""
        if value is None or str(value).strip() == "":
            return "2"
        raw = str(value).strip()
        return {"男": "0", "女": "1", "未知": "2"}.get(raw, raw)


    async def batch_import(self, file: UploadFile, update_support: bool = False) -> str:
        header_dict = {
            "部门编号": "dept_id",
            "账号": "username",
            "昵称": "name",
            "邮箱": "email",
            "手机号": "mobile",
            "性别": "gender",
            "状态": "status",
        }

        try:
            contents = await file.read()
            await file.close()
            try:
                rows = await ExcelUtil.aread_excel_to_dicts(contents)
            except CustomException:
                raise
            except Exception as exc:
                raise CustomException(msg="导入文件格式错误，请使用下载的模板") from exc

            if not rows:
                raise CustomException(msg="导入文件为空")

            missing_headers = [h for h in header_dict if h not in rows[0]]
            if missing_headers:
                raise CustomException(msg=f"导入文件缺少必要的列: {', '.join(missing_headers)}")

            # 将中文字段名映射为英文字段
            mapped_rows = []
            for row in rows:
                mapped_rows.append({en: row.get(ch) for ch, en in header_dict.items()})

            required_fields = ["username", "name", "dept_id"]
            errors = []
            for field in required_fields:
                missing_count = sum(1 for r in mapped_rows if r.get(field) is None)
                if missing_count:
                    errors.append(f"字段'{field}'有{missing_count}行缺少数据")

            if errors:
                raise CustomException(msg="\n".join(errors))

            success_count = 0
            error_msgs = []

            for i, row in enumerate(mapped_rows, start=2):
                count_delta, err = await self._process_import_row(i, row, update_support)
                if err:
                    error_msgs.append(err)
                else:
                    success_count += count_delta

            result = f"成功导入 {success_count} 条数据"
            if error_msgs:
                result += "\n错误信息:\n" + "\n".join(error_msgs)
            return result

        except CustomException:
            # 业务异常原样透传（导入文件为空 / 缺少必要列 / 单行数据不合法等属客户端可修正，保留 400）
            raise
        except Exception as e:
            logger.error(f"批量导入用户失败: {e!s}")
            raise

    async def _process_import_row(
        self,
        row_num: int,
        row: dict,
        update_support: bool,
    ) -> tuple[int, str | None]:
        """处理单行导入数据

        验证字段合法性，执行创建或更新操作。

        参数:
        - row_num (int): Excel 行号（用于错误提示）
        - row (dict): 经过字段映射后的用户数据行
        - update_support (bool): 是否支持更新已存在用户

        返回:
        - tuple[int, str | None]: (成功计数增量, 错误信息或 None)
        """
        try:
            username = (str(row["username"]) if row["username"] is not None else "").strip()
            name = (str(row["name"]) if row["name"] is not None else "").strip()
            if not username:
                return 0, f"第{row_num}行: 账号不能为空"
            if not name:
                return 0, f"第{row_num}行: 昵称不能为空"

            dept_id = int(row["dept_id"])
            dept = await DeptCRUD(self.auth, self.db).get(id=dept_id)
            if not dept:
                return 0, f"第{row_num}行: 部门ID {dept_id} 不存在"

            user_data = {
                "username": username,
                "name": name,
                "email": str(row["email"]).strip() if row.get("email") is not None else None,
                "mobile": str(row["mobile"]).strip() if row.get("mobile") is not None else None,
                "gender": self._import_gender(row.get("gender")),
                "status": 0 if str(row["status"]).strip() == "正常" else 1,
                "dept_id": dept_id,
            }

            exists_user = await UserCRUD(self.auth, self.db).get(username=user_data["username"])
            if exists_user:
                if exists_user.is_superuser:
                    return 0, f"第{row_num}行: 超级管理员不允许修改"
                if update_support:
                    user_update_data = UserUpdateSchema(**user_data)
                    update_payload = user_update_data.model_dump(exclude_unset=True, exclude={"password"})
                    if user_update_data.mobile:
                        await self._ensure_mobile_available(self.db, user_update_data.mobile, exclude_id=exists_user.id)
                    if user_data["status"] == 1:
                        # C2：导入停用与 update/set_available 同守卫，禁止产生「账号已停用的在任 Owner」；
                        # 行级 SAVEPOINT 保证写后复核失败时本行更新回滚，不随整批提交
                        await self._reject_if_current_owner([exists_user.id])
                    async with self.db.begin_nested():
                        await UserCRUD(self.auth, self.db).update(id=exists_user.id, data=update_payload)
                        if user_data["status"] == 1:
                            await self._assert_no_owner_after_write([exists_user.id])
                    return 1, None
                else:
                    return 0, f"第{row_num}行: 用户 {user_data['username']} 已存在"
            else:
                user_create_schema = UserCreateSchema(**user_data, password=settings.PASSWORD_IMPORT_DEFAULT)
                if user_create_schema.mobile:
                    await self._ensure_mobile_available(self.db, user_create_schema.mobile)
                create_payload = user_create_schema.model_dump(exclude_none=True, exclude={"role_ids", "position_ids"})
                create_payload["password"] = await PwdUtil.ahash_password(password=settings.PASSWORD_IMPORT_DEFAULT)
                create_payload["pwd_must_change"] = True
                async with self.db.begin_nested():
                    new_user = await UserCRUD(self.auth, self.db).create(data=create_payload)  # type: ignore[arg-type]
                    await self._set_user_roles(user_ids=[new_user.id], role_ids=user_create_schema.role_ids or [])
                    await self._set_user_positions(user_ids=[new_user.id], position_ids=user_create_schema.position_ids or [])
                return 1, None

        except Exception as e:
            return 0, f"第{row_num}行: 异常{e!s}"

    @staticmethod
    def get_import_template() -> bytes:
        header_list = [
            "部门编号",
            "账号",
            "昵称",
            "邮箱",
            "手机号",
            "性别",
            "状态",
        ]
        selector_header_list = ["性别", "状态"]
        option_list = [
            {"性别": ["男", "女", "未知"]},
            {"状态": ["正常", "停用"]},
        ]
        return ExcelUtil.get_excel_template(
            header_list=header_list,
            selector_header_list=selector_header_list,
            option_list=option_list,
        )

    @staticmethod
    async def export_list(user_list: list[dict[str, Any]]) -> bytes:
        if not user_list:
            raise CustomException(msg="没有数据可导出")

        mapping_dict = {
            "id": "用户编号",
            "avatar": "头像",
            "username": "用户名称",
            "name": "用户昵称",
            "dept_name": "部门",
            "email": "邮箱",
            "mobile": "手机号",
            "gender": "性别",
            "status": "状态",
            "is_superuser": "是否超级管理员",
            "last_login": "最后登录时间",
            "description": "备注",
            "created_time": "创建时间",
            "updated_time": "更新时间",
            "updated_id": "更新者ID",
        }

        data: list[dict[str, Any]] = []
        for raw_item in user_list:
            item = dict(raw_item)
            item["status"] = "启用" if item.get("status") == 0 else "停用"
            gender = str(item.get("gender") if item.get("gender") is not None else "")
            item["gender"] = "男" if gender == "0" else ("女" if gender == "1" else "未知")
            item["mobile"] = mask_mobile(item.get("mobile"))
            item["is_superuser"] = "是" if item.get("is_superuser") else "否"
            data.append(item)

        return await ExcelUtil.aexport_list2excel(list_data=data, mapping_dict=mapping_dict)
