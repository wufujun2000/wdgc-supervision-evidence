"""用户改密/重置/忘记密码/注册分支。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import CustomException
from app.modules.system.user.schema import ResetPasswordSchema, UserChangePasswordSchema, UserForgetPasswordSchema, UserRegisterSchema
from app.modules.system.user.service import UserService


def _svc(monkeypatch, crud):
    import app.modules.system.user.service as mod
    monkeypatch.setattr(mod, "UserCRUD", crud)
    s = UserService.__new__(UserService)
    s.auth = SimpleNamespace(user=SimpleNamespace(id=1))
    s.db = AsyncMock()
    return s


async def test_change_password(monkeypatch: pytest.MonkeyPatch) -> None:
    class U:
        def __init__(self, *a): pass
        async def get_or_404(self, **kw): return SimpleNamespace(id=1, password="old", pwd_must_change=False, username="abc")
        async def change_password(self, **kw): self.changed = kw
    s = _svc(monkeypatch, U)
    async def detail(id): return "ok"
    s.detail = detail
    import app.modules.system.user.service as mod
    async def verify(plain_password, password_hash): return plain_password == "rightpass"
    monkeypatch.setattr(mod.PwdUtil, "averify_password", staticmethod(verify))
    async def hash_pwd(password): return "Hashed123!x"
    monkeypatch.setattr(mod.PwdUtil, "ahash_password", staticmethod(hash_pwd))
    with pytest.raises(CustomException, match="原密码"):
        await s.change_password(UserChangePasswordSchema(old_password="wrongpass", new_password="Abc123!x"))
    assert await s.change_password(UserChangePasswordSchema(old_password="rightpass", new_password="Abc123!x")) == "ok"


async def test_change_password_clears_must_change_and_purges_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    """首次改密：解除强制改密标记、提交后清退旧会话并清除防暴破计数（评审 T-04）。"""
    user = SimpleNamespace(id=1, password="old", pwd_must_change=True, username="abc")

    class U:
        def __init__(self, *a): pass
        async def get_or_404(self, **kw): return user
        async def change_password(self, **kw): self.changed = kw
    s = _svc(monkeypatch, U)
    async def detail(id): return "ok"
    s.detail = detail
    import app.modules.system.user.service as mod
    async def verify(plain_password, password_hash): return True
    monkeypatch.setattr(mod.PwdUtil, "averify_password", staticmethod(verify))
    async def hash_pwd(password): return "Hashed123!x"
    monkeypatch.setattr(mod.PwdUtil, "ahash_password", staticmethod(hash_pwd))
    purged: list[set[int]] = []
    cleared: list[str] = []

    async def fake_purge(redis, user_ids):
        purged.append(user_ids)
        return 1

    async def fake_clear(redis, username):
        cleared.append(username)

    monkeypatch.setattr("app.modules.platform.member.service.purge_user_sessions", fake_purge)
    monkeypatch.setattr("app.modules.system.auth.service.clear_password_failures", fake_clear)

    assert await s.change_password(UserChangePasswordSchema(old_password="x" * 8, new_password="Abc123!x"), redis=object()) == "ok"
    assert user.pwd_must_change is False
    assert purged == [{1}]
    assert cleared == ["abc"]


async def test_reset_and_forget_password(monkeypatch: pytest.MonkeyPatch) -> None:
    class U:
        def __init__(self, *a): pass
        async def get_or_404(self, **kw): return SimpleNamespace(id=2, is_superuser=False)
        async def change_password(self, **kw): self.changed = kw
        async def get(self, **kw): return None
    s = _svc(monkeypatch, U)
    async def detail(id): return "ok"
    s.detail = detail
    import app.modules.system.user.service as mod
    async def hash_pwd(password): return "Hashed123!x"
    monkeypatch.setattr(mod.PwdUtil, "ahash_password", staticmethod(hash_pwd))
    assert await s.reset_password(ResetPasswordSchema(id=2, password="Abc123!x")) == "ok"
    assert await s.forget_password(UserForgetPasswordSchema(username="abc")) is None
    class U2(U):
        async def get_or_404(self, **kw): return SimpleNamespace(id=2, is_superuser=True)
    s2 = _svc(monkeypatch, U2)
    with pytest.raises(CustomException, match="超级管理员"):
        await s2.reset_password(ResetPasswordSchema(id=2, password="Abc123!x"))


async def test_register(monkeypatch: pytest.MonkeyPatch) -> None:
    class U:
        def __init__(self, *a): pass
        async def get(self, **kw): return None
        async def create(self, data): return SimpleNamespace(id=1)
        async def set(self, *a, **kw): return None
    s = _svc(monkeypatch, U)
    async def detail(id): return "ok"
    s.detail = detail
    import app.modules.system.user.service as mod
    async def hash_pwd(password): return "Hashed123!x"
    monkeypatch.setattr(mod.PwdUtil, "ahash_password", staticmethod(hash_pwd))
    assert await s.register(UserRegisterSchema(username="abc", password="Abc123!x", name="A")) == "ok"
    class U2(U):
        async def get(self, **kw): return SimpleNamespace(id=2)
    s2 = _svc(monkeypatch, U2)
    with pytest.raises(CustomException, match="相同用户"):
        await s2.register(UserRegisterSchema(username="abc", password="Abc123!x", name="A"))
