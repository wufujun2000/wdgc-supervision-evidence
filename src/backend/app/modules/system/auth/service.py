import json
import re
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, NewType

import ua_parser
from fastapi import Request
from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.common import error_codes
from app.common.enums import RET, EnvironmentEnum, RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_schema import AuthSchema, JWTOutSchema, JWTPayloadSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.redis_crud import RedisCURD
from app.core.security import (
    CustomOAuth2PasswordRequestForm,
    create_access_token,
    decode_access_token,
)
from app.core.tenant_context import TenantRequestContext
from app.modules.system.auth.captcha_puzzle import build_puzzle
from app.modules.system.log.crud import LoginLogCRUD
from app.modules.system.log.schema import LoginLogCreateSchema
from app.modules.system.user.crud import UserCRUD
from app.modules.system.user.model import UserModel
from app.modules.system.user.schema import UserCreateSchema
from app.modules.system.user.service import UserService
from app.utils.common_util import get_random_character
from app.utils.ip_local_util import IpLocalUtil, get_client_fingerprint, get_client_ip
from app.utils.password_util import PwdUtil

from .schema import (
    CaptchaOutSchema,
    LoginOutSchema,
)

CaptchaKey = NewType("CaptchaKey", str)
CaptchaBase64 = NewType("CaptchaBase64", str)


def sanitize_login_name(raw: str) -> str:
    """把外部唯一标识清洗为符合注册规则的登录名（字母开头、3-32 位、仅字母数字/_.-）。

    供微信小程序 / OAuth 自动注册生成登录名共用。注意：生成规则一旦变更会导致
    历史用户无法命中，需保持稳定，确有调整要走用户表数据迁移。
    """
    name = "".join(c if c.isalnum() or c in "_-." else "_" for c in raw)[:32]
    if len(name) < 3:
        name = (name + "usr")[:32]
    return name if name[0].isalpha() else "u" + name[:31]


async def auto_register_login_user(
    *,
    db: AsyncSession,
    username: str,
    display_name: str,
    mobile: str | None = None,
    avatar: str | None = None,
    fail_msg: str,
) -> UserModel:
    """自动注册第三方登录用户：随机密码 + 默认角色。

    缺省授予种子 USER 角色（与 create_login_account 同口径）；OAUTH_DEFAULT_ROLE_IDS 显式配置时为运维覆盖。
    并发创建触发唯一约束等异常时，回退为按登录名再查一次（登录场景以拿到用户为准）。
    """
    auth = AuthSchema()
    role_ids = list(settings.OAUTH_DEFAULT_ROLE_IDS)
    if not role_ids:
        # C3/E2-01：第三方未认证自动注册不得默认平台 ADMIN，按 code 解析种子 USER（data_scope=1 仅本人）
        from app.modules.system.role.model import RoleModel  # 延迟导入：登录链路不新增导入期依赖

        default_role = (
            await db.execute(select(RoleModel).where(RoleModel.code == "USER", RoleModel.is_deleted == False))  # noqa: E712
        ).scalars().first()
        if default_role:
            role_ids = [default_role.id]
        else:
            logger.warning("种子角色 USER（普通用户）缺失，第三方自动注册账号 {} 未分配默认角色", username)
    reg = UserCreateSchema(
        username=username,
        password=secrets.token_urlsafe(24),
        name=(display_name or username)[:32],
        mobile=mobile,
        avatar=avatar,
        role_ids=role_ids,
    )
    try:
        async with db.begin_nested():
            await UserService(auth, db).create(data=reg)
    except Exception:
        existing = await UserCRUD(auth, db).get(username=username)
        if existing:
            return existing
        # 原始异常被吞掉（可能是 DB/唯一约束/驱动等未知服务端故障）：按 500 返回，
        # 避免监控把内部故障误判为客户端错误；确实的客户端问题由 UserService 的 CustomException 透传
        logger.exception("自动注册第三方登录用户失败")
        raise
    user = await UserCRUD(auth, db).get(username=username)
    if not user:
        raise CustomException(msg=fail_msg)
    return user


async def _write_login_log(
    username: str,
    status: int,
    login_ip: str | None = None,
    login_location: str | None = None,
    request_os: str | None = None,
    request_browser: str | None = None,
    msg: str | None = None,
) -> int | None:
    """写入登录日志；失败不影响登录主流程，返回 None。"""
    try:
        async with async_db_session() as session, session.begin():
            _auth = AuthSchema()
            obj = await LoginLogCRUD(_auth, session).create(
                data=LoginLogCreateSchema(
                    username=username,
                    status=status,
                    login_ip=login_ip,
                    login_location=login_location,
                    request_os=request_os,
                    request_browser=request_browser,
                    msg=msg,
                ),
            )
            return obj.id if obj else None
    except Exception:
        # 登录日志失败不影响主流程，但静默吞会丢失审计线索——至少留应用日志
        logger.warning(f"登录审计日志写入失败: username={username}, msg={msg}", exc_info=True)
        return None


# =================================================== #
# 账号级防暴破（评审 T-04 + S-01/S-05）：按不可变 user_id 建键＋原子计数
# =================================================== #

_PWD_FAIL_KEY = "pwd_fail"  # pwd_fail:uid:{user_id} → 连续失败计数
_PWD_LOCK_KEY = "pwd_lock"  # pwd_lock:uid:{user_id} → 锁标记（TTL=锁定时长）
_MOBILE_LOGIN_RE = re.compile(r"^1[3-9]\d{9}$")
_DUMMY_TIMING_HASH: str | None = None


def _pwd_key_suffix(account_key: int | str) -> str:
    if isinstance(account_key, int):
        return f"uid:{account_key}"
    return str(account_key)


def _get_dummy_timing_hash() -> str:
    global _DUMMY_TIMING_HASH
    if _DUMMY_TIMING_HASH is None:
        _DUMMY_TIMING_HASH = PwdUtil.hash_password("Dummy#Timing2026!")
    return _DUMMY_TIMING_HASH


async def find_user_by_account(
    db: AsyncSession,
    account: str,
    *,
    with_roles_menus: bool = False,
) -> UserModel | None:
    """支持按 username 或规范化 11 位手机号（DEC-005 主登录凭证）查找未删除用户。"""
    from app.common import error_codes

    acct = (account or "").strip()
    if not acct:
        return None
    preload = ["roles", "roles.menus"] if with_roles_menus else None
    user = await UserCRUD(AuthSchema(), db).get(username=acct, preload=preload)
    if user is not None:
        return user
    if _MOBILE_LOGIN_RE.fullmatch(acct):
        stmt = select(UserModel).where(UserModel.mobile == acct, UserModel.is_deleted == False)  # noqa: E712
        if with_roles_menus:
            from app.modules.system.role.model import RoleModel

            stmt = stmt.options(selectinload(UserModel.roles).selectinload(RoleModel.menus))
        matches = (await db.execute(stmt)).scalars().unique().all()
        if len(matches) > 1:
            raise CustomException(
                msg="该手机号存在重复账号，请联系平台超级管理员处理",
                code=RET.CONFLICT.code,
                error_code=error_codes.MOBILE_ALREADY_EXISTS,
            )
        if len(matches) == 1:
            return matches[0]
    return None


async def check_password_lock(redis: Redis, account_key: int | str) -> None:
    """账号级锁定检查：连续 5 错锁 15 分钟内一切密码校验 fail closed（429）。"""
    from app.common import error_codes

    suffix = _pwd_key_suffix(account_key)
    locked = await RedisCURD(redis).get(f"{_PWD_LOCK_KEY}:{suffix}")
    if locked is not None:
        raise CustomException(
            msg="连续密码错误次数过多，账号已临时锁定，请 15 分钟后再试或联系平台超级管理员重置",
            code=RET.TOO_MANY_REQUESTS.code,
            error_code=error_codes.PASSWORD_ATTEMPTS_LOCKED,
        )


async def register_password_failure(redis: Redis, account_key: int | str) -> None:
    """原子登记一次密码失败（INCR+EXPIRE 防并发绕过）；达到阈值即锁定账号。"""
    suffix = _pwd_key_suffix(account_key)
    fail_key = f"{_PWD_FAIL_KEY}:{suffix}"
    lock_key = f"{_PWD_LOCK_KEY}:{suffix}"
    try:
        count = int(await redis.incr(fail_key))
        ttl = await redis.ttl(fail_key)
        if count == 1 or ttl == -1:
            await redis.expire(fail_key, settings.PASSWORD_FAIL_LOCK_SECONDS)
    except Exception:
        # 兼容极简 mock Redis 无 incr 场景的回退路径
        crud = RedisCURD(redis)
        raw = await crud.get(fail_key)
        if isinstance(raw, bytes):
            raw = raw.decode()
        try:
            count = (int(raw) if raw is not None else 0) + 1
        except (TypeError, ValueError):
            count = 1
        await crud.set(key=fail_key, value=str(count), expire=settings.PASSWORD_FAIL_LOCK_SECONDS)

    if count >= settings.PASSWORD_FAIL_LOCK_THRESHOLD:
        crud = RedisCURD(redis)
        await crud.set(key=lock_key, value="1", expire=settings.PASSWORD_FAIL_LOCK_SECONDS)
        await crud.delete(fail_key)
        logger.warning(f"账号连续密码错误达到阈值，已锁定 {settings.PASSWORD_FAIL_LOCK_SECONDS}s: key={suffix}")


async def clear_password_failures(redis: Redis, account_key: int | str) -> None:
    """清除失败计数与锁（登录成功 / 改密 / 平台超管受控重置密码后解除锁定）。"""
    suffix = _pwd_key_suffix(account_key)
    await RedisCURD(redis).delete(f"{_PWD_FAIL_KEY}:{suffix}", f"{_PWD_LOCK_KEY}:{suffix}")


async def verify_operator_password(db: AsyncSession, redis: Redis, *, user_id: int, password: str) -> UserModel:
    """高危操作密码复核（所有权移交等）：与登录共用账号级 5 错锁 15 分钟计数。

    明文密码绝不入日志/审计；锁定期内即使密码正确也拒绝（fail closed）。
    """
    from app.common import error_codes

    user = await UserCRUD(AuthSchema(), db).get(id=user_id)
    if not user or user.is_deleted:
        raise CustomException(msg="操作者账号不存在", code=RET.UNAUTHORIZED.code)
    await check_password_lock(redis, user.id)
    if not await PwdUtil.averify_password(plain_password=password, password_hash=user.password):
        await register_password_failure(redis, user.id)
        raise CustomException(
            msg="密码复核失败",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PASSWORD_REVERIFY_FAILED,
        )
    await clear_password_failures(redis, user.id)
    return user


def resolve_token_client(login_type: str | None) -> str:
    """登录类型 → 端标识（pc/mp）：决定按端 Token 配置（评审 T-04）。"""
    raw = (login_type or "").lower()
    if raw.startswith("wx_mini") or raw in {"mp", "mobile", "app"} or "移动" in (login_type or ""):
        return "mp"
    return "pc"


def token_profile(client: str) -> tuple[int, int, int]:
    """端 → (access 秒, refresh 滑动空闲窗口秒, 会话绝对上限秒)。"""
    if client == "mp":
        return (
            settings.MP_ACCESS_TOKEN_EXPIRE_SECONDS,
            settings.MP_REFRESH_TOKEN_EXPIRE_SECONDS,
            settings.MP_SESSION_MAX_LIFETIME_SECONDS,
        )
    if client == "pc":
        return (
            settings.PC_ACCESS_TOKEN_EXPIRE_SECONDS,
            settings.PC_REFRESH_TOKEN_EXPIRE_SECONDS,
            settings.PC_SESSION_MAX_LIFETIME_SECONDS,
        )
    return (
        settings.ACCESS_TOKEN_EXPIRE_SECONDS,
        settings.REFRESH_TOKEN_EXPIRE_SECONDS,
        settings.SESSION_MAX_LIFETIME_SECONDS,
    )


class LoginService:
    """登录认证服务"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    @staticmethod
    def _collect_permissions(
        user: UserModel,
    ) -> tuple[list[str], list[int]]:
        """收集用户角色下的权限和菜单 ID

        参数:
        - user (UserModel): 用户对象

        返回:
        - tuple[list[str], list[int]]: (permissions, menu_ids)
        """
        permissions: list[str] = []
        menu_ids: list[int] = []
        if not user.is_superuser and hasattr(user, "roles"):
            for role in user.roles:
                if role and role.status == 0:
                    if hasattr(role, "menus"):
                        for menu in role.menus:
                            if menu and menu.status == 0:
                                menu_ids.append(menu.id)
                                if menu.permission:
                                    permissions.append(menu.permission)
        return permissions, menu_ids

    @staticmethod
    async def _check_login_rate_limit(redis: Redis, request_ip: str | None) -> None:
        """登录限流（Redis 固定窗口）：防账号密码无限爆破。

        爆破类攻击必须高频请求，窗口阈值取正常用户不可能达到的次数，
        误伤概率极低；Redis 异常时放行（认证主流程优先），与全局限流策略一致。
        """
        if not request_ip or request_ip in ("unknown", "127.0.0.1", "localhost"):
            return
        key = f"login_rate_limit:{request_ip}"
        try:
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS)
            if count > settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS:
                raise CustomException(msg="登录尝试过于频繁，请稍后再试", code=RET.TOO_MANY_REQUESTS.code)
        except CustomException:
            raise
        except Exception as e:
            logger.warning(f"登录限流检查异常（已放行）: {e}")

    @classmethod
    async def authenticate_user(
        cls,
        request: Request,
        redis: Redis,
        login_form: CustomOAuth2PasswordRequestForm,
        db: AsyncSession,
        *,
        forced_login_type: str | None = None,
    ) -> LoginOutSchema:
        """用户认证（支持用户名或规范化 11 位手机号；防用户枚举；端型可由入口路由强制锁定）。"""
        from app.common import error_codes

        ua_result = ua_parser.parse(request.headers.get("user-agent") or "")
        request_ip = get_client_ip(request)
        await cls._check_login_rate_limit(redis=redis, request_ip=request_ip)
        login_location = await IpLocalUtil.resolve_location(redis, request_ip)
        _login_os = ua_result.os.family if ua_result.os else "Unknown"
        _login_browser = ua_result.user_agent.family if ua_result.user_agent else "Unknown"
        _login_username = login_form.username

        referer = request.headers.get("referer", "")
        # docs 豁免仅限非生产环境：Referer 完全由客户端控制，不能作为生产环境的安全边界
        request_from_docs = settings.ENVIRONMENT != EnvironmentEnum.PROD and referer.endswith(("docs", "redoc"))

        if settings.CAPTCHA_ENABLE and not request_from_docs:
            if not login_form.captcha_key:
                raise CustomException(msg="验证码不能为空")
            # 滑块模式：slider_complete 已验证身份，此处仅校验状态
            await CaptchaService.check_captcha(
                redis=redis,
                request=request,
                key=login_form.captcha_key,
            )

        auth = AuthSchema()
        user = await find_user_by_account(db, login_form.username, with_roles_menus=True)

        if not user:
            # 固定哑校验防时序枚举，统一返 401「账号或密码错误」
            await PwdUtil.averify_password(plain_password=login_form.password, password_hash=_get_dummy_timing_hash())
            await _write_login_log(
                username=_login_username,
                status=2,
                login_ip=request_ip,
                login_location=login_location,
                request_os=_login_os,
                request_browser=_login_browser,
                msg="账号或密码错误",
            )
            raise CustomException(msg="账号或密码错误", code=RET.UNAUTHORIZED.code)

        # 账号级防暴破：锁定期内一切密码校验 fail closed（评审 T-04 + S-01 按 user_id）
        await check_password_lock(redis, user.id)

        if not await PwdUtil.averify_password(plain_password=login_form.password, password_hash=user.password):
            await register_password_failure(redis, user.id)
            await _write_login_log(
                username=_login_username,
                status=2,
                login_ip=request_ip,
                login_location=login_location,
                request_os=_login_os,
                request_browser=_login_browser,
                msg="账号或密码错误",
            )
            raise CustomException(msg="账号或密码错误", code=RET.UNAUTHORIZED.code)
        if user.status == 1:
            await _write_login_log(
                username=_login_username,
                status=2,
                login_ip=request_ip,
                login_location=login_location,
                request_os=_login_os,
                request_browser=_login_browser,
                msg="用户已被停用",
            )
            raise CustomException(msg="用户已被停用", code=RET.FORBIDDEN.code, error_code=error_codes.USER_DISABLED)

        effective_login_type = forced_login_type or login_form.login_type
        if not effective_login_type:
            raise CustomException(msg="登录类型不能为空")
        # 先写登录日志（独立会话），再改 last_login/渐进再哈希：
        # 避免请求事务已持有写锁时另开事务写日志造成 SQLite/行锁互等（锁序：日志 → 业务写）。
        await _write_login_log(
            username=user.username,
            status=1,
            login_ip=request_ip,
            login_location=login_location,
            request_os=_login_os,
            request_browser=_login_browser,
            msg="登录成功",
        )

        await clear_password_failures(redis, user.id)
        # 渐进迁移（评审 T-04）：存量低参数哈希在登录成功后按当前策略再哈希
        if PwdUtil.needs_rehash(user.password):
            user.password = await PwdUtil.ahash_password(password=login_form.password)
            await db.flush()

        user = await UserCRUD(auth, db).update_last_login(id=user.id)
        if not user:
            raise CustomException(msg="账号或密码错误", code=RET.UNAUTHORIZED.code)

        token = await cls.create_token(
            request=request,
            redis=redis,
            user=user,
            login_type=effective_login_type,
            login_location=login_location,
            db=db,
        )

        return cls.build_login_out(token=token, user=user)

    @staticmethod
    async def prepare_user_for_login(db: AsyncSession, user: UserModel) -> UserModel:
        """登录前可用性校验并刷新最后登录时间（微信小程序 / OAuth 自动注册登录共用）。"""
        from app.common import error_codes

        if user.status == 1:
            raise CustomException(msg="用户已被停用", code=RET.FORBIDDEN.code, error_code=error_codes.USER_DISABLED)
        refreshed = await UserCRUD(AuthSchema(), db).update_last_login(id=user.id)
        if not refreshed:
            raise CustomException(msg="用户不存在")
        return refreshed

    @staticmethod
    def build_login_out(
        token: JWTOutSchema,
        user: UserModel,
        *,
        with_mobile: bool = False,
        channel: str | None = None,
    ) -> LoginOutSchema:
        """组装登录响应：令牌 + 用户基础信息（手机号登录场景额外携带 mobile）。"""
        user_info: dict[str, Any] = {
            "id": user.id,
            "username": user.username,
            "name": user.name,
            "avatar": user.avatar,
            "is_superuser": user.is_superuser,
            "must_change_password": bool(getattr(user, "pwd_must_change", False)),
        }
        if with_mobile:
            user_info["mobile"] = user.mobile
        if channel is not None:
            user_info["channel"] = channel
        return LoginOutSchema(
            access_token=token.access_token,
            refresh_token=token.refresh_token,
            expires_in=token.expires_in,
            token_type=token.token_type,
            user_info=user_info,
        )

    @staticmethod
    def _build_session_dict(
        user: UserModel,
        session_id: str,
        permissions: list[str],
        menu_ids: list[int],
        request_ip: str,
        login_location: str | None,
        ua_result: Any,
        login_type: str,
        tenant_id: int | None = None,
    ) -> dict:
        """构建会话信息字典

        参数:
        - user (UserModel): 用户对象
        - session_id (str): 会话ID
        - permissions (list[str]): 权限标识列表
        - menu_ids (list[int]): 菜单ID列表
        - request_ip (str): 请求IP
        - login_location (str): 登录地点
        - ua_result: User-Agent 解析结果
        - login_type (str): 登录类型
        - tenant_id (int | None): 所属租户ID（经 biz_tenant_user 绑定解析；平台域用户为 None）

        返回:
        - dict: 会话信息字典
        """
        return {
            "session_id": session_id,
            "user_id": user.id,
            "is_superuser": user.is_superuser,
            "user_status": user.status,
            "name": user.name,
            "user_name": user.username,
            "dept_id": user.dept_id,
            "mobile": user.mobile,
            "email": user.email,
            "gender": user.gender,
            "avatar": user.avatar,
            "permissions": permissions,
            "menu_ids": menu_ids,
            "ipaddr": request_ip,
            "login_location": login_location,
            "os": ua_result.os.family if ua_result.os else "Unknown",
            "browser": ua_result.user_agent.family if ua_result.user_agent else "Unknown",
            "login_time": user.last_login,
            "login_type": login_type,
            "tenant_id": tenant_id,
        }

    @classmethod
    async def create_token(
        cls,
        request: Request,
        redis: Redis,
        user: UserModel,
        login_type: str,
        login_location: str | None = None,
        db: AsyncSession | None = None,
        *,
        forced_token_client: str | None = None,
        channel: str | None = None,
    ) -> JWTOutSchema:
        """创建访问令牌和刷新令牌。

        login_location 由调用方在登录前置流程中已解析时直接透传（账号密码登录），
        避免同一 IP 重复解析；为 None 时（OAuth/微信直连路径）在此解析。

        db 传入时经 biz_tenant_user 绑定解析 tenant_id 写入会话快照（B0 只加字段，不改登录流程）；
        不传 db 的调用方（单元测试直签）快照 tenant_id 为 None。
        """
        session_id = str(uuid.uuid4())
        ua_result = ua_parser.parse(request.headers.get("user-agent") or "")
        request_ip = get_client_ip(request)

        if login_location is None:
            login_location = await IpLocalUtil.resolve_location(redis, request_ip)

        # 按端 Token 配置（评审 T-04）：签发时固化端与 TTL 到会话快照，
        # 滑动续期/绝对上限按会话内固化值执行（dependencies._authenticate）
        client = forced_token_client or resolve_token_client(login_type)
        effective_channel = channel or ("mp" if client == "mp" else "pc")
        access_ttl, refresh_ttl, max_lifetime = token_profile(client)
        access_expires = timedelta(seconds=access_ttl)
        refresh_expires = timedelta(seconds=refresh_ttl)

        now = datetime.now()

        # 无预加载角色的登录路径（微信 openid/手机号等）：显式查询角色与菜单，
        # 避免 _collect_permissions 在异步会话中触发懒加载（MissingGreenlet）。
        if db is not None and not user.is_superuser and "roles" not in user.__dict__:
            from sqlalchemy.orm import selectinload
            from sqlalchemy.orm.attributes import set_committed_value

            from app.modules.system.role.model import RoleModel
            from app.modules.system.user.model import UserRolesModel

            roles = (
                (
                    await db.execute(
                        select(RoleModel)
                        .join(UserRolesModel, UserRolesModel.role_id == RoleModel.id)
                        .where(UserRolesModel.user_id == user.id, RoleModel.is_deleted == False)  # noqa: E712
                        .options(selectinload(RoleModel.menus))
                    )
                )
                .scalars()
                .unique()
                .all()
            )
            set_committed_value(user, "roles", list(roles))

        permissions, menu_ids = LoginService._collect_permissions(user)

        tenant_id: int | None = None
        if db is not None and user.id:
            from app.modules.platform.member.crud import get_first_active_member  # 延迟导入：登录链路不新增导入期依赖

            # 登录是平台域动作：显式清空残留租户上下文，防钩子误过滤成员查询
            TenantRequestContext.clear()
            member = await get_first_active_member(db, user.id)
            tenant_id = member.tenant_id if member else None

        session_dict = LoginService._build_session_dict(
            user=user,
            session_id=session_id,
            permissions=permissions,
            menu_ids=menu_ids,
            request_ip=request_ip,
            login_location=login_location,
            ua_result=ua_result,
            login_type=login_type,
            tenant_id=tenant_id,
        )
        # 会话创建时间（UTC）：滑动续期的绝对存活上限判据，见 dependencies._authenticate
        session_dict["created_at"] = datetime.now(UTC).isoformat()
        session_dict["client"] = client
        session_dict["channel"] = effective_channel
        session_dict["access_ttl"] = access_ttl
        session_dict["refresh_ttl"] = refresh_ttl
        session_dict["max_lifetime"] = max_lifetime
        session_info = json.dumps(session_dict, default=str)

        # 会话信息存 Redis（完整 JSON），JWT sub 仅含 session_id
        await RedisCURD(redis).set(
            key=f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}",
            value=session_info,
            expire=refresh_ttl,
        )

        access_token = create_access_token(
            payload=JWTPayloadSchema(
                sub=session_id,
                is_refresh=False,
                exp=now + access_expires,
                channel=effective_channel,
            ),
        )
        refresh_token = create_access_token(
            payload=JWTPayloadSchema(
                sub=session_id,
                is_refresh=True,
                exp=now + refresh_expires,
                channel=effective_channel,
            ),
        )

        await RedisCURD(redis).set(
            key=f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
            value=access_token,
            expire=int(access_expires.total_seconds()),
        )

        await RedisCURD(redis).set(
            key=f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
            value=refresh_token,
            expire=int(refresh_expires.total_seconds()),
        )

        return JWTOutSchema(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=int(access_expires.total_seconds()),
            token_type=settings.TOKEN_TYPE,
        )

    @classmethod
    async def refresh_token(
        cls,
        db: AsyncSession,
        redis: Redis,
        refresh_token: str,
    ) -> JWTOutSchema:
        """刷新访问令牌"""
        token_payload: JWTPayloadSchema = decode_access_token(token=refresh_token)
        if not token_payload.is_refresh:
            raise CustomException(msg="非法凭证，请传入刷新令牌")

        session_id = token_payload.sub
        session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
        session_info = await RedisCURD(redis).get(session_key)
        if not session_info:
            raise CustomException(msg="会话已过期，请重新登录")

        # refresh token 轮换校验：必须与会话当前有效的 refresh token 一致，
        # 旧 token 被再次使用视为泄露/重放 → 撤销整个会话，强制重新登录
        crud = RedisCURD(redis)
        refresh_key = f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}"
        stored_refresh = await crud.get(refresh_key)
        if isinstance(stored_refresh, bytes):
            stored_refresh = stored_refresh.decode()
        if not stored_refresh or stored_refresh != refresh_token:
            await crud.delete(
                session_key,
                refresh_key,
                f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
            )
            logger.warning(f"检测到疑似 refresh token 重放，已撤销会话: {session_id}")
            raise CustomException(msg="刷新凭证已失效，请重新登录")

        user_id = json.loads(session_info).get("user_id")

        if not session_id or not user_id:
            raise CustomException(msg="非法凭证,无法获取会话编号或用户ID")

        auth = AuthSchema()
        user = await UserCRUD(auth, db).get(id=user_id)
        if not user:
            raise CustomException(msg="刷新token失败，用户不存在")
        if user.status == 1:
            await crud.delete(
                session_key,
                refresh_key,
                f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
            )
            raise CustomException(
                msg="用户已被停用",
                code=RET.UNAUTHORIZED.code,
                error_code=error_codes.USER_DISABLED,
            )

        # 按会话签发时固化的端配置续期（评审 T-04）；存量会话无固化值时回退全局配置
        session_data = json.loads(session_info)
        access_ttl = int(session_data.get("access_ttl") or settings.ACCESS_TOKEN_EXPIRE_SECONDS)
        refresh_ttl = int(session_data.get("refresh_ttl") or settings.REFRESH_TOKEN_EXPIRE_SECONDS)
        max_lifetime = int(session_data.get("max_lifetime") or settings.SESSION_MAX_LIFETIME_SECONDS)
        now = datetime.now()

        # 绝对最长会话：refresh 轮换只延长滑动空闲窗口，不能突破签发时固化的总存活上限
        age = 0.0
        created_at = session_data.get("created_at")
        created_at_missing = not created_at
        if created_at:
            try:
                age = (datetime.now(UTC) - datetime.fromisoformat(str(created_at))).total_seconds()
            except ValueError:
                age = float(max_lifetime)
        if age >= max_lifetime:
            await crud.delete(
                session_key,
                refresh_key,
                f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
            )
            raise CustomException(msg="会话超过最大存活时长，请重新登录", code=RET.UNAUTHORIZED.code)
        remaining = max(1, int(max_lifetime - age))
        access_ttl = min(access_ttl, remaining)
        refresh_ttl = min(refresh_ttl, remaining)
        access_expires = timedelta(seconds=access_ttl)
        refresh_expires = timedelta(seconds=refresh_ttl)

        # 延长会话信息 Redis TTL；缺 created_at 的存量会话补写起点并持久化
        await crud.expire(
            key=f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}",
            expire=refresh_ttl,
        )
        if created_at_missing:
            session_data["created_at"] = datetime.now(UTC).isoformat()
            await crud.set(
                key=session_key,
                value=json.dumps(session_data, ensure_ascii=False, default=str),
                expire=refresh_ttl,
            )

        channel = str(session_data.get("channel") or ("mp" if session_data.get("client") == "mp" else "pc"))
        access_token = create_access_token(
            payload=JWTPayloadSchema(
                sub=session_id,
                is_refresh=False,
                exp=now + access_expires,
                channel=channel,
            ),
        )

        refresh_token_new = create_access_token(
            payload=JWTPayloadSchema(
                sub=session_id,
                is_refresh=True,
                exp=now + refresh_expires,
                channel=channel,
            ),
        )

        await RedisCURD(redis).set(
            key=f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
            value=access_token,
            expire=int(access_expires.total_seconds()),
        )

        await RedisCURD(redis).set(
            key=f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
            value=refresh_token_new,
            expire=int(refresh_expires.total_seconds()),
        )

        return JWTOutSchema(
            access_token=access_token,
            refresh_token=refresh_token_new,
            token_type=settings.TOKEN_TYPE,
            expires_in=int(access_expires.total_seconds()),
        )

    @staticmethod
    async def logout(redis: Redis, token: str, *, expected_session_id: str | None = None) -> bool:
        """退出登录（S-05：兼容超 2h Access Token 正常退出，且严防跨会话 IDOR 踢人）。"""
        if token:
            try:
                payload: JWTPayloadSchema = decode_access_token(token, verify_exp=False)
            except TypeError:
                # 兼容仅接受单位置参数的单元测试桩
                payload = decode_access_token(token)
            token_session_id = payload.sub
        else:
            token_session_id = expected_session_id

        if not token_session_id:
            raise CustomException(msg="非法凭证,无法获取会话编号")
        if expected_session_id is not None and token_session_id != expected_session_id:
            raise CustomException(msg="无权退出他人会话", code=RET.FORBIDDEN.code)

        session_id = expected_session_id or token_session_id
        await RedisCURD(redis).delete(f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}")
        await RedisCURD(redis).delete(f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}")
        await RedisCURD(redis).delete(f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}")

        logger.info(f"用户退出登录成功,会话编号:{session_id}")

        return True


class CaptchaService:
    """验证码服务 — 滑块拖动模式

    滑块是纯前端交互，服务端拿不到任何可信的人机证据（拖动轨迹可以伪造），
    因此这里只能把「一次验证码」的可用范围收窄到签发它的那个来源：
    - 来源指纹绑定（IP + UA）：key 无法被批量预取后投毒给其它请求；
    - 最小驻留时长：签发后立刻回交 complete 的脚本会被拒；
    - 一次性消费：校验通过即删除，杜绝重放。
    需要真正的防机器能力，应改为服务端出题的图形/行为验证码（需前端配合）。
    """

    PENDING = "pending"
    VERIFIED = "verified"

    @staticmethod
    def _redis_key(captcha_key: str) -> str:
        return f"{RedisInitKeyConfig.CAPTCHA_CODES.key}:{captcha_key}"

    @staticmethod
    async def _read_state(redis: Redis, captcha_key: str) -> dict:
        """读取验证码状态；升级前签发的在途纯字符串状态按「无指纹、零耗时」兼容处理。"""
        raw = await RedisCURD(redis).get(CaptchaService._redis_key(captcha_key))
        if not raw:
            raise CustomException(msg="验证码已过期，请刷新")
        if isinstance(raw, bytes):
            raw = raw.decode()
        try:
            state = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return {"status": raw, "fingerprint": "", "issued_at": 0.0, "target_x": None}
        if not isinstance(state, dict):
            return {"status": "", "fingerprint": "", "issued_at": 0.0, "target_x": None}
        return {
            "status": state.get("status", ""),
            "fingerprint": state.get("fingerprint", ""),
            "issued_at": float(state.get("issued_at") or 0.0),
            "target_x": state.get("target_x"),
        }

    @staticmethod
    async def _write_state(
        redis: Redis,
        captcha_key: str,
        status: str,
        fingerprint: str,
        issued_at: float,
        target_x: int | None = None,
    ) -> None:
        await RedisCURD(redis).set(
            key=CaptchaService._redis_key(captcha_key),
            value=json.dumps(
                {
                    "status": status,
                    "fingerprint": fingerprint,
                    "issued_at": issued_at,
                    "target_x": target_x,
                }
            ),
            expire=settings.CAPTCHA_EXPIRE_SECONDS,
        )

    @staticmethod
    def _matches(state: dict, request: Request) -> bool:
        """来源是否与签发时一致（历史无指纹状态一律放行）。"""
        return not state["fingerprint"] or state["fingerprint"] == get_client_fingerprint(request)

    @staticmethod
    async def get_captcha(redis: Redis, request: Request) -> CaptchaOutSchema:
        """获取拼图验证码：服务端出题，缺口横坐标只保存在 Redis。"""
        if not settings.CAPTCHA_ENABLE:
            return CaptchaOutSchema(enable=False)

        captcha_key = get_random_character()
        puzzle = build_puzzle(captcha_key)
        await CaptchaService._write_state(
            redis=redis,
            captcha_key=captcha_key,
            status=CaptchaService.PENDING,
            fingerprint=get_client_fingerprint(request),
            issued_at=time.time(),
            target_x=puzzle["target_x"],
        )

        return CaptchaOutSchema(
            enable=settings.CAPTCHA_ENABLE,
            key=CaptchaKey(captcha_key),
            img_base=CaptchaBase64(puzzle["img_base"]),
            piece_base=CaptchaBase64(puzzle["piece_base"]),
            piece_y=puzzle["piece_y"],
            piece_width=puzzle["piece_width"],
            piece_height=puzzle["piece_height"],
            bg_width=puzzle["bg_width"],
            bg_height=puzzle["bg_height"],
        )

    @staticmethod
    async def slider_complete(
        redis: Redis,
        request: Request,
        captcha_key: str,
        position: int | None = None,
    ) -> dict:
        """校验拼图位置并标记验证通过"""
        if not captcha_key:
            raise CustomException(msg="验证码标识不能为空")

        state = await CaptchaService._read_state(redis=redis, captcha_key=captcha_key)
        if state["status"] == CaptchaService.VERIFIED:
            raise CustomException(msg="验证码已使用")
        if state["status"] != CaptchaService.PENDING:
            raise CustomException(msg="验证码状态异常，请刷新重试")
        if not CaptchaService._matches(state, request):
            logger.warning("滑块验证来源与签发来源不一致，已拒绝: key={}", captcha_key)
            raise CustomException(msg="验证码无效，请刷新重试")
        # 签发与完成可能落在不同进程/不同主机，只能用墙钟；出现负值说明时钟回拨，放行以免误伤
        target_x = state.get("target_x")
        if target_x is not None:
            if position is None:
                raise CustomException(msg="请拖动滑块完成拼图")
            if abs(int(position) - int(target_x)) > 8:
                raise CustomException(msg="拼图位置不正确，请重试")

        elapsed = time.time() - state["issued_at"]
        if 0 <= elapsed < settings.CAPTCHA_MIN_VERIFY_SECONDS:
            raise CustomException(msg="验证过于频繁，请完成滑块后重试")

        # 标记为已验证（保留签发时间与指纹，供登录时二次确认来源）
        await CaptchaService._write_state(
            redis=redis,
            captcha_key=captcha_key,
            status=CaptchaService.VERIFIED,
            fingerprint=state["fingerprint"] or get_client_fingerprint(request),
            issued_at=state["issued_at"],
            target_x=target_x,
        )

        return {"captcha_key": captcha_key, "verified": True}

    @staticmethod
    async def check_captcha(redis: Redis, request: Request, key: str) -> bool:
        """校验滑块验证码：检查 key 状态是否为 verified 并确认来源一致，通过后立即消费。"""
        state = await CaptchaService._read_state(redis=redis, captcha_key=key)
        if state["status"] != CaptchaService.VERIFIED:
            raise CustomException(msg="请先完成滑块验证")
        await RedisCURD(redis).delete(CaptchaService._redis_key(key))
        if not CaptchaService._matches(state, request):
            logger.warning("登录使用的验证码与签发来源不一致: key={}", key)
            raise CustomException(msg="验证码无效，请刷新重试")
        return True
