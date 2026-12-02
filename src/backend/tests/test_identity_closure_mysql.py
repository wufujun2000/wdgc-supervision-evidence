"""真实 MySQL 行锁回归（DEC-002/T-01 单企业并发、T-08 单总监并发）。

默认跳过；设置 TEST_MYSQL_URL=mysql+aiomysql://... 后运行。
与 test_tenant_mysql_round2 同法：可控交错证明锁后复查互斥，不以 gather 偶然调度充数。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from unittest.mock import AsyncMock

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.member.schema import MemberBindSchema
from app.modules.platform.member.service import MemberService
from app.modules.system.user.model import UserModel
from app.modules.tenant.member.model import BizTenantMemberModel, BizTenantOwnerModel
from app.modules.tenant.project.schema import ProjectAssignSchema
from app.modules.tenant.project.service import TenantProjectService

pytestmark = pytest.mark.skipif(not os.getenv("TEST_MYSQL_URL"), reason="需要 TEST_MYSQL_URL 真实 MySQL")


class _PauseAfterUserLock:
    """在账号行锁（UPDATE sys_user SET status=status）成功后暂停，制造受控交错。"""

    def __init__(self, session, ready: asyncio.Event, resume: asyncio.Event):
        self.session = session
        self.ready = ready
        self.resume = resume

    def __getattr__(self, name):
        return getattr(self.session, name)

    async def execute(self, statement, *args, **kwargs):
        result = await self.session.execute(statement, *args, **kwargs)
        if "update sys_user set status = status" in str(statement).lower() and not self.ready.is_set():
            self.ready.set()
            await self.resume.wait()
        return result


async def test_mysql_concurrent_bind_same_user_single_winner(test_client) -> None:
    """同一账号并发绑定两家企业：账号行锁序列化，锁后复查仅一成一 409。"""
    engine = create_async_engine(
        os.environ["TEST_MYSQL_URL"], execution_options={"isolation_level": "READ COMMITTED"}, pool_size=3, max_overflow=1
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:10]
    redis = AsyncMock()
    redis.keys = AsyncMock(return_value=[])
    ent_a = ent_b = user_id = None
    try:
        async with sessions() as db:
            a = EnterpriseModel(enterprise_code=f"ICBIND-A-{suffix}", name=f"并发绑定A-{suffix}", status=1)
            b = EnterpriseModel(enterprise_code=f"ICBIND-B-{suffix}", name=f"并发绑定B-{suffix}", status=1)
            user = UserModel(username=f"icbind_{suffix}", password="x", name=f"icbind_{suffix}", status=0)
            db.add_all([a, b, user])
            await db.flush()
            ent_a, ent_b, user_id = a.id, b.id, user.id
            await db.commit()

        ready, resume = asyncio.Event(), asyncio.Event()

        async def bind(tenant_id: int, paused: bool) -> str:
            async with sessions() as db:
                session = _PauseAfterUserLock(db, ready, resume) if paused else db
                try:
                    service = MemberService(AuthSchema(user=CoreUserSchema(id=0, is_superuser=True)), session)
                    await service.bind(tenant_id, MemberBindSchema(user_id=user_id, reason="并发绑定"), redis)
                    return "committed"
                except CustomException as exc:
                    await db.rollback()
                    return f"CustomException:{exc.code}"
                except Exception as exc:  # noqa: BLE001
                    await db.rollback()
                    return f"{type(exc).__name__}: {exc}"

        first = asyncio.create_task(bind(ent_a, paused=True))
        await asyncio.wait_for(ready.wait(), 20)
        second = asyncio.create_task(bind(ent_b, paused=False))
        # 第二事务必须阻塞在第一事务持有的账号行锁上
        await asyncio.sleep(1.0)
        assert not second.done(), "第二绑定未被账号行锁阻塞（锁失效）"
        resume.set()
        outcomes = await asyncio.gather(first, second)
        assert outcomes.count("committed") == 1, outcomes
        assert outcomes.count("CustomException:409") == 1, outcomes

        async with sessions() as db:
            active = (
                await db.execute(
                    sa.text("SELECT COUNT(*) FROM biz_tenant_member WHERE user_id = :uid AND status = 0 AND is_deleted = FALSE"),
                    {"uid": user_id},
                )
            ).scalar_one()
            assert active == 1
    finally:
        resume.set()
        TenantRequestContext.clear()
        async with sessions() as db:
            for tid in (ent_a, ent_b):
                if tid is not None:
                    await db.execute(sa.text("DELETE FROM plat_identity_audit WHERE tenant_id = :tid"), {"tid": tid})
                    await db.execute(sa.text("DELETE FROM plat_owner_transfer_audit WHERE tenant_id = :tid"), {"tid": tid})
                    await db.execute(sa.text("DELETE FROM biz_tenant_owner WHERE tenant_id = :tid"), {"tid": tid})
                    await db.execute(sa.text("DELETE FROM biz_tenant_member WHERE tenant_id = :tid"), {"tid": tid})
                    await db.execute(sa.text("DELETE FROM plat_enterprise WHERE id = :tid"), {"tid": tid})
            if user_id is not None:
                await db.execute(sa.text("DELETE FROM sys_user WHERE id = :uid"), {"uid": user_id})
            await db.commit()
        await engine.dispose()


class _PauseAfterProjectLock:
    """在项目行锁（UPDATE biz_project SET status=status）成功后暂停。"""

    def __init__(self, session, ready: asyncio.Event, resume: asyncio.Event):
        self.session = session
        self.ready = ready
        self.resume = resume

    def __getattr__(self, name):
        return getattr(self.session, name)

    async def execute(self, statement, *args, **kwargs):
        result = await self.session.execute(statement, *args, **kwargs)
        if "update biz_project set status = status" in str(statement).lower() and not self.ready.is_set():
            self.ready.set()
            await self.resume.wait()
        return result


async def test_mysql_concurrent_sz_assign_single_winner(test_client) -> None:
    """双成员并发任命同一项目 SZ：项目行锁序列化，锁后复查仅一成一 409。"""
    engine = create_async_engine(
        os.environ["TEST_MYSQL_URL"], execution_options={"isolation_level": "READ COMMITTED"}, pool_size=3, max_overflow=1
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:10]
    redis = AsyncMock()
    redis.keys = AsyncMock(return_value=[])
    tenant_id = project_id = owner_uid = None
    member_ids: list[int] = []
    try:
        async with sessions() as db:
            ent = EnterpriseModel(enterprise_code=f"ICSZ-{suffix}", name=f"并发总监-{suffix}", status=1)
            users = [UserModel(username=f"icsz_{suffix}_{p}", password="x", name=f"icsz_{suffix}_{p}", status=0) for p in "oab"]
            db.add_all([ent, *users])
            await db.flush()
            tenant_id, owner_uid = ent.id, users[0].id
            members = [BizTenantMemberModel(tenant_id=tenant_id, user_id=u.id, status=0) for u in users]
            db.add_all(members)
            await db.flush()
            owner_member_id = members[0].id
            member_ids = [m.id for m in members[1:]]
            db.add(BizTenantOwnerModel(tenant_id=tenant_id, member_id=owner_member_id, version=1))
            await db.flush()
            project_id = (
                await db.execute(
                    sa.text(
                        "INSERT INTO biz_project (project_code, name, status, tenant_id, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:code, '并发总监项目', 0, :tid, :uuid, FALSE, NOW(), NOW())"
                    ),
                    {"code": f"PRJ-{suffix.upper()}", "tid": tenant_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
            await db.commit()

        ready, resume = asyncio.Event(), asyncio.Event()

        async def assign(member_id: int, paused: bool) -> str:
            async with sessions() as db:
                TenantRequestContext.set(TenantRequestContext(tenant_id=tenant_id, member_id=owner_member_id))
                session = _PauseAfterProjectLock(db, ready, resume) if paused else db
                try:
                    service = TenantProjectService(AuthSchema(user=CoreUserSchema(id=owner_uid, is_superuser=False)), session)
                    await service.assign(project_id, ProjectAssignSchema(member_id=member_id, role_code="SZ"))
                    return "committed"
                except CustomException as exc:
                    await db.rollback()
                    return f"CustomException:{exc.code}"
                except Exception as exc:  # noqa: BLE001
                    await db.rollback()
                    return f"{type(exc).__name__}: {exc}"
                finally:
                    TenantRequestContext.clear()

        first = asyncio.create_task(assign(member_ids[0], paused=True))
        await asyncio.wait_for(ready.wait(), 20)
        second = asyncio.create_task(assign(member_ids[1], paused=False))
        await asyncio.sleep(1.0)
        assert not second.done(), "第二任命未被项目行锁阻塞（锁失效）"
        resume.set()
        outcomes = await asyncio.gather(first, second)
        assert outcomes.count("committed") == 1, outcomes
        assert outcomes.count("CustomException:409") == 1, outcomes

        async with sessions() as db:
            active_sz = (
                await db.execute(
                    sa.text("SELECT COUNT(*) FROM biz_project_member WHERE project_id = :pid AND role_code = 'SZ' AND status = 0"),
                    {"pid": project_id},
                )
            ).scalar_one()
            assert active_sz == 1
    finally:
        resume.set()
        TenantRequestContext.clear()
        if tenant_id is not None:
            async with sessions() as db:
                await db.execute(sa.text("DELETE FROM plat_identity_audit WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project_member_hazard WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project_member WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM plat_owner_transfer_audit WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_owner WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_member WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM plat_enterprise WHERE id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM sys_user WHERE username LIKE :pat"), {"pat": f"icsz_{suffix}_%"})
                await db.commit()
        await engine.dispose()


async def test_mysql_member_disable_appointments_snapshot(test_client) -> None:
    """停用成员（真实库）：同事务卸任任命＋撤销 Admin，快照行保留。"""
    engine = create_async_engine(
        os.environ["TEST_MYSQL_URL"], execution_options={"isolation_level": "READ COMMITTED"}, pool_size=2, max_overflow=1
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:10]
    redis = AsyncMock()
    redis.keys = AsyncMock(return_value=[])
    tenant_id = owner_uid = None
    try:
        async with sessions() as db:
            ent = EnterpriseModel(enterprise_code=f"ICDIS-{suffix}", name=f"停用快照-{suffix}", status=1)
            users = [UserModel(username=f"icdis_{suffix}_{p}", password="x", name=f"icdis_{suffix}_{p}", status=0) for p in "om"]
            db.add_all([ent, *users])
            await db.flush()
            tenant_id, owner_uid = ent.id, users[0].id
            owner = BizTenantMemberModel(tenant_id=tenant_id, user_id=users[0].id, status=0)
            target = BizTenantMemberModel(tenant_id=tenant_id, user_id=users[1].id, status=0)
            db.add_all([owner, target])
            await db.flush()
            db.add(BizTenantOwnerModel(tenant_id=tenant_id, member_id=owner.id, version=1))
            await db.flush()
            project_id = (
                await db.execute(
                    sa.text(
                        "INSERT INTO biz_project (project_code, name, status, tenant_id, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:code, '停用快照项目', 0, :tid, :uuid, FALSE, NOW(), NOW())"
                    ),
                    {"code": f"PRJ-{suffix.upper()}", "tid": tenant_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
            appointment_id = (
                await db.execute(
                    sa.text(
                        "INSERT INTO biz_project_member (project_id, member_id, role_code, status, tenant_id, uuid, is_deleted,"
                        " created_time, updated_time) VALUES (:pid, :mid, 'SP', 0, :tid, :uuid, FALSE, NOW(), NOW())"
                    ),
                    {"pid": project_id, "mid": target.id, "tid": tenant_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
            await db.execute(
                sa.text(
                    "INSERT INTO biz_project_member_hazard (project_member_id, hazard_code, tenant_id, uuid, is_deleted,"
                    " created_time, updated_time) VALUES (:apid, '01', :tid, :uuid, FALSE, NOW(), NOW())"
                ),
                {"apid": appointment_id, "tid": tenant_id, "uuid": uuid.uuid4().hex},
            )
            await db.execute(
                sa.text(
                    "INSERT INTO biz_tenant_admin (member_id, tenant_id, uuid, is_deleted, created_time, updated_time)"
                    " VALUES (:mid, :tid, :uuid, FALSE, NOW(), NOW())"
                ),
                {"mid": target.id, "tid": tenant_id, "uuid": uuid.uuid4().hex},
            )
            target_member_id = target.id
            owner_member_id = owner.id
            await db.commit()

        async with sessions() as db:
            # 租户服务要求「当前有效 Owner」成员上下文；这里由测试 Owner 发起停用
            TenantRequestContext.set(TenantRequestContext(tenant_id=tenant_id, member_id=owner_member_id))
            from app.modules.tenant.member.service import TenantMemberService

            service = TenantMemberService(AuthSchema(user=CoreUserSchema(id=owner_uid, is_superuser=False)), db)
            await service.disable_member(target_member_id, redis)
            TenantRequestContext.clear()

        async with sessions() as db:
            row = dict(
                (
                    await db.execute(
                        sa.text(
                            "SELECT m.status AS member_status,"
                            " (SELECT COUNT(*) FROM biz_tenant_admin a WHERE a.member_id = m.id) AS admin_rows,"
                            " (SELECT COUNT(*) FROM biz_project_member pm WHERE pm.member_id = m.id AND pm.status = 0) AS active_appts,"
                            " (SELECT COUNT(*) FROM biz_project_member pm WHERE pm.member_id = m.id AND pm.status = 1) AS retired_appts,"
                            " (SELECT COUNT(*) FROM biz_project_member_hazard h JOIN biz_project_member pm ON pm.id = h.project_member_id"
                            "  WHERE pm.member_id = m.id) AS hazard_rows"
                            " FROM biz_tenant_member m WHERE m.id = :mid"
                        ),
                        {"mid": target_member_id},
                    )
                ).mappings().one()
            )
            assert row["member_status"] == 1
            assert row["admin_rows"] == 0, "停用必须同事务撤销 Admin"
            assert row["active_appts"] == 0, "停用必须同事务卸任全部在任任命"
            assert row["retired_appts"] == 1 and row["hazard_rows"] == 1, "卸任行与危大范围快照必须保留"
            audit = (
                await db.execute(
                    sa.text("SELECT COUNT(*) FROM plat_identity_audit WHERE tenant_id = :tid AND event_type = 'member_disable'"),
                    {"tid": tenant_id},
                )
            ).scalar_one()
            assert audit == 1
    finally:
        TenantRequestContext.clear()
        if tenant_id is not None:
            async with sessions() as db:
                await db.execute(sa.text("DELETE FROM plat_identity_audit WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_admin_permission WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_admin WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project_member_hazard WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project_member WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_owner WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_member WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM plat_enterprise WHERE id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM sys_user WHERE username LIKE :pat"), {"pat": f"icdis_{suffix}_%"})
                await db.commit()
        await engine.dispose()
