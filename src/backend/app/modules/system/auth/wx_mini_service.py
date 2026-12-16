"""微信小程序后端服务。

提供以下能力：
1. code2Session — 用前端 uni.login 返回的 code 换取 openid + session_key
2. get_phone_number — 用 getPhoneNumber 回调返回的 code 换取手机号（2023+ 新 API，无需 AES 解密）
3. get_qrcode — 调用 getwxacodeunlimit 生成小程序码
4. bind_wx_openid — 账号密码复核后建立 user_id ↔ openid 双向唯一绑定（评审 T-03）
5. wx_mini_login / wx_mini_phone_login — 登录编排（仅面向已注册/已绑定账号，严禁自动建号）

安全闭环（评审 T-03 / C4，fail closed）：
- 未注册手机号 / 未绑定 openid 一律拒绝，不再自动注册用户；
- SUPERADMIN / SYSADMIN / TENANT_OWNER / TENANT_ADMIN 禁止微信直接接管；
- openid 冲突、手机号重复、账号停用均拒绝并返回稳定机器错误码。

所有微信 API 调用统一走 httpx.AsyncClient，access_token 通过 Redis 缓存（TTL < 7200s）。
"""

import json
from contextlib import nullcontext
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Request
from redis.asyncio.client import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET, RedisInitKeyConfig
from app.config.setting import settings
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.redis_crud import RedisCURD
from app.modules.system.user.crud import UserCRUD
from app.modules.system.user.model import UserModel
from app.utils.ip_local_util import get_client_ip

from .schema import LoginOutSchema
from .service import LoginService

# 微信 API 基础地址
_WX_API_BASE = "https://api.weixin.qq.com"

# code2Session 接口
_CODE2SESSION_URL = f"{_WX_API_BASE}/sns/jscode2session"

# 获取 access_token（稳定版，推荐）
_ACCESS_TOKEN_URL = f"{_WX_API_BASE}/cgi-bin/stable_token"

# 获取手机号（2023+ 新 API）
_GET_PHONE_URL = f"{_WX_API_BASE}/wxa/business/getuserphonenumber"

# 生成无限制小程序码
_GET_QRCODE_URL = f"{_WX_API_BASE}/wxa/getwxacodeunlimit"


def _require_mini_credentials() -> tuple[str, str]:
    """校验小程序 AppID / AppSecret 是否已配置。"""
    app_id = settings.WX_MINI_APP_ID
    app_secret = settings.WX_MINI_APP_SECRET
    if not app_id or not app_secret:
        raise CustomException(msg="微信小程序未配置（AppID / AppSecret 为空）")
    return app_id, app_secret


async def _http_json(method: str, url: str, **kwargs: Any) -> dict:
    """发起 HTTP 请求并解析 JSON 响应。"""
    timeout = settings.HTTPX_DEFAULT_TIMEOUT
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.request(method, url, **kwargs)
        r.raise_for_status()
        try:
            return r.json()
        except json.JSONDecodeError:
            logger.error(f"微信 API 非 JSON 响应: {r.text[:500]}")
            raise


async def _get_access_token(redis: Redis) -> str:
    """获取微信小程序 access_token，优先从 Redis 缓存读取。

    微信 access_token 有效期 7200 秒，多实例共享同一 token，必须通过中央存储（Redis）缓存。
    使用 stable_token 接口（比 cgi-bin/token 更稳定，不会因并发请求导致 token 互相覆盖）。
    """
    rc = RedisCURD(redis)
    cache_key = f"{RedisInitKeyConfig.WX_MINI_ACCESS_TOKEN.key}"
    cached = await rc.get(cache_key)
    if cached:
        if isinstance(cached, bytes):
            cached = cached.decode("utf-8")
        return str(cached)

    app_id, app_secret = _require_mini_credentials()
    data = await _http_json(
        "POST",
        _ACCESS_TOKEN_URL,
        json={
            "grant_type": "client_credential",
            "appid": app_id,
            "secret": app_secret,
            "force_refresh": False,
        },
    )
    token = data.get("access_token")
    if not token:
        errmsg = data.get("errmsg") or "未知错误"
        errcode = data.get("errcode")
        raise CustomException(msg=f"获取微信 access_token 失败: [{errcode}] {errmsg}")

    # 缓存到 Redis，TTL 比微信上限少 200 秒留余量
    ttl = settings.WX_MINI_ACCESS_TOKEN_CACHE_TTL
    await rc.set(key=cache_key, value=str(token), expire=ttl)
    logger.info(f"微信小程序 access_token 已缓存，TTL={ttl}s")
    return str(token)


def _check_wx_error(data: dict, action: str) -> None:
    """统一检查微信 API 返回的 errcode。"""
    errcode = data.get("errcode")
    if errcode and errcode != 0:
        errmsg = data.get("errmsg") or "未知错误"
        raise CustomException(msg=f"微信{action}失败: [{errcode}] {errmsg}")


async def code2session(code: str) -> dict:
    """用 uni.login 返回的 code 换取 openid + session_key。

    参数:
    - code (str): 前端 uni.login 返回的临时登录凭证

    返回:
    - dict: {"openid": str, "session_key": str, "unionid": str | None}
    """
    app_id, app_secret = _require_mini_credentials()
    qs = urlencode(
        {
            "appid": app_id,
            "secret": app_secret,
            "js_code": code,
            "grant_type": "authorization_code",
        }
    )
    data = await _http_json("GET", f"{_CODE2SESSION_URL}?{qs}")
    _check_wx_error(data, "code2Session")

    openid = data.get("openid")
    session_key = data.get("session_key")
    if not openid or not session_key:
        raise CustomException(msg="微信 code2Session 返回数据不完整")

    return {
        "openid": str(openid),
        "session_key": str(session_key),
        "unionid": str(data["unionid"]) if data.get("unionid") else None,
    }


async def get_phone_number(redis: Redis, code: str) -> str:
    """用 getPhoneNumber 回调返回的 code 换取手机号。

    2023+ 微信推荐方案：前端 <button open-type="getPhoneNumber"> 回调 e.detail.code，
    后端调用此接口直接获取手机号，无需 AES 解密 encryptedData。

    参数:
    - redis (Redis): Redis 连接
    - code (str): getPhoneNumber 回调返回的动态令牌

    返回:
    - str: 纯手机号（如 13800138000）
    """
    access_token = await _get_access_token(redis)
    data = await _http_json(
        "POST",
        f"{_GET_PHONE_URL}?access_token={access_token}",
        json={"code": code},
    )
    _check_wx_error(data, "获取手机号")

    phone_info = data.get("phone_info")
    if not phone_info or not phone_info.get("phoneNumber"):
        raise CustomException(msg="微信返回手机号为空")

    return str(phone_info["phoneNumber"])


async def get_qrcode(redis: Redis, scene: str, page: str | None = None, width: int = 430) -> bytes:
    """生成无限制小程序码。

    调用 getwxacodeunlimit 接口，返回 PNG 图片二进制数据。
    注意：该接口返回的是图片二进制，不是 JSON。

    参数:
    - redis (Redis): Redis 连接
    - scene (str): 场景参数（最大 32 字符，如 "invite=abc123"）
    - page (str | None): 小程序页面路径，为空则默认主页
    - width (int): 图片宽度，默认 430px

    返回:
    - bytes: PNG 图片二进制
    """
    access_token = await _get_access_token(redis)
    payload: dict[str, Any] = {
        "scene": scene,
        "width": width,
        "auto_color": False,
        "is_hyaline": False,
    }
    if page:
        payload["page"] = page

    timeout = settings.HTTPX_DEFAULT_TIMEOUT
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(
            f"{_GET_QRCODE_URL}?access_token={access_token}",
            json=payload,
        )
        r.raise_for_status()

        # 微信接口在出错时返回 JSON（Content-Type: application/json），
        # 成功时返回 image（Content-Type: image/png 或类似）
        content_type = r.headers.get("content-type", "")
        if "json" in content_type.lower():
            # 出错了，解析错误信息
            try:
                err_data = r.json()
                _check_wx_error(err_data, "生成小程序码")
            except json.JSONDecodeError:
                pass
            raise CustomException(msg="生成小程序码失败")

        return r.content


async def is_wx_privileged_user(db: AsyncSession, user: UserModel) -> bool:
    """微信快捷接管高权判定（评审 T-03 拍板，fail closed）。

    高权账号（禁止微信手机号/openid 直接接管，必须账号密码登录）：
    - SUPERADMIN（is_superuser）；
    - 持有任一非 USER 平台角色（SYSADMIN 等，含未来新增平台角色）；
    - 任一企业当前有效 Owner（TENANT_OWNER）；
    - 任一企业当前有效企业管理员（TENANT_ADMIN）。
    """
    if user.is_superuser:
        return True
    from sqlalchemy import text

    platform_role = (
        await db.execute(
            text(
                "SELECT r.id FROM sys_role r JOIN sys_user_roles ur ON ur.role_id = r.id"
                " WHERE ur.user_id = :uid AND r.code != 'USER' AND r.status = 0 AND r.is_deleted = FALSE LIMIT 1"
            ),
            {"uid": user.id},
        )
    ).scalars().first()
    if platform_role is not None:
        return True
    tenant_privileged = (
        await db.execute(
            text(
                "SELECT m.id FROM biz_tenant_member m"
                " LEFT JOIN biz_tenant_owner o ON o.member_id = m.id AND o.is_deleted = FALSE"
                " LEFT JOIN biz_tenant_admin a ON a.member_id = m.id AND a.is_deleted = FALSE"
                " WHERE m.user_id = :uid AND m.status = 0 AND m.is_deleted = FALSE"
                " AND (o.id IS NOT NULL OR a.id IS NOT NULL) LIMIT 1"
            ),
            {"uid": user.id},
        )
    ).scalars().first()
    return tenant_privileged is not None


async def get_wx_binding_by_openid(db: AsyncSession, openid: str):
    """按 openid 查有效绑定（双向唯一约束保证至多一条）。"""
    from sqlalchemy import select

    from app.modules.system.auth.model import SysUserWxBindingModel

    return (
        (
            await db.execute(
                select(SysUserWxBindingModel).where(
                    SysUserWxBindingModel.openid == openid,
                    SysUserWxBindingModel.is_deleted == False,  # noqa: E712
                )
            )
        )
        .scalars()
        .first()
    )


async def get_wx_login_user(*, db: AsyncSession, openid: str) -> UserModel:
    """小程序 openid 登录（评审 T-03 闭环）：仅允许已绑定账号，严禁未注册自动建号。

    fail closed 分支：openid 未绑定 → 403 WX_OPENID_UNBOUND；绑定账号已删除/停用 → 拒绝；
    高权账号 → 403 WX_PRIVILEGED_TAKEOVER_FORBIDDEN（必须账号密码登录）。
    """
    from app.common import error_codes

    binding = await get_wx_binding_by_openid(db, openid)
    if not binding:
        raise CustomException(
            msg="该微信尚未绑定平台账号，请使用账号密码登录后在个人中心绑定（或联系企业管理员/平台处理）",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.WX_OPENID_UNBOUND,
        )
    user = await UserCRUD(AuthSchema(), db).get(id=binding.user_id)
    if not user or user.is_deleted:
        raise CustomException(msg="绑定的账号不存在", code=RET.UNAUTHORIZED.code)
    if await is_wx_privileged_user(db, user):
        raise CustomException(
            msg="高权限管理账号禁止使用微信直接登录，请使用账号密码登录",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.WX_PRIVILEGED_TAKEOVER_FORBIDDEN,
        )
    return await LoginService.prepare_user_for_login(db=db, user=user)


async def get_wx_phone_login_user(*, db: AsyncSession, phone: str, openid: str) -> UserModel:
    """手机号登录用户准备入口（评审 T-03 / C4 选项 A 收紧）：严禁未注册自动建号，高权禁止直接接管，且须核验 openid 已绑定同一账号。

    fail closed 分支：手机号未注册 → 403 WX_USER_NOT_REGISTERED；手机号重复（历史脏数据）
    → 409 MOBILE_ALREADY_EXISTS；高权账号 → 403 WX_PRIVILEGED_TAKEOVER_FORBIDDEN；
    openid 未绑定 → 403 WX_OPENID_UNBOUND；openid 绑定他人 → 409 WX_OPENID_CONFLICT；
    账号停用 → 拒绝。
    """
    from sqlalchemy import select

    from app.common import error_codes

    phone = phone.strip()
    users = (
        (
            await db.execute(
                select(UserModel).where(
                    UserModel.mobile == phone,
                    UserModel.is_deleted == False,  # noqa: E712
                )
            )
        )
        .scalars()
        .all()
    )
    if not users:
        raise CustomException(
            msg="该手机号尚未注册平台账号，禁止自动建号，请联系企业管理员开通",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.WX_USER_NOT_REGISTERED,
        )
    if len(users) > 1:
        # 唯一约束上线前的历史脏数据：无法确定归属，fail closed
        raise CustomException(
            msg="该手机号存在重复账号，请联系平台超级管理员处理后再登录",
            code=RET.CONFLICT.code,
            error_code=error_codes.MOBILE_ALREADY_EXISTS,
        )
    user = users[0]
    if await is_wx_privileged_user(db, user):
        raise CustomException(
            msg="高权限管理账号禁止使用微信手机号直接登录，请使用账号密码登录",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.WX_PRIVILEGED_TAKEOVER_FORBIDDEN,
        )
    binding = await get_wx_binding_by_openid(db, openid)
    if not binding:
        raise CustomException(
            msg="该微信尚未绑定平台账号，一期禁止裸手机号直登，请先通过账号密码复核完成微信绑定（wx-bind）后再登录",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.WX_OPENID_UNBOUND,
        )
    if binding.user_id != user.id:
        raise CustomException(
            msg="当前微信已绑定其他账号，与该手机号对应账号不一致，拒绝登录",
            code=RET.CONFLICT.code,
            error_code=error_codes.WX_OPENID_CONFLICT,
        )
    return await LoginService.prepare_user_for_login(db=db, user=user)


async def bind_wx_openid(
    *,
    request: Request,
    redis: Redis,
    db: AsyncSession,
    code: str,
    username: str,
    password: str,
) -> None:
    """微信 openid 绑定（评审 T-03）：账号密码复核后建立 user_id ↔ openid 双向唯一绑定。

    与登录共用账号级 5 错锁 15 分钟计数；高权账号禁止绑定（防间接接管）；
    openid 已绑定其他账号 / 账号已绑定其他 openid → 409 冲突状态机（fail closed）；
    幂等：账号已绑定同一 openid 时直接成功。明文密码绝不入日志。
    """
    from sqlalchemy import select

    from app.common import error_codes
    from app.modules.system.auth.model import SysUserWxBindingModel
    from app.modules.system.auth.service import (
        check_password_lock,
        clear_password_failures,
        find_user_by_account,
        register_password_failure,
    )
    from app.utils.password_util import PwdUtil

    request_ip = get_client_ip(request)
    await LoginService._check_login_rate_limit(redis=redis, request_ip=request_ip)

    session_data = await code2session(code=code)
    openid = session_data["openid"]

    acct = (username or "").strip()
    user = await UserCRUD(AuthSchema(), db).get(username=acct) if acct else None
    if user is None and acct:
        user = await find_user_by_account(db, acct)
    if not user or user.is_deleted:
        raise CustomException(msg="账号或密码错误", code=RET.FORBIDDEN.code)
    await check_password_lock(redis, user.id)
    if not await PwdUtil.averify_password(plain_password=password, password_hash=user.password):
        await register_password_failure(redis, user.id)
        raise CustomException(msg="账号或密码错误", code=RET.FORBIDDEN.code)
    if user.status != 0:
        raise CustomException(msg="用户已被停用", code=RET.FORBIDDEN.code, error_code=error_codes.USER_DISABLED)
    if await is_wx_privileged_user(db, user):
        raise CustomException(
            msg="高权限管理账号禁止绑定微信快捷登录，请使用账号密码登录",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.WX_PRIVILEGED_TAKEOVER_FORBIDDEN,
        )

    own_binding = (
        (
            await db.execute(
                select(SysUserWxBindingModel).where(
                    SysUserWxBindingModel.user_id == user.id,
                    SysUserWxBindingModel.is_deleted == False,  # noqa: E712
                )
            )
        )
        .scalars()
        .first()
    )
    if own_binding:
        if own_binding.openid == openid:
            await clear_password_failures(redis, user.id)
            return  # 幂等：重复绑定同一 openid
        raise CustomException(
            msg="该账号已绑定其他微信，请先解绑后再绑定",
            code=RET.CONFLICT.code,
            error_code=error_codes.WX_USER_ALREADY_BOUND,
        )
    openid_binding = await get_wx_binding_by_openid(db, openid)
    if openid_binding:
        raise CustomException(
            msg="该微信已绑定其他账号，存在接管冲突，请联系平台超级管理员核实处理",
            code=RET.CONFLICT.code,
            error_code=error_codes.WX_OPENID_CONFLICT,
        )

    try:
        tx_ctx = db.begin_nested() if isinstance(db, AsyncSession) else nullcontext()
        async with tx_ctx:
            db.add(SysUserWxBindingModel(user_id=user.id, openid=openid, unionid=session_data.get("unionid")))
            await db.flush()
    except IntegrityError as exc:
        if not isinstance(db, AsyncSession):
            await db.rollback()
        err_text = str(exc)
        if "uq_sys_user_wx_binding_openid" in err_text or "sys_user_wx_binding.openid" in err_text:
            raise CustomException(
                msg="该微信已绑定其他账号，存在接管冲突，请联系平台超级管理员核实处理",
                code=RET.CONFLICT.code,
                error_code=error_codes.WX_OPENID_CONFLICT,
            ) from exc
        if "uq_sys_user_wx_binding_user" in err_text or "sys_user_wx_binding.user_id" in err_text:
            raise CustomException(
                msg="该账号已绑定其他微信，请先解绑后再绑定",
                code=RET.CONFLICT.code,
                error_code=error_codes.WX_USER_ALREADY_BOUND,
            ) from exc
        existing_own = (
            (
                await db.execute(
                    select(SysUserWxBindingModel).where(
                        SysUserWxBindingModel.user_id == user.id,
                        SysUserWxBindingModel.is_deleted == False,  # noqa: E712
                    )
                )
            )
            .scalars()
            .first()
        )
        if existing_own:
            if existing_own.openid == openid:
                await clear_password_failures(redis, user.id)
                return
            raise CustomException(
                msg="该账号已绑定其他微信，请先解绑后再绑定",
                code=RET.CONFLICT.code,
                error_code=error_codes.WX_USER_ALREADY_BOUND,
            ) from exc
        raise CustomException(
            msg="该微信已绑定其他账号，存在接管冲突，请联系平台超级管理员核实处理",
            code=RET.CONFLICT.code,
            error_code=error_codes.WX_OPENID_CONFLICT,
        ) from exc

    from app.modules.platform.member.service import write_identity_audit

    await write_identity_audit(
        db,
        event_type="wx_bind",
        source="tenant" if not user.is_superuser else "platform",
        operator_user_id=user.id,
        user_id=user.id,
        detail={"channel": "wx_mini"},
    )
    await db.flush()
    await clear_password_failures(redis, user.id)
    logger.info(f"微信 openid 绑定成功: user_id={user.id}")


async def wx_mini_login(
    *,
    request: Request,
    redis: Redis,
    db: AsyncSession,
    code: str,
) -> LoginOutSchema:
    """小程序登录编排（评审 T-03）：IP 限流 → code → openid → 唯一绑定账号 → 签发 JWT。

    严禁未绑定自动建号；高权账号禁止微信直接接管。登录类型记为 wx_mini（移动端 Token 配置）。
    """
    request_ip = get_client_ip(request)
    await LoginService._check_login_rate_limit(redis=redis, request_ip=request_ip)
    session_data = await code2session(code=code)
    openid = session_data["openid"]
    user = await get_wx_login_user(db=db, openid=openid)
    token = await LoginService.create_token(
        request=request,
        redis=redis,
        user=user,
        login_type="wx_mini",
        db=db,
    )
    logger.info(f"微信小程序用户登录成功: {user.username}")
    return LoginService.build_login_out(token=token, user=user)


async def wx_mini_phone_login(
    *,
    request: Request,
    redis: Redis,
    db: AsyncSession,
    code: str,
    login_code: str,
) -> LoginOutSchema:
    """小程序手机号登录编排（评审 T-03 / C4 选项 A）：IP 限流 → openid + 手机号 → 已绑定校验 → 签发 JWT。

    严禁未注册自动建号；严禁未绑定 openid 裸手机号直登；高权账号禁止直接接管。登录类型记为 wx_mini_phone；
    响应额外携带手机号字段 mobile。
    """
    request_ip = get_client_ip(request)
    await LoginService._check_login_rate_limit(redis=redis, request_ip=request_ip)
    session_data = await code2session(code=login_code)
    openid = session_data["openid"]
    phone = await get_phone_number(redis=redis, code=code)
    user = await get_wx_phone_login_user(db=db, phone=phone, openid=openid)
    token = await LoginService.create_token(
        request=request,
        redis=redis,
        user=user,
        login_type="wx_mini_phone",
        db=db,
    )
    logger.info(f"微信手机号用户登录成功: {user.username}")
    return LoginService.build_login_out(token=token, user=user, with_mobile=True)


async def wx_mini_password_login(
    *,
    request: Request,
    redis: Redis,
    db: AsyncSession,
    code: str,
    username: str,
    password: str,
) -> LoginOutSchema:
    """微信小程序专用账密登录（T-01 拍板）：先经 code2session 核验小程序环境，再走账密校验与 5 错锁。

    - 不绑定 openid，不拦截 TENANT_OWNER / TENANT_ADMIN 兼任 SZ；
    - 签发 channel="mp"（放行现场实拍）且沿用 S-05 7 天 PC 档位 TTL（forced_token_client="pc"）。
    """
    import ua_parser

    from app.common import error_codes
    from app.modules.system.auth.service import (
        _get_dummy_timing_hash,
        _write_login_log,
        check_password_lock,
        clear_password_failures,
        find_user_by_account,
        register_password_failure,
    )
    from app.utils.ip_local_util import IpLocalUtil
    from app.utils.password_util import PwdUtil

    ua_result = ua_parser.parse(request.headers.get("user-agent") or "")
    request_ip = get_client_ip(request)
    await LoginService._check_login_rate_limit(redis=redis, request_ip=request_ip)
    login_location = await IpLocalUtil.resolve_location(redis, request_ip)
    login_os = ua_result.os.family if ua_result.os else "Unknown"
    login_browser = ua_result.user_agent.family if ua_result.user_agent else "Unknown"

    # 1. 强校验 wx.login code 确认请求确实源自微信小程序环境（fail closed）
    await code2session(code=code)

    # 2. 按用户名或 11 位手机号查找账号，严格保持防枚举与 5 错锁 15 分钟策略
    acct = (username or "").strip()
    user = await find_user_by_account(db, acct, with_roles_menus=True)
    if not user:
        await PwdUtil.averify_password(plain_password=password, password_hash=_get_dummy_timing_hash())
        await _write_login_log(
            username=acct,
            status=2,
            login_ip=request_ip,
            login_location=login_location,
            request_os=login_os,
            request_browser=login_browser,
            msg="账号或密码错误",
        )
        raise CustomException(msg="账号或密码错误", code=RET.UNAUTHORIZED.code)

    await check_password_lock(redis, user.id)
    if not await PwdUtil.averify_password(plain_password=password, password_hash=user.password):
        await register_password_failure(redis, user.id)
        await _write_login_log(
            username=acct,
            status=2,
            login_ip=request_ip,
            login_location=login_location,
            request_os=login_os,
            request_browser=login_browser,
            msg="账号或密码错误",
        )
        raise CustomException(msg="账号或密码错误", code=RET.UNAUTHORIZED.code)

    if user.status == 1:
        await _write_login_log(
            username=acct,
            status=2,
            login_ip=request_ip,
            login_location=login_location,
            request_os=login_os,
            request_browser=login_browser,
            msg="用户已被停用",
        )
        raise CustomException(msg="用户已被停用", code=RET.FORBIDDEN.code, error_code=error_codes.USER_DISABLED)

    await _write_login_log(
        username=user.username,
        status=1,
        login_ip=request_ip,
        login_location=login_location,
        request_os=login_os,
        request_browser=login_browser,
        msg="小程序账密登录成功",
    )
    await clear_password_failures(redis, user.id)
    if PwdUtil.needs_rehash(user.password):
        user.password = await PwdUtil.ahash_password(password=password)
        await db.flush()

    refreshed = await UserCRUD(AuthSchema(), db).update_last_login(id=user.id)
    if not refreshed:
        raise CustomException(msg="账号或密码错误", code=RET.UNAUTHORIZED.code)

    token = await LoginService.create_token(
        request=request,
        redis=redis,
        user=refreshed,
        login_type="mp_password",
        login_location=login_location,
        db=db,
        forced_token_client="pc",
        channel="mp",
    )
    logger.info(f"微信小程序专用账密登录成功: {refreshed.username}")
    return LoginService.build_login_out(token=token, user=refreshed, channel="mp")


# =================================================== #
# *************** 订阅消息发送能力 ******************* #
# =================================================== #

# 订阅消息发送接口
_SUBSCRIBE_SEND_URL = f"{_WX_API_BASE}/cgi-bin/message/subscribe/send"


async def send_subscribe_message(
    redis: Redis,
    *,
    openid: str,
    template_id: str,
    page: str | None = None,
    data: dict[str, dict[str, str]] | None = None,
) -> bool:
    """发送微信订阅消息（模板消息）。

    订阅消息必须由用户主动授权（前端 wx.requestSubscribeMessage）后才能下发；
    未授权 / 未配置模板 / 未配置 AppID 时静默跳过，不抛异常（避免影响业务主流程）。

    参数:
    - redis (Redis): Redis 连接
    - openid (str): 接收者 openid
    - template_id (str): 订阅消息模板 ID（微信公众平台申请）
    - page (str | None): 点击消息跳转的小程序页面路径
    - data (dict | None): 模板字段值，如 {"thing1": {"value": "工单已更新"}}

    返回:
    - bool: 是否发送成功（未配置/未授权返回 False，不视为错误）
    """
    # 防御性校验：未配置 AppID 或模板 ID 为空 → 静默跳过
    if not settings.WX_MINI_APP_ID or not settings.WX_MINI_APP_SECRET:
        logger.debug("订阅消息发送跳过：小程序未配置 AppID/AppSecret")
        return False
    if not template_id:
        logger.debug("订阅消息发送跳过：模板 ID 为空")
        return False
    if not openid:
        return False

    try:
        access_token = await _get_access_token(redis)
        payload: dict[str, Any] = {
            "touser": openid,
            "template_id": template_id,
            "data": data or {},
        }
        if page:
            payload["page"] = page

        resp = await _http_json(
            "POST",
            f"{_SUBSCRIBE_SEND_URL}?access_token={access_token}",
            json=payload,
        )
        errcode = resp.get("errcode")
        if errcode and errcode != 0:
            errmsg = resp.get("errmsg") or "未知错误"
            # 43101: 用户未订阅该模板（正常业务场景，不告警）
            if errcode == 43101:
                logger.debug(f"订阅消息发送跳过：用户未订阅模板 {template_id}")
            else:
                logger.warning(f"订阅消息发送失败: [{errcode}] {errmsg}")
            return False
        logger.info(f"订阅消息发送成功: template={template_id}, touser={openid[:8]}...")
        return True
    except Exception as e:
        # 静默失败：订阅消息属于增值能力，失败不影响业务主流程
        logger.warning(f"订阅消息发送异常: {e}")
        return False
