"""真实 MySQL 8.0 B1 节点库与项目换锁回归测试（C1 / M2）。

默认跳过；设置 TEST_MYSQL_URL=mysql+aiomysql://... 后运行。
真实覆盖：
1. 215 JSON 装载 → 导入 → publish_version（验证 C1 case/sum 条件计数在 MySQL 8.0 无 FILTER WHERE 语法报错）；
2. 租户扩展（A-册-E序）→ 项目锁版本 → 同秒连续换锁 v1→v2→v1（验证 M2 显式 lock_version 无秒级壁钟误报 409）→ 装配；
3. 并发换锁可控交错：项目行锁串行化＋lock_version 乐观锁仅一成一 409。
"""

from __future__ import annotations

import asyncio
import os
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.common.enums import RET
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.member.model import PlatIdentityAuditModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService, load_standard_nodes_json
from app.modules.system.user.model import UserModel
from app.modules.tenant.member.model import BizTenantMemberModel, BizTenantOwnerModel
from app.modules.tenant.node_ext.model import BizProjectBaselineLockModel
from app.modules.tenant.node_ext.schema import ProjectBaselineRelockSchema, TenantNodeExtCreateSchema
from app.modules.tenant.node_ext.service import (
    ProjectBaselineLockService,
    TenantNodeExtService,
    TenantProjectBaselineService,
)

pytestmark = pytest.mark.skipif(not os.getenv("TEST_MYSQL_URL"), reason="需要 TEST_MYSQL_URL 真实 MySQL")

REPO_ROOT = Path(__file__).resolve().parents[3]
NODES_JSON = REPO_ROOT / "docs" / "04-baseline-data" / "standard_nodes_215_v20261130.json"


async def test_mysql_b1_publish_lock_assemble_and_same_second_relock(test_client) -> None:
    """C1 + M2：真实 MySQL 8.0 下 215 节点发布、同秒连续换锁 v1→v2→v1、装配闭环。"""
    engine = create_async_engine(
        os.environ["TEST_MYSQL_URL"], execution_options={"isolation_level": "READ COMMITTED"}, pool_size=2, max_overflow=1
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:10]
    tenant_id = project_id = v1_id = v2_id = None
    try:
        async with sessions() as db:
            ent = EnterpriseModel(enterprise_code=f"B1MY-{suffix}", name=f"B1MySQL-{suffix}", status=1)
            db.add(ent)
            await db.flush()
            tenant_id = ent.id
            project_id = (
                await db.execute(
                    sa.text(
                        "INSERT INTO biz_project (project_code, name, status, tenant_id, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:code, 'B1 MySQL项目', 0, :tid, :uuid, FALSE, NOW(), NOW())"
                    ),
                    {"code": f"PRJ-{suffix.upper()}", "tid": tenant_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
            await db.commit()

        rows = load_standard_nodes_json(NODES_JSON)
        async with sessions() as db:
            baseline = BaselineService(db)
            v1_draft = await baseline.create_draft_version(
                BaselineVersionCreateSchema(version_code=f"my-v1-{suffix}", name=f"MySQL基线1-{suffix}")
            )
            v1_id = v1_draft.id
            assert await baseline.import_nodes(v1_id, rows) == 215
            published_v1 = await baseline.publish_version(v1_id)
            assert (published_v1.node_count, published_v1.v_count, published_v1.p_count) == (215, 14, 201)

            v2_draft = await baseline.create_draft_version(
                BaselineVersionCreateSchema(version_code=f"my-v2-{suffix}", name=f"MySQL基线2-{suffix}")
            )
            v2_id = v2_draft.id
            await baseline.import_nodes(
                v2_id,
                [
                    StandardNodeRowSchema(
                        node_code="A-1-1",
                        volume=1,
                        seq=1,
                        category_code="01",
                        stage_code="01",
                        capture_mode="P",
                        process_name="升级节点",
                    )
                ],
            )
            await baseline.publish_version(v2_id)

        async with sessions() as db:
            ext = await TenantNodeExtService(db).create_extension(
                tenant_id,
                TenantNodeExtCreateSchema(node_code="A-4-E1", stage_code="02", capture_mode="P", process_name="MySQL扩展"),
                base_version_id=v1_id,
            )
            assert ext.category_code == "04"

        async with sessions() as db:
            lock_svc = ProjectBaselineLockService(db)
            lock1 = await lock_svc.lock(tenant_id, project_id, v1_id)
            assert lock1.lock_version == 1 and lock1.status == 0
            assembled1 = await lock_svc.assemble_project_nodes(tenant_id, project_id)
            assert len(assembled1.standard_nodes) == 215
            assert [node.node_code for node in assembled1.extension_nodes] == ["A-4-E1"]

            # M2：同秒内连续换锁 v1 → v2 → v1 不得因 MySQL DATETIME 秒级精度误报 409
            lock2 = await lock_svc.lock(tenant_id, project_id, v2_id)
            assert lock2.lock_version == 2 and lock2.baseline_version_id == v2_id
            lock3 = await lock_svc.lock(tenant_id, project_id, v1_id)
            assert lock3.lock_version == 3 and lock3.baseline_version_id == v1_id

            # 过时 expected_lock_version 必须被 409 拒绝
            with pytest.raises(CustomException) as exc_info:
                await lock_svc.lock(tenant_id, project_id, v2_id, expected_lock_version=1)
            assert exc_info.value.code == RET.CONFLICT.code

            history = (
                await db.scalars(
                    sa.select(BizProjectBaselineLockModel)
                    .where(BizProjectBaselineLockModel.project_id == project_id)
                    .order_by(BizProjectBaselineLockModel.lock_version)
                )
            ).all()
            assert [(h.lock_version, h.baseline_version_id, h.status) for h in history] == [
                (1, v1_id, 1),
                (2, v2_id, 1),
                (3, v1_id, 0),
            ]
    finally:
        async with sessions() as db:
            if tenant_id is not None:
                await db.execute(sa.text("DELETE FROM biz_project_baseline_lock WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_node_ext WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project WHERE tenant_id = :tid"), {"tid": tenant_id})
            for vid in (v1_id, v2_id):
                if vid is not None:
                    await db.execute(sa.text("DELETE FROM plat_standard_node WHERE version_id = :vid"), {"vid": vid})
                    await db.execute(sa.text("DELETE FROM plat_node_baseline_version WHERE id = :vid"), {"vid": vid})
            if tenant_id is not None:
                await db.execute(sa.text("DELETE FROM plat_enterprise WHERE id = :tid"), {"tid": tenant_id})
            await db.commit()
        await engine.dispose()


class _PauseAfterProjectLock:
    """在项目行锁（UPDATE biz_project SET status=status）成功后暂停，制造受控交错。"""

    def __init__(self, session, ready: asyncio.Event, resume: asyncio.Event):
        self.session = session
        self.ready = ready
        self.resume = resume

    def __getattr__(self, name):
        return getattr(self.session, name)

    async def execute(self, statement, *args, **kwargs):
        result = await self.session.execute(statement, *args, **kwargs)
        if "update biz_project set status" in str(statement).lower() and not self.ready.is_set():
            self.ready.set()
            await self.resume.wait()
        return result


async def test_mysql_b1_concurrent_relock_single_winner(test_client) -> None:
    """M2：真实 MySQL 下并发换锁受控交错，项目行锁阻塞＋lock_version 冲突拒绝仅一成一 409。"""
    engine = create_async_engine(
        os.environ["TEST_MYSQL_URL"], execution_options={"isolation_level": "READ COMMITTED"}, pool_size=3, max_overflow=1
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:10]
    tenant_id = project_id = v1_id = v2_id = None
    ready, resume = asyncio.Event(), asyncio.Event()
    try:
        async with sessions() as db:
            ent = EnterpriseModel(enterprise_code=f"B1RACE-{suffix}", name=f"B1并发-{suffix}", status=1)
            db.add(ent)
            await db.flush()
            tenant_id = ent.id
            project_id = (
                await db.execute(
                    sa.text(
                        "INSERT INTO biz_project (project_code, name, status, tenant_id, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:code, 'B1并发项目', 0, :tid, :uuid, FALSE, NOW(), NOW())"
                    ),
                    {"code": f"PRJ-{suffix.upper()}", "tid": tenant_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
            await db.commit()

        async with sessions() as db:
            baseline = BaselineService(db)
            ids: list[int] = []
            for idx, tag in enumerate(("r1", "r2"), start=1):
                d = await baseline.create_draft_version(
                    BaselineVersionCreateSchema(version_code=f"my-{tag}-{suffix}", name=f"并发-{tag}-{suffix}")
                )
                await baseline.import_nodes(
                    d.id,
                    [
                        StandardNodeRowSchema(
                            node_code="A-1-1",
                            volume=1,
                            seq=1,
                            category_code="01",
                            stage_code="01",
                            capture_mode="P",
                            process_name=f"并发节点{idx}",
                        )
                    ],
                )
                ids.append((await baseline.publish_version(d.id)).id)
            v1_id, v2_id = ids

        async def _do_lock(version_id: int, paused: bool) -> str:
            async with sessions() as db:
                session = _PauseAfterProjectLock(db, ready, resume) if paused else db
                try:
                    await ProjectBaselineLockService(session).lock(
                        tenant_id, project_id, version_id, expected_lock_version=0
                    )
                    return "committed"
                except CustomException as exc:
                    await db.rollback()
                    return f"CustomException:{exc.code}"

        first = asyncio.create_task(_do_lock(v1_id, paused=True))
        await asyncio.wait_for(ready.wait(), 20)
        second = asyncio.create_task(_do_lock(v2_id, paused=False))
        await asyncio.sleep(1.0)
        assert not second.done(), "第二换锁未被项目行锁阻塞（锁失效）"
        resume.set()
        outcomes = await asyncio.gather(first, second)
        assert outcomes.count("committed") == 1, outcomes
        assert outcomes.count(f"CustomException:{RET.CONFLICT.code}") == 1, outcomes

        async with sessions() as db:
            active_rows = (
                await db.scalars(
                    sa.select(BizProjectBaselineLockModel).where(
                        BizProjectBaselineLockModel.project_id == project_id,
                        BizProjectBaselineLockModel.status == 0,
                    )
                )
            ).all()
            assert len(active_rows) == 1 and active_rows[0].lock_version == 1
    finally:
        resume.set()
        async with sessions() as db:
            if tenant_id is not None:
                await db.execute(sa.text("DELETE FROM biz_project_baseline_lock WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project WHERE tenant_id = :tid"), {"tid": tenant_id})
            for vid in (v1_id, v2_id):
                if vid is not None:
                    await db.execute(sa.text("DELETE FROM plat_standard_node WHERE version_id = :vid"), {"vid": vid})
                    await db.execute(sa.text("DELETE FROM plat_node_baseline_version WHERE id = :vid"), {"vid": vid})
            if tenant_id is not None:
                await db.execute(sa.text("DELETE FROM plat_enterprise WHERE id = :tid"), {"tid": tenant_id})
            await db.commit()
        await engine.dispose()


async def test_mysql_p201_concurrent_idempotent_relock_single_audit(test_client) -> None:
    """P2-01：真实 MySQL 下未传 expected_lock_version 并发同目标 relock，仅记 1 条审计且仅 1 个新锁定行。"""
    engine = create_async_engine(
        os.environ["TEST_MYSQL_URL"], execution_options={"isolation_level": "READ COMMITTED"}, pool_size=3, max_overflow=1
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    suffix = uuid.uuid4().hex[:10]
    tenant_id = project_id = user_id = member_id = v1_id = v2_id = None
    ready, resume = asyncio.Event(), asyncio.Event()
    try:
        async with sessions() as db:
            ent = EnterpriseModel(enterprise_code=f"P201-{suffix}", name=f"P201并发-{suffix}", status=1)
            user = UserModel(username=f"p201_{suffix}", password="x", name=f"p201_{suffix}", status=0)
            db.add_all([ent, user])
            await db.flush()
            tenant_id, user_id = ent.id, user.id
            member = BizTenantMemberModel(
                tenant_id=tenant_id, user_id=user_id, emp_no=f"EMP-{suffix[:6].upper()}", status=0
            )
            db.add(member)
            await db.flush()
            member_id = member.id
            db.add(BizTenantOwnerModel(tenant_id=tenant_id, member_id=member_id, version=1))
            project_id = (
                await db.execute(
                    sa.text(
                        "INSERT INTO biz_project (project_code, name, status, tenant_id, uuid, is_deleted, created_time, updated_time)"
                        " VALUES (:code, 'P201并发项目', 0, :tid, :uuid, FALSE, NOW(), NOW())"
                    ),
                    {"code": f"PRJ-{suffix.upper()}", "tid": tenant_id, "uuid": uuid.uuid4().hex},
                )
            ).lastrowid
            await db.commit()

        async with sessions() as db:
            baseline = BaselineService(db)
            ids: list[int] = []
            for idx, tag in enumerate(("p1", "p2"), start=1):
                d = await baseline.create_draft_version(
                    BaselineVersionCreateSchema(version_code=f"p201-{tag}-{suffix}", name=f"P201-{tag}-{suffix}")
                )
                await baseline.import_nodes(
                    d.id,
                    [
                        StandardNodeRowSchema(
                            node_code="A-1-1",
                            volume=1,
                            seq=1,
                            category_code="01",
                            stage_code="01",
                            capture_mode="P",
                            process_name=f"P201节点{idx}",
                        )
                    ],
                )
                ids.append((await baseline.publish_version(d.id)).id)
            v1_id, v2_id = ids
            await ProjectBaselineLockService(db).lock(tenant_id, project_id, v1_id, expected_lock_version=0)

        async def _do_relock(paused: bool) -> bool:
            async with sessions() as db:
                session = _PauseAfterProjectLock(db, ready, resume) if paused else db
                TenantRequestContext.set(TenantRequestContext(tenant_id=tenant_id, member_id=member_id))
                try:
                    auth = AuthSchema(user=CoreUserSchema(id=user_id, tenant_id=tenant_id))
                    res = await TenantProjectBaselineService(auth, session).relock_project(
                        project_id,
                        ProjectBaselineRelockSchema(baseline_version_id=v2_id, reason="并发幂等换锁"),
                    )
                    return res.changed
                finally:
                    TenantRequestContext.clear()

        first = asyncio.create_task(_do_relock(paused=True))
        await asyncio.wait_for(ready.wait(), 20)
        second = asyncio.create_task(_do_relock(paused=False))
        await asyncio.sleep(1.0)
        assert not second.done(), "第二并发换锁未被项目行锁阻塞"
        resume.set()
        changed_flags = await asyncio.gather(first, second)
        assert sorted(changed_flags) == [False, True], changed_flags

        async with sessions() as db:
            locks = (
                await db.scalars(
                    sa.select(BizProjectBaselineLockModel).where(
                        BizProjectBaselineLockModel.project_id == project_id,
                        BizProjectBaselineLockModel.status == 0,
                    )
                )
            ).all()
            assert len(locks) == 1 and locks[0].baseline_version_id == v2_id and locks[0].lock_version == 2
            audit_cnt = await db.scalar(
                sa.select(sa.func.count(PlatIdentityAuditModel.id)).where(
                    PlatIdentityAuditModel.tenant_id == tenant_id,
                    PlatIdentityAuditModel.event_type == "project_baseline_relock",
                )
            )
            assert int(audit_cnt or 0) == 1
    finally:
        resume.set()
        async with sessions() as db:
            if tenant_id is not None:
                await db.execute(sa.text("DELETE FROM plat_identity_audit WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project_baseline_lock WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_project WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_owner WHERE tenant_id = :tid"), {"tid": tenant_id})
                await db.execute(sa.text("DELETE FROM biz_tenant_member WHERE tenant_id = :tid"), {"tid": tenant_id})
            for vid in (v1_id, v2_id):
                if vid is not None:
                    await db.execute(sa.text("DELETE FROM plat_standard_node WHERE version_id = :vid"), {"vid": vid})
                    await db.execute(sa.text("DELETE FROM plat_node_baseline_version WHERE id = :vid"), {"vid": vid})
            if tenant_id is not None:
                await db.execute(sa.text("DELETE FROM plat_enterprise WHERE id = :tid"), {"tid": tenant_id})
            if user_id is not None:
                await db.execute(sa.text("DELETE FROM sys_user WHERE id = :uid"), {"uid": user_id})
            await db.commit()
        await engine.dispose()
