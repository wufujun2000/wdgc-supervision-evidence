import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, Header, Request, WebSocket
from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET, RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.redis_crud import RedisCURD
from app.core.security import OAuth2Schema, decode_access_token
from app.core.tenant_context import TenantRequestContext


async def db_getter() -> AsyncGenerator[AsyncSession, None]:
    """数据库会话 — 请求级生命周期管理。

    一个 HTTP 请求内所有 SQL 共享同一个事务：要么全成功，要么全失败。
    读操作也走这个事务（牺牲一点 MVCC 隔离换取读已写一致性）。
    """
    async with async_db_session() as session, session.begin():
        try:
            yield session
        finally:
            # 请求结束即清理租户上下文：防残留上下文误过滤后续平台域查询/登录绑定解析
            TenantRequestContext.clear()


async def redis_getter(request: Request) -> Redis:
    """获取Redis连接

    参数:
    - request (Request): 请求对象

    返回:
    - Redis: Redis连接
    """
    return request.app.state.redis


async def get_current_user(
    db: AsyncSession = Depends(db_getter),
    redis: Redis = Depends(redis_getter),
    token: str = Depends(OAuth2Schema),
    x_tenant_id: int | None = Header(default=None, alias="X-Tenant-Id"),
    request: Request = None,
) -> AuthSchema:
    """获取当前用户（X-Tenant-Id 仅作租户选择，成员归属由服务端校验）"""
    # M-04：平台域请求（如专门权限的所有权移交）不被操作者所属租户的冻结状态误拦；
    # 系统/租户域保持 H-02 冻结即失效语义
    path = request.url.path if request is not None else ""
    allow_frozen_platform = path.startswith(("/platform/", "/api/v1/platform/"))
    # C1：平台权限账号缺省解析下的公共自查（current/info）不清退会话，保留兜底移交入口；
    allow_frozen_self_info = path in ("/system/user/current/info", "/api/v1/system/user/current/info")
    return await _authenticate(
        token,
        db,
        redis,
        selected_tenant_id=x_tenant_id,
        allow_frozen_platform=allow_frozen_platform,
        allow_frozen_self_info=allow_frozen_self_info,
        request_path=path,
    )


async def get_current_user_for_logout(
    db: AsyncSession = Depends(db_getter),
    redis: Redis = Depends(redis_getter),
    token: str = Depends(OAuth2Schema),
    x_tenant_id: int | None = Header(default=None, alias="X-Tenant-Id"),
    request: Request = None,
) -> AuthSchema:
    """登出专用认证依赖：仍校验 ACCESS_TOKEN:{sid} 与用户存在性，但允许已过期的 Access JWT 正常退出。"""
    path = request.url.path if request is not None else "/system/auth/logout"
    return await _authenticate(
        token,
        db,
        redis,
        selected_tenant_id=x_tenant_id,
        allow_frozen_platform=True,
        allow_frozen_self_info=True,
        request_path=path,
        allow_expired_access=True,
    )


WS_TOKEN_SUBPROTOCOL = "access_token"


def get_websocket_token(websocket: WebSocket) -> tuple[str | None, str | None]:
    """解析 WebSocket 握手携带的令牌。

    优先读取 Sec-WebSocket-Protocol 中的 "access_token.<jwt>"：令牌不出现在 URL 中，
    不会进入网关/服务的 access log。小程序等无法自定义子协议的客户端仍可用 ?token= 兜底。

    参数:
    - websocket (WebSocket): WebSocket 连接对象。

    返回:
    - tuple[str | None, str | None]: (令牌, 握手需回显的子协议)；无令牌时返回 (None, None)。
    """
    for proto in websocket.headers.get("sec-websocket-protocol", "").split(","):
        proto = proto.strip()
        if proto.startswith(f"{WS_TOKEN_SUBPROTOCOL}."):
            token = proto[len(f"{WS_TOKEN_SUBPROTOCOL}.") :]
            if token:
                return token, WS_TOKEN_SUBPROTOCOL
    return websocket.query_params.get("token"), None


async def websocket_authenticate(websocket: WebSocket) -> tuple[AuthSchema, str | None]:
    """WebSocket 握手认证：解析令牌并校验（含强制改密拦截），失败抛 CustomException。

    返回:
    - tuple[AuthSchema, str | None]: (认证信息, 握手需回显的子协议)。
    """
    token, subprotocol = get_websocket_token(websocket)
    if not token:
        raise CustomException(msg="未提供认证令牌")
    ws_path = getattr(getattr(websocket, "url", None), "path", "") or "/ws"
    try:
        async with async_db_session() as db:
            auth = await _authenticate(token, db, websocket.app.state.redis, request_path=ws_path)
    finally:
        TenantRequestContext.clear()
    return auth, subprotocol


async def _purge_session(redis: Redis, session_id: str) -> None:
    """清理会话全套 Redis 键（USER_SESSION/ACCESS/REFRESH），停用/冻结会话不留存。"""
    await RedisCURD(redis).delete(
        f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}",
        f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
        f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
    )


async def _authenticate(
    token: str,
    db: AsyncSession,
    redis: Redis,
    selected_tenant_id: int | None = None,
    allow_frozen_platform: bool = False,
    allow_frozen_self_info: bool = False,
    request_path: str = "",
    allow_expired_access: bool = False,
) -> AuthSchema:
    """核心认证逻辑（HTTP 与 WebSocket 共享）"""
    from app.common import error_codes

    # 每次认证先清空租户上下文：TestClient 复用线程/后台任务防串号
    TenantRequestContext.clear()
    if not token:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 处理Bearer token（兼容无空格/无前缀输入，避免 IndexError）
    if token.startswith("Bearer"):
        token = token[len("Bearer") :].strip()
        if not token:
            raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # S-05：默认强制校验 Access JWT exp（仅登出端点允许超 2h Access Token 正常退出）
    payload = decode_access_token(token, verify_exp=not allow_expired_access)
    if not payload or payload.is_refresh:
        raise CustomException(msg="非法凭证", code=RET.INVALID_CREDENTIALS.code)

    session_id = payload.sub
    if not session_id:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    crud = RedisCURD(redis)
    session_key = f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}"
    raw = await crud.get(session_key)
    if not raw:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)
    user_info = json.loads(raw)

    # 校验 session 数据完整性
    if not user_info.get("session_id"):
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # S-05：核验 ACCESS_TOKEN:{session_id} 存在且与当前令牌一致，阻断轮换后旧 Access Token 继续使用
    # （仅登出端点在真实 Redis 中 2h ACCESS_TOKEN 已自然过期但 USER_SESSION 存活时允许继续退出）
    access_key = f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}"
    stored_access = await crud.get(access_key)
    if isinstance(stored_access, bytes):
        stored_access = stored_access.decode()
    if stored_access is None:
        if not allow_expired_access:
            raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)
    elif stored_access != token:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 滑动过期续期：以 USER_SESSION 为存活判据与续期主体，且受绝对上限约束；
    # 续期窗口/绝对上限取会话签发时固化的按端配置（评审 T-04），存量会话回退全局配置
    if settings.TOKEN_SLIDING_EXPIRE:
        refresh_ttl = int(user_info.get("refresh_ttl") or settings.REFRESH_TOKEN_EXPIRE_SECONDS)
        max_lifetime = int(user_info.get("max_lifetime") or settings.SESSION_MAX_LIFETIME_SECONDS)
        # 绝对上限每次请求都校验：滑动续期只能延长空闲窗口，绝不能延长总存活时间
        created_at = user_info.get("created_at")
        expired = False
        remaining = refresh_ttl
        if created_at:
            try:
                age = (datetime.now(UTC) - datetime.fromisoformat(str(created_at))).total_seconds()
            except ValueError:
                expired = True
            else:
                expired = age >= max_lifetime
                remaining = max(1, int(max_lifetime - age))
        else:
            # 存量会话无 created_at：补写当前时间作为兜底起点，不误杀在线用户
            user_info["created_at"] = datetime.now(UTC).isoformat()
            await crud.set(
                key=session_key,
                value=json.dumps(user_info, ensure_ascii=False, default=str),
                expire=refresh_ttl,
            )
        if expired:
            await crud.delete(
                session_key,
                access_key,
                f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
            )
            raise CustomException(msg="会话超过最大存活时长，请重新登录", code=RET.UNAUTHORIZED.code)
        session_ttl = await crud.ttl(key=session_key)
        target_ttl = min(refresh_ttl, remaining)
        if session_ttl == -1:
            # 历史数据无 TTL：补设兜底过期，防止永不过期的会话
            await crud.expire(key=session_key, expire=target_ttl)
        elif 0 < session_ttl < refresh_ttl // 2:
            # 仅续期 USER_SESSION，Refresh JWT 的延长统一在 /token/refresh 轮换重签中完成
            await crud.expire(key=session_key, expire=target_ttl)

    username = user_info.get("user_name")
    if not username:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    user_status = user_info.get("user_status", 0)
    user_id = user_info.get("user_id")

    if user_status == 1:
        await _purge_session(redis, session_id)
        raise CustomException(msg="用户已被停用", code=RET.UNAUTHORIZED.code, error_code=error_codes.USER_DISABLED)

    if not user_id:
        raise CustomException(msg="认证已失效", code=RET.UNAUTHORIZED.code)

    # 每请求查库校验用户仍存在且未删除：token 只证明签发时身份，不证明现在。
    from app.modules.system.user.model import UserModel  # 延迟导入：core 导入期不依赖业务层（守卫不变式 3）

    user_obj = (
        (
            await db.execute(select(UserModel).where(UserModel.id == user_id, UserModel.is_deleted == False))  # noqa: E712
        )
        .scalars()
        .first()
    )
    if not user_obj:
        await _purge_session(redis, session_id)
        raise CustomException(msg="用户不存在", code=RET.UNAUTHORIZED.code)

    # H-02：实时校验用户启用状态（sys_user 0=启用 1=停用），快照 user_status 可能滞后
    if user_obj.status != 0:
        await _purge_session(redis, session_id)
        raise CustomException(msg="用户已被停用", code=RET.UNAUTHORIZED.code, error_code=error_codes.USER_DISABLED)

    # 首次登录/受控重置后强制改密（评审 T-03/T-04 + S-05）：改密、登出、自查与刷新外的请求（含 WebSocket）一律 403。
    allowed_suffixes = (
        "/system/user/password/change",
        "/system/auth/logout",
        "/system/auth/token/refresh",
        "/system/user/current/info",
    )
    if user_obj.pwd_must_change and (not request_path or not request_path.endswith(allowed_suffixes)):
        raise CustomException(
            msg="首次登录或密码已被重置，请先修改密码后再操作",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PASSWORD_MUST_CHANGE,
        )

    # ADR-001：经有效租户成员（status=0）解析 tenant_id + member_id；X-Tenant-Id 仅作选择
    from app.modules.platform.enterprise.model import EnterpriseModel  # 延迟导入：core 导入期不依赖业务层
    from app.modules.tenant.member.model import BizTenantMemberModel

    members = (
        (
            await db.execute(
                select(BizTenantMemberModel)
                .where(
                    BizTenantMemberModel.user_id == user_id,
                    BizTenantMemberModel.status == 0,
                    BizTenantMemberModel.is_deleted == False,  # noqa: E712
                )
                .order_by(BizTenantMemberModel.id)
            )
        )
        .scalars()
        .all()
    )
    tenant_id: int | None = None
    member_id: int | None = None
    if selected_tenant_id is not None:
        target = next((m for m in members if m.tenant_id == selected_tenant_id), None)
        if target is None:
            raise CustomException(msg="当前账号不是所选租户的有效成员", code=RET.FORBIDDEN.code)
        tenant_id, member_id = target.tenant_id, target.id
    elif members:
        # C1：缺省解析优先未冻结租户的最早有效成员，首租户冻结不误杀其余正常租户；
        # 全部冻结时回退最早成员，由下方冻结校验统一拦截
        active_tenant_ids = set(
            (
                await db.execute(
                    select(EnterpriseModel.id).where(
                        EnterpriseModel.id.in_({m.tenant_id for m in members}),
                        EnterpriseModel.status == 1,
                        EnterpriseModel.is_deleted == False,  # noqa: E712
                    )
                )
            )
            .scalars()
            .all()
        )
        chosen = next((m for m in members if m.tenant_id in active_tenant_ids), members[0])
        tenant_id, member_id = chosen.tenant_id, chosen.id
    elif user_info.get("is_impersonated"):
        # 代管穿透（平台二期 P-PC-03 预留）：超管不做成员，目标租户来自会话快照
        tenant_id = user_info.get("tenant_id")
    if tenant_id is not None:
        enterprise = (
            (
                await db.execute(
                    select(EnterpriseModel).where(EnterpriseModel.id == tenant_id, EnterpriseModel.is_deleted == False)  # noqa: E712
                )
            )
            .scalars()
            .first()
        )
        platform_privileged = user_obj.is_superuser or any(
            str(p).startswith("module_platform:") for p in user_info.get("permissions", [])
        )
        # 自查豁免仅限缺省解析（selected_tenant_id is None）：客户端显式 X-Tenant-Id
        # 选中冻结租户时，无论是否平台权限账号一律拦截清退（H-02 语义不变）
        if (
            (not enterprise or enterprise.status != 1)
            and not allow_frozen_platform
            and not (allow_frozen_self_info and selected_tenant_id is None and platform_privileged)
        ):
            await _purge_session(redis, session_id)
            raise CustomException(msg="企业租户已被冻结", code=RET.UNAUTHORIZED.code, error_code=error_codes.ENTERPRISE_FROZEN)

    user = CoreUserSchema.model_validate(user_obj)
    user.tenant_id = tenant_id

    # B-04：平台域与系统域路由不注入租户上下文，防止平台全库 ORM 操作被租户钩子误过滤
    is_platform_or_system = request_path.startswith(("/platform/", "/api/v1/platform/", "/system/", "/api/v1/system/"))
    if not is_platform_or_system:
        TenantRequestContext.set(
            TenantRequestContext(
                tenant_id=tenant_id,
                member_id=member_id,
                is_impersonated=bool(user_info.get("is_impersonated", False)),
                impersonator_id=user_info.get("impersonator_id"),
                read_only=bool(user_info.get("read_only", False)),
            )
        )

    channel = str(user_info.get("channel") or ("mp" if user_info.get("client") == "mp" else "pc"))
    return AuthSchema(
        user=user,
        permissions=user_info.get("permissions", []),
        menu_ids=user_info.get("menu_ids", []),
        session_id=session_id,
        channel=channel,
    )


async def require_mp_channel(auth: Annotated[AuthSchema, Depends(get_current_user)]) -> AuthSchema:
    """EX-11 采集渠道守卫：现场实拍证据上传仅允许小程序渠道（channel=mp），拒收 PC 渠道。"""
    from app.common import error_codes

    if auth.channel != "mp":
        raise CustomException(
            msg="PC 端仅支持台账查阅、批注与证据包导出，现场采集请使用微信小程序相机实拍",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.CAPTURE_CHANNEL_FORBIDDEN,
        )
    return auth


class AuthPermission:
    """权限验证类"""

    def __init__(
        self,
        permissions: list[str] | None = None,
    ) -> None:
        """初始化权限验证

        参数:
        - permissions (list[str] | None): 权限标识列表。
        """
        self.permissions = permissions or []

    async def __call__(self, auth: AuthSchema = Depends(get_current_user)) -> AuthSchema:
        """调用权限验证

        参数:
        - auth (AuthSchema): 认证信息对象。

        返回:
        - AuthSchema: 已认证的权限信息对象。
        """
        user = auth.user
        if user.id is None or user.is_superuser:
            return auth

        if not self.permissions:
            return auth

        if "*" in self.permissions or "*:*:*" in self.permissions:
            return auth

        user_permissions = set[Any](auth.permissions)

        if not user_permissions:
            raise CustomException(msg="无权限操作", code=RET.FORBIDDEN.code)

        if not any(perm in user_permissions for perm in self.permissions):
            logger.error(f"用户缺少任何所需的权限: {self.permissions}")
            raise CustomException(msg="无权限操作", code=RET.NO_PERMISSION.code)

        return auth


async def require_platform_domain_only(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(db_getter)],
) -> AuthSchema:
    """M-01/P1-02 纵深域隔离：阻止任何在职租户成员或带租户上下文请求进入平台域控制器。"""
    from app.common import error_codes
    from app.core.tenant_context import cleared_tenant_context
    from app.modules.tenant.member.model import BizTenantMemberModel

    if auth.user.tenant_id is not None:
        raise CustomException(
            msg="租户成员账号禁止访问平台域管理接口（平台域与租户域严格隔离）",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
        )
    with cleared_tenant_context():
        active_member_id = await db.scalar(
            select(BizTenantMemberModel.id)
            .where(
                BizTenantMemberModel.user_id == auth.user.id,
                BizTenantMemberModel.status == 0,
                BizTenantMemberModel.is_deleted.is_(False),
            )
            .limit(1)
        )
    if active_member_id is not None:
        raise CustomException(
            msg="在职租户成员账号禁止访问平台域管理接口（平台域与租户域严格隔离）",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
        )
    return auth
