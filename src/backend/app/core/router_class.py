import json
import re
import time
from collections.abc import Callable, Coroutine
from typing import Any, TypedDict

from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.background import BackgroundTask
from starlette.types import Receive, Scope, Send

from app.config.setting import settings
from app.core.database import async_db_session
from app.core.logger import logger
from app.utils.ip_local_util import get_client_ip

_SENSITIVE_KEYS: set[str] = {
    "password",
    "passwd",
    "old_password",
    "new_password",
    "confirm_password",
    # 开通租户/租户新建成员自动生成初始密码：仅本次响应返回一次，操作日志 response_json 同样脱敏
    "admin_initial_password",
    "initial_password",
    "captcha_key",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "apikey",
    "secret",
    "client_secret",
    "secret_key",
    "authorization",
    "private_key",
    "passphrase",
    "login_code",
    "session_key",
    "openid",
    "unionid",
    "cookie",
    "access_key",
    "secret_access_key",
    "mobile",
    "phone",
}
_SENSITIVE_SUBSTRINGS: tuple[str, ...] = ("password", "token", "secret", "authorization", "private_key", "passphrase")
_NON_SECRET_KEYS: set[str] = {"must_change_password", "pwd_must_change"}
_SENSITIVE_AUTH_PATHS: tuple[str, ...] = (
    "/system/auth/login",
    "/system/auth/token/refresh",
    "/system/auth/logout",
    "/system/auth/wx-login",
    "/system/auth/wx-phone-login",
    "/system/auth/wx-bind",
    "/system/auth/mp-password-login",
    "/system/user/password/",
    "/platform/user-admin/",
)
_JWT_REGEX = re.compile(r"eyJ[A-Za-z0-9_-]{6,}\.eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}")
_REDACTED = "******"
_MAX_LOG_BODY_BYTES = 64 * 1024


async def _read_bounded_request_body(request: Request) -> bytes | None:
    """最多读取 64KiB+1 字节；超限立即停止并关闭流，绝不调用无界 request.body()。"""
    payload = bytearray()
    stream = request.stream()
    try:
        async for chunk in stream:
            if not chunk:
                continue
            payload.extend(chunk[: _MAX_LOG_BODY_BYTES + 1 - len(payload)])
            if len(payload) > _MAX_LOG_BODY_BYTES:
                return None
    finally:
        aclose = getattr(stream, "aclose", None)
        if aclose is not None:
            await aclose()
    return bytes(payload)


def _is_sensitive_key(key: Any, val: Any = None) -> bool:
    k = str(key).lower()
    if k in _NON_SECRET_KEYS:
        return False
    if k == "code" and isinstance(val, str):
        return True
    return k in _SENSITIVE_KEYS or any(sub in k for sub in _SENSITIVE_SUBSTRINGS)


def _redact_text(text: str) -> str:
    return _JWT_REGEX.sub(_REDACTED, text)


def _redact_sensitive(obj: Any) -> Any:
    """递归脱敏 dict/list 中的敏感字段，并对字符串中的 JWT 片段兜底脱敏。"""
    if isinstance(obj, dict):
        return {k: (_REDACTED if _is_sensitive_key(k, v) else _redact_sensitive(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_sensitive(item) for item in obj]
    if isinstance(obj, str):
        return _redact_text(obj)
    return obj


class OperationLogRecord(TypedDict):
    """操作日志落库记录（字段与 OperationLogModel 对应，定义与消费同处）。"""

    username: str
    request_path: str
    request_method: str
    request_payload: str
    response_code: int
    response_json: str
    process_time: str
    description: str
    request_ip: str


async def _write_operation_log_async(log_data: OperationLogRecord) -> None:
    """落库操作日志（BackgroundTask 中执行；失败仅告警，不影响响应）。"""
    from app.modules.system.log.model import OperationLogModel  # 延迟导入：core 导入期不依赖业务层（守卫不变式 3）

    try:
        async with async_db_session() as session, session.begin():
            session.add(OperationLogModel(**log_data))
    except Exception:
        logger.exception("操作日志写入失败: path={}", log_data.get("request_path"))


class OperationLogRoute(APIRoute):
    """操作日志路由 — 按配置的 HTTP 方法自动记录请求/响应并在请求事务提交退出后落库。"""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        pending: list[OperationLogRecord] = []
        scope["_operation_log_pending"] = pending
        try:
            await super().handle(scope, receive, send)
        finally:
            scope.pop("_operation_log_pending", None)
        for log_data in pending:
            await _write_operation_log_async(log_data)

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            start = time.perf_counter()
            response: Response = await original_route_handler(request)

            if request.method not in settings.OPERATION_RECORD_METHOD:
                return response
            route: APIRoute = request.scope.get("route", None)

            try:
                oper_param: dict[str, Any] = {}
                content_type = request.headers.get("Content-Type", "").lower()
                is_sensitive_path = any(p in request.url.path for p in _SENSITIVE_AUTH_PATHS)
                stream_consumed = bool(getattr(request, "_stream_consumed", False))
                cached_body = getattr(request, "_body", None)
                cached_form = getattr(request, "_form", None)

                def _log_body(payload: bytes) -> None:
                    if not payload:
                        return
                    try:
                        parsed = json.loads(payload.decode())
                        if isinstance(parsed, str) and (is_sensitive_path or _JWT_REGEX.search(parsed)):
                            oper_param["body"] = _REDACTED
                        else:
                            oper_param["body"] = _redact_sensitive(parsed)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        raw_text = payload.decode("utf-8", errors="ignore")
                        oper_param["body"] = _REDACTED if is_sensitive_path else _redact_text(raw_text)

                def _log_form(form_data: Any) -> None:
                    # 过滤 UploadFile 对象并脱敏凭据字段
                    oper_param["form"] = {
                        k: (_REDACTED if _is_sensitive_key(k) else _redact_text(str(v)))
                        for k, v in form_data.items()
                        if not hasattr(v, "read")
                    }

                def _log_stream_metadata(body_state: str) -> None:
                    oper_param["content_type"] = request.headers.get("Content-Type", "")
                    oper_param["content_length"] = request.headers.get("Content-Length", "")
                    oper_param["body"] = body_state

                if content_type.startswith("application/octet-stream"):
                    # 二进制流可能尚未被路由消费；读取会耗尽流或触发 Stream consumed，只记安全元数据。
                    _log_stream_metadata("stream consumed" if stream_consumed else "omitted")
                elif stream_consumed:
                    # 流已被消费时禁止再 await body()/form()；普通 JSON/form 仅复用框架缓存，否则记录安全元数据。
                    is_json_content = "application/json" in content_type or content_type.endswith("+json")
                    if content_type.startswith(("multipart/form-data", "application/x-www-form-urlencoded")) and cached_form is not None:
                        _log_form(cached_form)
                    elif is_json_content and cached_body is not None:
                        _log_body(cached_body)
                    else:
                        _log_stream_metadata("stream consumed")
                elif content_type.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
                    if cached_form is not None:
                        _log_form(cached_form)
                    else:
                        try:
                            _log_form(await request.form())
                        except Exception:
                            oper_param["form"] = {}
                elif cached_body is not None:
                    _log_body(cached_body)
                else:
                    content_length = request.headers.get("Content-Length")
                    declared_length: int | None = None
                    if content_length is not None:
                        try:
                            declared_length = int(content_length)
                        except ValueError:
                            declared_length = None
                    if declared_length is not None and declared_length > _MAX_LOG_BODY_BYTES:
                        _log_stream_metadata("omitted")
                    else:
                        payload = await _read_bounded_request_body(request)
                        if payload is None:
                            _log_stream_metadata("omitted")
                        else:
                            _log_body(payload)

                if request.path_params:
                    oper_param["path_params"] = dict(request.path_params)

                log_payload = json.dumps(oper_param, ensure_ascii=False)
                if len(log_payload) > 2000:
                    log_payload = "请求参数过长"

                is_json = "application/json" in response.headers.get("Content-Type", "").lower()
                if is_json:
                    # 响应体同样脱敏：登录/刷新响应含 access_token，明文入库等于 token 泄露
                    try:
                        response_str = json.dumps(_redact_sensitive(json.loads(bytes(response.body).decode())), ensure_ascii=False)
                        if len(response_str) > 4000:
                            response_str = json.dumps({"truncated": True}, ensure_ascii=False)
                        response_data = response_str.encode()
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        response_data = b"{}"
                else:
                    response_data = b"{}"

                log_data: OperationLogRecord = {
                    "username": str(getattr(getattr(request.state, "ctx", None), "user_username", None) or "unknown"),
                    "request_path": request.url.path,
                    "request_method": request.method,
                    "request_payload": log_payload,
                    "response_code": response.status_code,
                    "response_json": bytes(response_data).decode(),
                    "process_time": f"{(time.perf_counter() - start):.2f}s",
                    "description": (route.summary or "") if route else "",
                    "request_ip": get_client_ip(request),
                }
                pending_logs = request.scope.get("_operation_log_pending")
                if isinstance(pending_logs, list):
                    pending_logs.append(log_data)
                else:
                    response.background = BackgroundTask(_write_operation_log_async, log_data)
            except Exception:
                logger.warning("操作日志采集异常: {}", request.url.path, exc_info=True)
            return response

        return custom_route_handler
