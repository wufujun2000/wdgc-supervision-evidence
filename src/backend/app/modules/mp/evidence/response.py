"""媒体证据预览/哈希接口共用的禁缓存响应与异常日志辅助。"""

from fastapi.responses import JSONResponse

from app.common.response import ErrorResponse
from app.core.exceptions import CustomException
from app.core.logger import logger


def no_store_json(response: JSONResponse) -> JSONResponse:
    response.headers["Cache-Control"] = "no-store"
    return response


def no_store_error(exc: CustomException, *, media_id: int) -> JSONResponse:
    """补记告警/错误日志并保持 no-store；日志与响应均不携带物理键、VersionId 或预签名 URL。"""
    if exc.status_code >= 500:
        logger.error(
            "[证据媒体异常] media_id={} | code={} | status={} | error_code={} | msg={}",
            media_id,
            exc.code,
            exc.status_code,
            exc.error_code,
            exc.msg,
        )
    else:
        logger.warning(
            "[证据媒体异常] media_id={} | code={} | status={} | error_code={} | msg={}",
            media_id,
            exc.code,
            exc.status_code,
            exc.error_code,
            exc.msg,
        )
    response = ErrorResponse(
        msg=exc.msg,
        code=exc.code,
        status_code=exc.status_code,
        error_code=exc.error_code,
    )
    return no_store_json(response)
