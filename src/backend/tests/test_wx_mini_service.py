"""微信小程序辅助逻辑/错误映射。"""

from __future__ import annotations

import pytest

from app.core.exceptions import CustomException
from app.modules.system.auth import wx_mini_service as wx


def test_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_ID", "id")
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_SECRET", "sec")
    assert wx._require_mini_credentials() == ("id", "sec")
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_SECRET", "")
    with pytest.raises(CustomException, match="未配置"):
        wx._require_mini_credentials()


def test_check_wx_error() -> None:
    wx._check_wx_error({"errcode": 0}, "x")
    wx._check_wx_error({}, "x")
    with pytest.raises(CustomException, match="失败"):
        wx._check_wx_error({"errcode": 40013, "errmsg": "bad"}, "登录")


async def test_code2session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_ID", "id")
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_SECRET", "sec")
    async def http(method, url, **kw): return {"openid": "o", "session_key": "s", "unionid": "u"}
    monkeypatch.setattr(wx, "_http_json", http)
    assert await wx.code2session("c") == {"openid": "o", "session_key": "s", "unionid": "u"}
    async def incomplete(method, url, **kw): return {"openid": "o"}
    monkeypatch.setattr(wx, "_http_json", incomplete)
    with pytest.raises(CustomException, match="不完整"):
        await wx.code2session("c")


async def test_access_token_cache_and_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.redis_crud import RedisCURD
    async def cached(_key): return b"cached"
    monkeypatch.setattr(RedisCURD, "get", staticmethod(cached))
    assert await wx._get_access_token(object()) == "cached"
    async def none(_key): return None
    monkeypatch.setattr(RedisCURD, "get", staticmethod(none))
    async def set_(key, value, expire=None): return True
    monkeypatch.setattr(RedisCURD, "set", staticmethod(set_))
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_ID", "id")
    monkeypatch.setattr(wx.settings, "WX_MINI_APP_SECRET", "sec")
    async def http(method, url, **kw): return {"access_token": "tok"}
    monkeypatch.setattr(wx, "_http_json", http)
    assert await wx._get_access_token(object()) == "tok"
    async def bad(method, url, **kw): return {"errcode": 40013, "errmsg": "bad"}
    monkeypatch.setattr(wx, "_http_json", bad)
    with pytest.raises(CustomException, match="access_token"):
        await wx._get_access_token(object())


async def test_get_phone_number(monkeypatch: pytest.MonkeyPatch) -> None:
    async def token(_): return "t"
    monkeypatch.setattr(wx, "_get_access_token", token)
    async def http(method, url, **kw): return {"phone_info": {"phoneNumber": "138"}}
    monkeypatch.setattr(wx, "_http_json", http)
    assert await wx.get_phone_number(object(), "code") == "138"
    async def empty(method, url, **kw): return {"phone_info": {}}
    monkeypatch.setattr(wx, "_http_json", empty)
    with pytest.raises(CustomException, match="为空"):
        await wx.get_phone_number(object(), "code")


async def test_wx_login_and_phone_login_enforce_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """C4：wx-login 与 wx-phone-login 必须在调微信 API 前先执行 IP 限流检查。"""
    from types import SimpleNamespace

    calls: list[str] = []

    async def fake_rate_limit(redis, request_ip):
        calls.append(f"rate:{request_ip}")
        raise CustomException(msg="登录尝试过于频繁，请稍后再试")

    async def boom(*args, **kwargs):
        raise AssertionError("限流拦截后不得继续调用微信接口")

    monkeypatch.setattr(wx.LoginService, "_check_login_rate_limit", staticmethod(fake_rate_limit))
    monkeypatch.setattr(wx, "code2session", boom)
    monkeypatch.setattr(wx, "get_phone_number", boom)

    req = SimpleNamespace(headers={}, client=SimpleNamespace(host="10.20.30.40"))
    with pytest.raises(CustomException, match="频繁"):
        await wx.wx_mini_login(request=req, redis=object(), db=object(), code="c1")
    with pytest.raises(CustomException, match="频繁"):
        await wx.wx_mini_phone_login(request=req, redis=object(), db=object(), code="p1", login_code="l1")
    assert calls == ["rate:10.20.30.40", "rate:10.20.30.40"]


@pytest.mark.parametrize(
    ("constraint_name", "expected_error_code"),
    [
        ("uq_sys_user_wx_binding_openid", "WX_OPENID_CONFLICT"),
        ("uq_sys_user_wx_binding_user", "WX_USER_ALREADY_BOUND"),
    ],
)
async def test_bind_wx_openid_translates_integrity_error_to_409(
    monkeypatch: pytest.MonkeyPatch, constraint_name: str, expected_error_code: str
) -> None:
    """C4：bind_wx_openid 并发命中唯一约束 IntegrityError 时必须 rollback 并稳定翻译为 409。"""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from sqlalchemy.exc import IntegrityError

    from app.common import error_codes
    from app.utils.password_util import PwdUtil

    async def ok_rate_limit(redis, request_ip):
        return None

    async def fake_c2s(code):
        return {"openid": "oid-race", "session_key": "s", "unionid": None}

    async def no_lock(redis, username):
        return None

    async def ok_verify(plain_password, password_hash):
        return True

    async def not_priv(db, user):
        return False

    async def no_binding(db, openid):
        return None

    class FakeUserCRUD:
        def __init__(self, *args): pass
        async def get(self, **kw):
            return SimpleNamespace(id=7, username="u7", password="h", status=0, is_deleted=False, is_superuser=False)

    monkeypatch.setattr(wx.LoginService, "_check_login_rate_limit", staticmethod(ok_rate_limit))
    monkeypatch.setattr(wx, "code2session", fake_c2s)
    monkeypatch.setattr(wx, "UserCRUD", FakeUserCRUD)
    monkeypatch.setattr(wx, "is_wx_privileged_user", not_priv)
    monkeypatch.setattr(wx, "get_wx_binding_by_openid", no_binding)
    monkeypatch.setattr(PwdUtil, "averify_password", staticmethod(ok_verify))
    monkeypatch.setattr("app.modules.system.auth.service.check_password_lock", no_lock)

    class EmptyResult:
        def scalars(self):
            return self

        def first(self):
            return None

    db = AsyncMock()
    db.add = MagicMock()
    db.execute = AsyncMock(return_value=EmptyResult())
    db.flush = AsyncMock(side_effect=IntegrityError("INSERT", {}, Exception(f"Duplicate entry for {constraint_name}")))
    req = SimpleNamespace(headers={}, client=SimpleNamespace(host="127.0.0.1"))

    with pytest.raises(CustomException) as exc_info:
        await wx.bind_wx_openid(request=req, redis=object(), db=db, code="c", username="u7", password="p")
    assert exc_info.value.code == 409
    assert exc_info.value.error_code == getattr(error_codes, expected_error_code)
    db.rollback.assert_awaited_once()
