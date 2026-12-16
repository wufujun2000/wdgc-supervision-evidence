import base64
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Path, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from redis.asyncio.client import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.common.response import ErrorResponse, RedirectContentResponse, ResponseSchema, SuccessResponse
from app.config.setting import settings
from app.core.base_schema import AuthSchema, JWTOutSchema
from app.core.dependencies import db_getter, get_current_user, get_current_user_for_logout, redis_getter
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.router_class import OperationLogRoute
from app.core.security import CustomOAuth2PasswordRequestForm

from .oauth_service import OAuthProvider, finish_oauth_login, start_oauth_login
from .schema import (
    CaptchaOutSchema,
    LoginOutSchema,
    MpPasswordLoginSchema,
    SliderCompleteOutSchema,
    SliderCompleteSchema,
    WxBindSchema,
    WxLoginSchema,
    WxPhoneLoginSchema,
    WxQrCodeOutSchema,
    WxQrCodeSchema,
)
from .service import (
    CaptchaService,
    LoginService,
)
from .wx_mini_service import bind_wx_openid, get_qrcode, wx_mini_login, wx_mini_password_login, wx_mini_phone_login

AuthRouter = APIRouter(route_class=OperationLogRoute, prefix="/auth", tags=["认证授权"])


@AuthRouter.post("/login", summary="登录", response_model=LoginOutSchema)
async def login_for_access_token_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    login_form: Annotated[CustomOAuth2PasswordRequestForm, Depends()],
) -> JSONResponse | LoginOutSchema:
    # S-05：账密登录入口固定签发 pc 档位（7天绝对上限），严禁客户端篡改 login_type 刷成 mp 30天
    login_result: LoginOutSchema = await LoginService.authenticate_user(
        request=request,
        redis=redis,
        login_form=login_form,
        db=db,
        forced_login_type="pc",
    )

    logger.info(f"用户{login_form.username}登录成功")

    if settings.DOCS_URL in request.headers.get("referer", ""):
        return login_result
    return SuccessResponse(data=login_result, msg="登录成功")


@AuthRouter.post("/token/refresh", summary="刷新token", response_model=ResponseSchema[JWTOutSchema])
async def get_new_token_controller(
    db: Annotated[AsyncSession, Depends(db_getter)],
    redis: Annotated[Redis, Depends(redis_getter)],
    payload: Annotated[str, Body(description="刷新token参数")],
) -> JSONResponse:
    new_token: JWTOutSchema = await LoginService.refresh_token(db=db, redis=redis, refresh_token=payload)
    return SuccessResponse(data=new_token, msg="刷新成功")


@AuthRouter.get("/captcha/get", summary="获取验证码", response_model=ResponseSchema[CaptchaOutSchema])
async def get_captcha_for_login_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
) -> JSONResponse:
    captcha: CaptchaOutSchema = await CaptchaService.get_captcha(redis=redis, request=request)
    return SuccessResponse(data=captcha, msg="获取验证码成功")


@AuthRouter.post("/captcha/slider/complete", summary="滑块验证完成", response_model=ResponseSchema[SliderCompleteOutSchema])
async def slider_complete_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    body: Annotated[SliderCompleteSchema, Body(description="滑块验证参数")],
) -> JSONResponse:
    result: dict[str, Any] = await CaptchaService.slider_complete(redis=redis, request=request, captcha_key=body.captcha_key, position=body.position)
    return SuccessResponse(data=result, msg="滑块验证成功")


@AuthRouter.post("/logout", summary="退出登录", response_model=ResponseSchema[None])
async def logout_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user_for_logout)],
    redis: Annotated[Redis, Depends(redis_getter)],
    payload: Annotated[str, Body(description="退出登录参数")] = "",
) -> JSONResponse:
    if await LoginService.logout(redis=redis, token=payload, expected_session_id=auth.session_id):
        logger.info("退出成功")
        return SuccessResponse(msg="退出成功")
    return ErrorResponse(msg="退出失败")


@AuthRouter.get("/oauth/{provider}/login", summary="第三方OAuth跳转（已停用）")
async def oauth_login_redirect_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    provider: Annotated[OAuthProvider, Path(description="wechat | qq | github | gitee")],
    redirect_uri: Annotated[str | None, Query(description="OAuth 完成后浏览器回到的前端登录页完整 URL")] = None,
) -> RedirectResponse:
    """S-03 封窗：一期关闭第三方 OAuth 登录，防止开放重定向与未授权建号。"""
    if not settings.OAUTH_ENABLE:
        raise CustomException(msg="系统已关闭第三方 OAuth 登录", code=RET.FORBIDDEN.code)
    url: str = await start_oauth_login(
        request=request,
        redis=redis,
        provider=provider,
        redirect_uri=redirect_uri,
    )
    return RedirectContentResponse(url, 302)


@AuthRouter.get("/oauth/{provider}/callback", summary="第三方OAuth回调（已停用）", include_in_schema=False)
async def oauth_callback_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    provider: Annotated[OAuthProvider, Path(description="wechat | qq | github | gitee")],
    code: Annotated[str | None, Query(description="OAuth 授权码")] = None,
    state: Annotated[str | None, Query(description="OAuth 状态参数")] = None,
) -> RedirectResponse:
    """S-03 封窗：一期关闭第三方 OAuth 登录。"""
    if not settings.OAUTH_ENABLE:
        raise CustomException(msg="系统已关闭第三方 OAuth 登录", code=RET.FORBIDDEN.code)
    url: str = await finish_oauth_login(
        request=request,
        redis=redis,
        db=db,
        provider=provider,
        code=code,
        state=state,
    )
    return RedirectContentResponse(url, 302)


# =================================================== #
# *************** 微信小程序登录端点 ***************** #
# =================================================== #


@AuthRouter.post("/wx-login", summary="微信小程序登录", response_model=ResponseSchema[LoginOutSchema])
async def wx_mini_login_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    body: Annotated[WxLoginSchema, Body(description="微信小程序登录参数")],
) -> JSONResponse:
    """微信小程序登录：openid 已绑定账号方可登录（严禁自动建号，高权禁止接管）。"""
    result: LoginOutSchema = await wx_mini_login(
        request=request,
        redis=redis,
        db=db,
        code=body.code,
    )
    return SuccessResponse(data=result, msg="登录成功")


@AuthRouter.post("/wx-bind", summary="绑定微信openid", response_model=ResponseSchema[None])
async def wx_bind_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    body: Annotated[WxBindSchema, Body(description="微信绑定参数（账号密码复核）")],
) -> JSONResponse:
    """账号密码复核后绑定 openid（评审 T-03）：高权账号禁止绑定；冲突 fail closed。"""
    await bind_wx_openid(
        request=request,
        redis=redis,
        db=db,
        code=body.code,
        username=body.username,
        password=body.password,
    )
    return SuccessResponse(msg="微信绑定成功")


@AuthRouter.post("/wx-phone-login", summary="微信小程序手机号登录", response_model=ResponseSchema[LoginOutSchema])
async def wx_mini_phone_login_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    body: Annotated[WxPhoneLoginSchema, Body(description="微信小程序手机号登录参数")],
) -> JSONResponse:
    """微信小程序手机号登录（选项 A 收紧）：须核验当前微信 openid 已完成账密绑定且与手机号账号一致。"""
    result: LoginOutSchema = await wx_mini_phone_login(
        request=request,
        redis=redis,
        db=db,
        code=body.code,
        login_code=body.login_code,
    )
    return SuccessResponse(data=result, msg="登录成功")


@AuthRouter.post("/mp-password-login", summary="微信小程序专用账密登录", response_model=ResponseSchema[LoginOutSchema])
async def mp_password_login_controller(
    request: Request,
    redis: Annotated[Redis, Depends(redis_getter)],
    db: Annotated[AsyncSession, Depends(db_getter)],
    body: Annotated[MpPasswordLoginSchema, Body(description="微信小程序专用账密登录参数")],
) -> JSONResponse:
    """T-01 拍板：核验 wx.login code 确系小程序环境，签发 channel=mp（7 天 PC 档位）。"""
    result: LoginOutSchema = await wx_mini_password_login(
        request=request,
        redis=redis,
        db=db,
        code=body.code,
        username=body.username,
        password=body.password,
    )
    return SuccessResponse(data=result, msg="登录成功")


@AuthRouter.post("/wx-qrcode/generate", summary="生成小程序码", response_model=ResponseSchema[WxQrCodeOutSchema])
async def wx_qrcode_generate_controller(
    auth: Annotated[AuthSchema, Depends(get_current_user)],
    redis: Annotated[Redis, Depends(redis_getter)],
    body: Annotated[WxQrCodeSchema, Body(description="小程序码生成参数")],
) -> JSONResponse:
    """生成无限制小程序码（S-03 封窗：必须已认证且按用户限流，防匿名刷耗微信配额）。"""
    rate_key = f"wx_qr_rate_limit:{auth.user.id}"
    try:
        count = int(await redis.incr(rate_key))
        if count == 1:
            await redis.expire(rate_key, settings.WX_QRCODE_RATE_LIMIT_WINDOW_SECONDS)
        if count > settings.WX_QRCODE_RATE_LIMIT_MAX_ATTEMPTS:
            raise CustomException(msg="小程序码生成过于频繁，请稍后再试", code=RET.TOO_MANY_REQUESTS.code)
    except CustomException:
        raise
    except Exception as e:
        logger.warning(f"小程序码限流检查异常（已放行）: {e}")

    image_bytes: bytes = await get_qrcode(
        redis=redis,
        scene=body.scene,
        page=body.page,
        width=body.width,
    )

    # 转 base64 data URI，前端可直接作为图片 src 使用
    b64: str = base64.b64encode(image_bytes).decode("utf-8")
    data_uri: str = f"data:image/png;base64,{b64}"

    return SuccessResponse(
        data=WxQrCodeOutSchema(url=data_uri),
        msg="生成成功",
    )
