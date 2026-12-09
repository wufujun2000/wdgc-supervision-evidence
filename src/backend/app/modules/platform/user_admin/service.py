"""平台超管账号受控管理服务（密码受控重置、微信核验解绑、全站启停）。

- reset_password：核验身份→必填原因→12 位一次性强密→首次强改密→解锁→清会话→审计；
- unbind_wx：物理删除 sys_user_wx_binding→审计→提交后清退该账号小程序端(mp)会话；
- change_user_status：强校验禁直接全站停用有效企业唯一 TENANT_OWNER→审计→提交后清退全端会话。
"""

from redis.asyncio.client import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.tenant_context import cleared_tenant_context
from app.modules.platform.member.service import (
    for_update_suffix,
    lock_user_row,
    purge_user_sessions,
    purge_user_sessions_by_client,
    write_identity_audit,
)
from app.modules.system.auth.model import SysUserWxBindingModel
from app.modules.system.user.crud import UserCRUD
from app.utils.password_util import PwdUtil

from .schema import (
    PasswordResetOutSchema,
    PasswordResetSchema,
    UserStatusChangeOutSchema,
    UserStatusChangeSchema,
    WxUnbindOutSchema,
    WxUnbindSchema,
)


class PlatformUserAdminService:
    """平台域账号受控管理（仅 SUPERADMIN）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    def _require_superadmin(self) -> None:
        if not self.auth.user.is_superuser:
            raise CustomException(msg="仅平台管理员可操作", code=RET.FORBIDDEN.code)

    async def reset_password(self, user_id: int, data: PasswordResetSchema, redis: Redis) -> PasswordResetOutSchema:
        """受控重置：生成一次性强密、首次强改密、解除锁定、清退旧会话、全量审计。"""
        self._require_superadmin()
        with cleared_tenant_context():
            user = await UserCRUD(self.auth, self.db).get_or_404(id=user_id, msg="用户不存在")
            if user.is_superuser:
                raise CustomException(msg="超级管理员密码不能通过该入口重置", code=RET.FORBIDDEN.code)

            new_password = PwdUtil.generate_strong_password(12)
            user.password = await PwdUtil.ahash_password(password=new_password)
            user.pwd_must_change = True
            await self.db.flush()
            await write_identity_audit(
                self.db,
                event_type="password_reset",
                source="platform",
                operator_user_id=self.auth.user.id,
                user_id=user.id,
                reason=data.reason,
                # detail 严禁写入密码本体
                detail={"must_change_password": True, "sessions_purged": True},
            )
            await self.db.commit()

        from app.modules.system.auth.service import clear_password_failures

        await clear_password_failures(redis, user.id)
        purged = await purge_user_sessions(redis, {user.id})
        logger.info(f"平台受控重置密码完成: user_id={user.id}, 清退会话数={purged}")
        return PasswordResetOutSchema(user_id=user.id, username=user.username, new_password=new_password)

    async def unbind_wx(self, user_id: int, data: WxUnbindSchema, redis: Redis) -> WxUnbindOutSchema:
        """核验解绑微信 openid（DEC-005）：物理删除绑定槽位，提交后清退小程序端会话。"""
        self._require_superadmin()
        with cleared_tenant_context():
            user = await UserCRUD(self.auth, self.db).get_or_404(id=user_id, msg="用户不存在")
            binding = (
                await self.db.execute(
                    select(SysUserWxBindingModel).where(
                        SysUserWxBindingModel.user_id == user.id,
                        SysUserWxBindingModel.is_deleted == False,  # noqa: E712
                    )
                )
            ).scalar_one_or_none()
            if binding is None:
                raise CustomException(msg="该账号尚未绑定微信", code=RET.NOT_FOUND.code)

            openid_suffix = binding.openid[-4:] if len(binding.openid) >= 4 else "***"
            await self.db.delete(binding)
            await self.db.flush()
            await write_identity_audit(
                self.db,
                event_type="wx_unbind",
                source="platform",
                operator_user_id=self.auth.user.id,
                user_id=user.id,
                reason=data.reason,
                # 严禁写入明文 openid
                detail={"unbound": True, "openid_suffix": openid_suffix},
            )
            await self.db.commit()

        mp_purged = await purge_user_sessions_by_client(redis, {user.id}, client="mp")
        logger.info(f"平台核验解绑微信完成: user_id={user_id}, 清退小程序会话数={mp_purged}")
        return WxUnbindOutSchema(user_id=user_id, unbound=True, mp_sessions_purged=mp_purged)

    async def change_user_status(
        self, user_id: int, data: UserStatusChangeSchema, redis: Redis
    ) -> UserStatusChangeOutSchema:
        """全站停用/启用账号（DEC-005）：禁直接停用在任有效企业唯一 TENANT_OWNER。"""
        self._require_superadmin()
        if user_id == self.auth.user.id:
            raise CustomException(msg="禁止修改当前登录超级管理员自身状态", code=RET.FORBIDDEN.code)

        changed = False
        with cleared_tenant_context():
            locked = await lock_user_row(self.db, user_id)
            if not locked or locked["is_deleted"]:
                raise CustomException(msg="用户不存在", code=RET.NOT_FOUND.code)
            if locked["is_superuser"]:
                raise CustomException(msg="超级管理员账号禁止通过该入口停用或改态", code=RET.FORBIDDEN.code)

            username = str(locked["username"])
            old_status = int(locked["status"])
            if data.status == 1:
                owner_conflict = (
                    await self.db.execute(
                        text(
                            "SELECT e.id AS tenant_id FROM biz_tenant_member m"
                            " JOIN biz_tenant_owner o ON o.member_id = m.id AND o.tenant_id = m.tenant_id AND o.is_deleted = FALSE"
                            " JOIN plat_enterprise e ON e.id = m.tenant_id AND e.is_deleted = FALSE"
                            " WHERE m.user_id = :uid AND m.status = 0 AND m.is_deleted = FALSE AND e.status = 1"
                            f" LIMIT 1{for_update_suffix(self.db)}"
                        ),
                        {"uid": user_id},
                    )
                ).mappings().first()
                if owner_conflict:
                    raise CustomException(
                        msg="该账号当前为有效企业唯一拥有者，须先移交所有权后再全站停用",
                        code=RET.CONFLICT.code,
                        error_code=error_codes.OWNER_MUST_TRANSFER_FIRST,
                    )

            if old_status != data.status:
                await self.db.execute(
                    text("UPDATE sys_user SET status = :status WHERE id = :uid"),
                    {"status": int(data.status), "uid": user_id},
                )
                if data.status == 1:
                    still_safe = (
                        await self.db.execute(
                            text(
                                "SELECT 1 FROM sys_user u WHERE u.id = :uid"
                                " AND NOT EXISTS ("
                                "SELECT 1 FROM biz_tenant_member m"
                                " JOIN biz_tenant_owner o ON o.member_id = m.id AND o.tenant_id = m.tenant_id AND o.is_deleted = FALSE"
                                " JOIN plat_enterprise e ON e.id = m.tenant_id AND e.is_deleted = FALSE"
                                " WHERE m.user_id = u.id AND m.status = 0 AND m.is_deleted = FALSE AND e.status = 1"
                                f"){for_update_suffix(self.db)}"
                            ),
                            {"uid": user_id},
                        )
                    ).scalar()
                    if still_safe is None:
                        await self.db.rollback()
                        raise CustomException(
                            msg="该账号当前为有效企业唯一拥有者，须先移交所有权后再全站停用",
                            code=RET.CONFLICT.code,
                            error_code=error_codes.OWNER_MUST_TRANSFER_FIRST,
                        )
                await write_identity_audit(
                    self.db,
                    event_type="user_status_change",
                    source="platform",
                    operator_user_id=self.auth.user.id,
                    user_id=user_id,
                    reason=data.reason,
                    detail={"old_status": old_status, "new_status": int(data.status)},
                )
                changed = True
                await self.db.commit()

        purged = 0
        if data.status == 1 and changed:
            purged = await purge_user_sessions(redis, {user_id})
        return UserStatusChangeOutSchema(user_id=user_id, username=username, status=int(data.status), sessions_purged=purged)
