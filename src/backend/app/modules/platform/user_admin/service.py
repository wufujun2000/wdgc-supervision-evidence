"""平台超管「用户密码受控重置」（评审 T-03 拍板：一期无短信自助重置的统一兜底）。

流程：核验本人身份（线下）→ 必填重置原因＋二次确认 → 生成 12 位一次性强密 →
标记首次强改密 → 解除错次锁定 → 清退旧会话 → 全量身份审计。
秘密纪律：新密码仅存在于本次响应（Cache-Control: no-store），绝不入日志/审计 detail。
"""

from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.modules.platform.member.service import purge_user_sessions, write_identity_audit
from app.modules.system.user.crud import UserCRUD
from app.utils.password_util import PwdUtil

from .schema import PasswordResetOutSchema, PasswordResetSchema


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

        # 解除连续错次锁定 + 清退全部旧会话（提交后执行，避免长事务持有 Redis 往返）
        from app.modules.system.auth.service import clear_password_failures

        await clear_password_failures(redis, user.username)
        purged = await purge_user_sessions(redis, {user.id})
        logger.info(f"平台受控重置密码完成: user_id={user.id}, 清退会话数={purged}")
        return PasswordResetOutSchema(user_id=user.id, username=user.username, new_password=new_password)
