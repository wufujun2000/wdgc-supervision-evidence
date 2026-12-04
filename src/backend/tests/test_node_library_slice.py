"""B1 纵向切片测试：平台基线版本化＋租户扩展/项目锁版本装配＋迁移保真（ADR-002 D-1/D-6）。

独立 SQLite 引擎建表（不依赖全应用布局），真实走通：
215 JSON 装载 → 草稿导入 → 发布冻结 → 租户扩展（A-册-E序）→ 项目锁版本 → 装配；
以及手写迁移 upgrade/downgrade 与模型 metadata 的零漂移核对。
"""

import asyncio
import importlib.util
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.common.enums import RET
from app.core.base_model import MappedBase
from app.core.exceptions import CustomException
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
from app.modules.platform.node_library.schema import BaselineVersionCreateSchema, StandardNodeRowSchema
from app.modules.platform.node_library.service import BaselineService, load_standard_nodes_json
from app.modules.tenant.node_ext.model import BizProjectBaselineLockModel, BizTenantNodeExtModel
from app.modules.tenant.node_ext.schema import TenantNodeExtCreateSchema
from app.modules.tenant.node_ext.service import ProjectBaselineLockService, TenantNodeExtService
from app.modules.tenant.project.model import BizProjectModel

REPO_ROOT = Path(__file__).resolve().parents[3]
NODES_JSON = REPO_ROOT / "docs" / "04-baseline-data" / "standard_nodes_215_v20261130.json"
MIGRATION_PATH = Path(__file__).parent.parent / "app/alembic/versions/2026_12_01_1000_b7c8d9e0f1a2.py"
MIGRATION_LOCK_VERSION_PATH = Path(__file__).parent.parent / "app/alembic/versions/2026_12_02_1130_d0e1f2a3b4c5.py"

_TENANT_A = 1
_TENANT_B = 2


@pytest.fixture
async def db(tmp_path: Path) -> AsyncGenerator[AsyncSession]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/slice.db")
    tables = [
        EnterpriseModel.__table__,
        BizProjectModel.__table__,
        PlatNodeBaselineVersionModel.__table__,
        PlatStandardNodeModel.__table__,
        BizTenantNodeExtModel.__table__,
        BizProjectBaselineLockModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: MappedBase.metadata.create_all(c, tables=tables))
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        session.add(EnterpriseModel(id=_TENANT_A, enterprise_code="ENT-A", name="监理企业A", status=1))
        session.add(EnterpriseModel(id=_TENANT_B, enterprise_code="ENT-B", name="监理企业B", status=1))
        session.add(BizProjectModel(id=101, tenant_id=_TENANT_A, project_code="TJ-2026-0001", name="项目一", status=0))
        session.add(BizProjectModel(id=202, tenant_id=_TENANT_B, project_code="TJ-2026-0202", name="项目二", status=0))
        session.add(BizProjectModel(id=103, tenant_id=_TENANT_A, project_code="TJ-2026-0103", name="项目三", status=0))
        await session.commit()
        yield session
    await engine.dispose()


def _ext_payload(node_code: str = "A-4-E1") -> TenantNodeExtCreateSchema:
    return TenantNodeExtCreateSchema(node_code=node_code, stage_code="02", capture_mode="P", process_name="企业自定义巡视点")


# ── 215 JSON 装载（数据文件 ↔ 契约同构核对）───────────────────────────


def test_load_215_json_counts() -> None:
    rows = load_standard_nodes_json(NODES_JSON)
    assert len(rows) == 215
    assert sum(1 for row in rows if row.capture_mode == "V") == 14
    assert sum(1 for row in rows if row.capture_mode == "P") == 201
    for stage, expected in (("01", 87), ("02", 98), ("03", 30)):
        assert sum(1 for row in rows if row.stage_code == stage) == expected
    # A-4 跨阶段行序合法：过程中条目可出现在验收条目之后（D-1 禁阶段单调校验）
    a4 = [row for row in rows if row.volume == 4]
    assert next(row for row in a4 if row.node_code == "A-4-10").stage_code == "03"
    assert next(row for row in a4 if row.node_code == "A-4-21").stage_code == "02"


def test_load_json_rejects_tampered_retention(tmp_path: Path) -> None:
    import json

    payload = json.loads(NODES_JSON.read_text(encoding="utf-8"))
    payload["nodes"][0]["dec003_cloud_retention"] = "post_completion_3y" if payload["nodes"][0]["capture_mode"] == "V" else "lifecycle_plus_5y_option_b"
    tampered = tmp_path / "tampered.json"
    tampered.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(CustomException, match="留存标注"):
        load_standard_nodes_json(tampered)


# ── 版本生命周期＋扩展＋锁版本装配（D-6 纵向切片）──────────────────────


async def test_baseline_lifecycle_and_assembly_slice(db: AsyncSession) -> None:
    baseline = BaselineService(db)
    version = await baseline.create_draft_version(
        BaselineVersionCreateSchema(version_code="2026-11-30-v1", name="215 条基线", source_basis="DEC-003/课题组11.30")
    )
    rows = load_standard_nodes_json(NODES_JSON)
    assert await baseline.import_nodes(version.id, rows) == 215

    # 草稿可重复导入拦截：同 node_code 拒绝
    with pytest.raises(CustomException, match="已存在"):
        await baseline.import_nodes(version.id, rows[:1])

    published = await baseline.publish_version(version.id)
    assert (published.node_count, published.v_count, published.p_count) == (215, 14, 201)
    assert published.published_time is not None

    # 发布后冻结：再导入/再发布均拒绝（升级＝新建版本，不静默改写）
    with pytest.raises(CustomException, match="禁止改写"):
        await baseline.import_nodes(version.id, rows[:1])
    with pytest.raises(CustomException, match="禁止改写"):
        await baseline.publish_version(version.id)

    # 租户 A 扩展节点：A-4-E1，册号/类别服务端派生；重复创建拒绝
    ext_service = TenantNodeExtService(db)
    ext = await ext_service.create_extension(_TENANT_A, _ext_payload(), base_version_id=version.id)
    assert ext.volume == 4 and ext.category_code == "04" and ext.base_version_id == version.id
    with pytest.raises(CustomException, match="已存在"):
        await ext_service.create_extension(_TENANT_A, _ext_payload(), base_version_id=version.id)

    # 项目锁版本 → 装配＝锁定版本 215 节点 ∪ 本租户 1 条扩展
    lock_service = ProjectBaselineLockService(db)
    lock = await lock_service.lock(_TENANT_A, 101, version.id)
    assert lock.status == 0 and lock.lock_version == 1
    assembled = await lock_service.assemble_project_nodes(_TENANT_A, 101)
    assert assembled.baseline_version_code == "2026-11-30-v1"
    assert len(assembled.standard_nodes) == 215
    assert [node.node_code for node in assembled.extension_nodes] == ["A-4-E1"]

    # 租户隔离：租户 B 的装配不含租户 A 扩展；未锁版本项目禁止装配
    await lock_service.lock(_TENANT_B, 202, version.id)
    assembled_b = await lock_service.assemble_project_nodes(_TENANT_B, 202)
    assert assembled_b.extension_nodes == []
    with pytest.raises(CustomException, match="未锁定"):
        await lock_service.assemble_project_nodes(_TENANT_A, 103)

    # 基线升级：新建 v2（仅 1 节点演示）发布 → 换锁；旧锁留痕，v1 节点不被改写
    v2 = await baseline.create_draft_version(BaselineVersionCreateSchema(version_code="2027-06-01-v2", name="升级版"))
    await baseline.import_nodes(
        v2.id,
        [StandardNodeRowSchema(
            node_code="A-1-1", volume=1, seq=1, category_code="01", stage_code="01",
            capture_mode="P", process_name="升级版节点",
        )],
    )
    await baseline.publish_version(v2.id)
    relock = await lock_service.lock(_TENANT_A, 101, v2.id)
    assert relock.baseline_version_id == v2.id and relock.lock_version == 2
    locks = (await db.scalars(sa.select(BizProjectBaselineLockModel).where(BizProjectBaselineLockModel.project_id == 101).order_by(BizProjectBaselineLockModel.id))).all()
    assert {item.status for item in locks} == {0, 1}  # 旧锁被替换留痕
    assert sum(1 for item in locks if item.status == 0) == 1  # 任意时刻恰好一条生效
    assembled_v2 = await lock_service.assemble_project_nodes(_TENANT_A, 101)
    assert assembled_v2.baseline_version_code == "2027-06-01-v2"
    assert len(assembled_v2.standard_nodes) == 1
    assert [node.node_code for node in assembled_v2.extension_nodes] == ["A-4-E1"]  # 扩展跨版本延续
    v1_nodes = await baseline.list_nodes(version.id)
    assert len(v1_nodes) == 215  # 历史版本快照不被升级改写

    # 显式传入过时 expected_lock_version → 409；传入当前 version=2 → 成功递增到 3
    with pytest.raises(CustomException, match="并发请求变更") as stale_exc:
        await lock_service.lock(_TENANT_A, 101, version.id, expected_lock_version=1)
    assert stale_exc.value.code == RET.CONFLICT.code

    # v2→v1 回退：追加新历史行，绝不复活/改写旧 v1 行（pair 唯一约束已移除）
    rolled_back = await lock_service.lock(_TENANT_A, 101, version.id, expected_lock_version=2)
    assert rolled_back.baseline_version_id == version.id and rolled_back.lock_version == 3
    history = (
        await db.scalars(
            sa.select(BizProjectBaselineLockModel)
            .where(BizProjectBaselineLockModel.project_id == 101)
            .order_by(BizProjectBaselineLockModel.id)
        )
    ).all()
    assert [(row.baseline_version_id, row.status) for row in history] == [
        (version.id, 1),
        (v2.id, 1),
        (version.id, 0),
    ]
    assert sum(1 for row in history if row.status == 0) == 1  # 历史全保留且仅一条生效行
    assembled_back = await lock_service.assemble_project_nodes(_TENANT_A, 101)
    assert assembled_back.baseline_version_code == "2026-11-30-v1"
    assert len(assembled_back.standard_nodes) == 215


async def test_extension_requires_published_version(db: AsyncSession) -> None:
    baseline = BaselineService(db)
    draft = await baseline.create_draft_version(BaselineVersionCreateSchema(version_code="draft-1", name="草稿"))
    with pytest.raises(CustomException, match="未发布"):
        await TenantNodeExtService(db).create_extension(_TENANT_A, _ext_payload(), base_version_id=draft.id)
    with pytest.raises(CustomException, match="未发布"):
        await ProjectBaselineLockService(db).lock(_TENANT_A, 101, draft.id)


async def test_import_nodes_rejects_duplicate_within_batch(db: AsyncSession) -> None:
    """批次自身重复 node_code：落库前拒绝，不产生半截数据（直调服务层）。"""
    baseline = BaselineService(db)
    draft = await baseline.create_draft_version(BaselineVersionCreateSchema(version_code="dup-batch", name="批次重复"))
    row = StandardNodeRowSchema(
        node_code="A-1-1", volume=1, seq=1, category_code="01", stage_code="01", capture_mode="P", process_name="重复行"
    )
    with pytest.raises(CustomException, match="批次内节点编号重复") as exc_info:
        await baseline.import_nodes(draft.id, [row, row])
    assert exc_info.value.code == RET.DATAEXIST.code
    assert await baseline.list_nodes(draft.id) == []  # 校验先于落库，无残留行


async def test_lock_rejects_foreign_or_missing_project(db: AsyncSession) -> None:
    """项目行锁必须命中真实且同租户的 BizProjectModel 行；跨租户/不存在统一稳定 404。"""
    baseline = BaselineService(db)
    draft = await baseline.create_draft_version(BaselineVersionCreateSchema(version_code="guard-1", name="守护"))
    await baseline.import_nodes(
        draft.id,
        [StandardNodeRowSchema(node_code="A-1-1", volume=1, seq=1, category_code="01", stage_code="01", capture_mode="P", process_name="节点")],
    )
    published = await baseline.publish_version(draft.id)
    service = ProjectBaselineLockService(db)
    for call in (
        service.lock(_TENANT_B, 101, published.id),  # 项目 101 属租户 A，跨租户
        service.lock(_TENANT_A, 999, published.id),  # 项目不存在
        service.assemble_project_nodes(_TENANT_B, 101),  # 装配同样校验租户归属
    ):
        with pytest.raises(CustomException, match="项目不存在或不属于当前租户") as exc_info:
            await call
        assert exc_info.value.code == RET.NOT_FOUND.code


async def test_lock_detects_multiple_active_rows(db: AsyncSession) -> None:
    """多条 status=0 生效行是数据冲突，必须报错而非随机取一。"""
    baseline = BaselineService(db)
    draft = await baseline.create_draft_version(BaselineVersionCreateSchema(version_code="multi-active", name="多生效"))
    await baseline.import_nodes(
        draft.id,
        [StandardNodeRowSchema(node_code="A-1-1", volume=1, seq=1, category_code="01", stage_code="01", capture_mode="P", process_name="节点")],
    )
    published = await baseline.publish_version(draft.id)
    service = ProjectBaselineLockService(db)
    await service.lock(_TENANT_A, 101, published.id)
    db.add(
        BizProjectBaselineLockModel(
            tenant_id=_TENANT_A, project_id=101, baseline_version_id=published.id, lock_version=2, status=0
        )
    )
    await db.commit()
    with pytest.raises(CustomException, match="数据冲突") as exc_info:
        await service.assemble_project_nodes(_TENANT_A, 101)
    assert exc_info.value.code == RET.CONFLICT.code
    with pytest.raises(CustomException, match="数据冲突"):
        await service.lock(_TENANT_A, 101, published.id)


async def test_concurrent_relock_different_versions_single_winner(tmp_path: Path) -> None:
    """两个并发请求同时锁定不同版本：项目行锁串行化＋锁后复查，仅一个成功，历史有序。"""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/race.db", connect_args={"timeout": 30})
    tables = [
        EnterpriseModel.__table__,
        BizProjectModel.__table__,
        PlatNodeBaselineVersionModel.__table__,
        PlatStandardNodeModel.__table__,
        BizTenantNodeExtModel.__table__,
        BizProjectBaselineLockModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: MappedBase.metadata.create_all(c, tables=tables))
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as setup:
            setup.add(EnterpriseModel(id=_TENANT_A, enterprise_code="ENT-A", name="监理企业A", status=1))
            setup.add(BizProjectModel(id=303, tenant_id=_TENANT_A, project_code="TJ-2026-0303", name="并发项目", status=0))
            await setup.commit()
            baseline = BaselineService(setup)
            version_ids: list[int] = []
            for idx, code in enumerate(("race-v1", "race-v2"), start=1):
                draft = await baseline.create_draft_version(BaselineVersionCreateSchema(version_code=code, name=code))
                await baseline.import_nodes(
                    draft.id,
                    [StandardNodeRowSchema(node_code="A-1-1", volume=1, seq=1, category_code="01", stage_code="01", capture_mode="P", process_name=f"节点{idx}")],
                )
                version_ids.append((await baseline.publish_version(draft.id)).id)

        outcomes: list[str] = []

        async def _lock(version_id: int) -> None:
            async with session_factory() as session:
                try:
                    await ProjectBaselineLockService(session).lock(
                        _TENANT_A, 303, version_id, expected_lock_version=0
                    )
                    outcomes.append("success")
                except CustomException as exc:
                    outcomes.append(f"conflict:{exc.code}")

        await asyncio.gather(_lock(version_ids[0]), _lock(version_ids[1]))
        assert outcomes.count("success") == 1, outcomes
        assert outcomes.count(f"conflict:{RET.CONFLICT.code}") == 1, outcomes

        async with session_factory() as verify:
            locks = (
                await verify.scalars(
                    sa.select(BizProjectBaselineLockModel)
                    .where(BizProjectBaselineLockModel.project_id == 303)
                    .order_by(BizProjectBaselineLockModel.id)
                )
            ).all()
            assert len(locks) == 1 and locks[0].status == 0  # 落败请求不写半截历史
    finally:
        await engine.dispose()


def test_ext_schema_validation() -> None:
    with pytest.raises(ValueError, match="A-册-E序"):
        TenantNodeExtCreateSchema(node_code="A-4-11", stage_code="02", capture_mode="P", process_name="x")
    with pytest.raises(ValueError, match="01/02/03"):
        TenantNodeExtCreateSchema(node_code="A-4-E1", stage_code="04", capture_mode="P", process_name="x")


# ── 手写迁移保真：upgrade 产物 ≡ 模型 metadata，downgrade 全量回滚 ──────


def _load_migration(path: Path = MIGRATION_PATH, name: str = "b1_migration_under_test"):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_upgrade_matches_metadata_and_downgrade(tmp_path: Path) -> None:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration = _load_migration()
    lock_version_migration = _load_migration(MIGRATION_LOCK_VERSION_PATH, "b1_lock_version_migration_under_test")
    engine = sa.create_engine(f"sqlite:///{tmp_path}/mig.db")
    new_tables = {
        "plat_node_baseline_version",
        "plat_standard_node",
        "biz_tenant_node_ext",
        "biz_project_baseline_lock",
    }
    with engine.begin() as conn:
        deps = [table for table in MappedBase.metadata.sorted_tables if table.name not in new_tables]
        MappedBase.metadata.create_all(conn, tables=deps)
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            lock_version_migration.upgrade()

        inspector = sa.inspect(conn)
        # DEC-005 / 阶段二迁移(e1f2a3b4c5d6)新增 min_duty_role 列；本切片测仅重放 B1 两份迁移
        later_migration_columns = {"min_duty_role"}
        for table_name in sorted(new_tables):
            expected = MappedBase.metadata.tables[table_name]
            actual_columns = {column["name"]: column for column in inspector.get_columns(table_name)}
            expected_cols = set(expected.columns.keys()) - later_migration_columns
            assert set(actual_columns) == expected_cols, table_name
            for column in expected.columns:
                if column.name in later_migration_columns:
                    continue
                actual = actual_columns[column.name]
                assert actual["nullable"] == column.nullable, f"{table_name}.{column.name} nullable"
                assert str(actual["type"]).upper() == str(column.type).upper(), f"{table_name}.{column.name} type"
            actual_indexes = {index["name"] for index in inspector.get_indexes(table_name)}
            expected_indexes = {index.name for index in expected.indexes}
            assert actual_indexes == expected_indexes, table_name
            actual_uniques = {tuple(constraint["column_names"]) for constraint in inspector.get_unique_constraints(table_name)}
            expected_uniques = {
                tuple(column.name for column in constraint.columns)
                for constraint in expected.constraints
                if isinstance(constraint, sa.UniqueConstraint)
            }
            # 多列具名唯一约束必须逐一对上（单列 unique=True 在 SQLite 渲染为唯一索引，已在上一步比对）
            assert expected_uniques <= actual_uniques, f"{table_name} 唯一约束漂移: {expected_uniques - actual_uniques}"

        with Operations.context(MigrationContext.configure(conn)):
            lock_version_migration.downgrade()
            migration.downgrade()
        remaining = set(sa.inspect(conn).get_table_names())
        assert not (new_tables & remaining)
    engine.dispose()
