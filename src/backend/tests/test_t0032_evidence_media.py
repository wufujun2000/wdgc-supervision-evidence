"""T-0032 B3-A 媒体核心专项测试：模型契约、B304、上传护栏、00 权限矩阵、预览/哈希、时钟漂移。"""

from __future__ import annotations

import hashlib
import importlib.util
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from loguru import logger
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET
from app.config.path_conf import BASE_DIR
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.core.base_schema import AuthSchema, CoreUserSchema
from app.core.database import async_db_session
from app.core.dependencies import db_getter, get_current_user
from app.core.exceptions import CustomException
from app.core.tenant_context import TenantRequestContext
from app.modules.mp.evidence import media_service as media_service_module
from app.modules.mp.evidence.media_service import (
    CLOCK_DRIFT_LIMIT_MS,
    PREVIEW_URL_EXPIRE_SECONDS,
    EvidenceMediaService,
)
from app.modules.mp.evidence.model import (
    BizEvidenceMediaModel,
    BizEvidenceUploadSessionModel,
)
from app.modules.mp.evidence.schema import (
    EvidenceMediaDraftCreateSchema,
    EvidenceUploadInitSchema,
)
from app.modules.mp.evidence.service import REMOTE_UPLOAD_LEASE, EvidenceUploadService
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.platform.member.model import PlatIdentityAuditModel
from app.modules.system.user.model import UserModel
from app.modules.task.storage.core.base import encrypt_password
from app.modules.task.storage.core.factory import StorageAdapterFactory
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter
from app.modules.task.storage.node.model import StorageNodeModel
from app.modules.task.storage.node.service import StorageNodeService
from app.modules.tenant.member.model import (
    BizTenantAdminModel,
    BizTenantAdminPermissionModel,
    BizTenantMemberModel,
    BizTenantOwnerModel,
)
from app.modules.tenant.project.model import BizProjectMemberHazardModel, BizProjectMemberModel, BizProjectModel
from app.modules.tenant.project.schema import ProjectStatus
from app.modules.tenant.project_node.model import BizProjectNodeModel
from evidence_contract import (
    AttachTag,
    CaptureMode,
    MediaEvidenceMeta,
    MediaKind,
    NonListScene,
    build_media_relpath,
    build_nonlist_relpath,
)
from evidence_contract.dictionaries import NON_LIST_DIR

SHOT_AT = datetime(2026, 12, 1, 2, 30, 0, 123000, tzinfo=UTC)  # Asia/Shanghai 2026-12-01 10:30:00.123
META_FIELDS = {name for name, field in MediaEvidenceMeta.model_fields.items() if field.alias}


class _FakeS3Adapter(S3StorageAdapter):
    instances: list[_FakeS3Adapter] = []
    remote: dict[tuple[str, str], bytes] = {}
    upload_calls: list[tuple[str, str, str, str]] = []
    presign_calls: list[tuple[str, str, int]] = []
    hash_calls: list[tuple[str, str]] = []

    def __init__(self, config) -> None:
        self.config = config
        self.closed = False
        type(self).instances.append(self)

    @classmethod
    def reset(cls) -> None:
        cls.instances = []
        cls.remote = {}
        cls.upload_calls = []
        cls.presign_calls = []
        cls.hash_calls = []

    async def upload_evidence(self, local_path: str, remote_key: str, *, sha256: str, content_type: str) -> tuple[str, str]:
        payload = Path(local_path).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == sha256
        type(self).upload_calls.append((local_path, remote_key, sha256, content_type))
        version_id = f"ver-{uuid.uuid4().hex[:8]}"
        type(self).remote[(remote_key, version_id)] = payload
        return remote_key, version_id

    async def get_evidence_url(self, remote_key: str, version_id: str, expire: int) -> str:
        type(self).presign_calls.append((remote_key, version_id, expire))
        return f"https://signed.invalid/{remote_key}?versionId={version_id}&expires={expire}"

    async def hash_evidence_object(self, remote_key: str, version_id: str) -> str:
        type(self).hash_calls.append((remote_key, version_id))
        payload = type(self).remote[(remote_key, version_id)]
        return hashlib.sha256(payload).hexdigest()

    async def close(self) -> None:
        self.closed = True


def _auth(user_id: int, channel: str = "mp") -> AuthSchema:
    return AuthSchema(user=CoreUserSchema(id=user_id), channel=channel)


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _jpeg(size: int = 128) -> bytes:
    return b"\xff\xd8\xff" + b"x" * max(0, size - 5) + b"\xff\xd9"


def _set_ctx(env: SimpleNamespace, user_id: int, *, tenant_id: int | None = None) -> None:
    TenantRequestContext.set(
        TenantRequestContext(
            tenant_id=tenant_id if tenant_id is not None else env.tenant_id,
            member_id=env.member_by_user[user_id],
        )
    )


async def _member(
    db: AsyncSession,
    *,
    tenant_id: int,
    name: str,
    suffix: str,
) -> tuple[UserModel, BizTenantMemberModel]:
    user = UserModel(username=f"{name}-{suffix}", password="x", name=name)
    db.add(user)
    await db.flush()
    emp_no = f"E{suffix[:6].upper()}-{name[:4].upper()}"
    member = BizTenantMemberModel(tenant_id=tenant_id, user_id=user.id, emp_no=emp_no, status=0)
    db.add(member)
    await db.flush()
    return user, member


async def _add_node(
    db: AsyncSession,
    *,
    tenant_id: int,
    project_id: int,
    node_code: str,
    category_code: str,
    stage_code: str,
    capture_mode: str,
    min_duty_role: str,
    site_part: str,
) -> BizProjectNodeModel:
    node = BizProjectNodeModel(
        tenant_id=tenant_id,
        project_id=project_id,
        node_source="baseline",
        node_code=node_code,
        category_code=category_code,
        stage_code=stage_code,
        capture_mode=capture_mode,
        min_duty_role=min_duty_role,
        process_name=f"{node_code} 工序",
        site_part=site_part,
        node_status="pending",
        has_defect=False,
        lock_version=0,
    )
    db.add(node)
    await db.flush()
    return node


@pytest.fixture(autouse=True)
def _clear_context():
    TenantRequestContext.clear()
    yield
    TenantRequestContext.clear()


@pytest.fixture
def warning_messages():
    messages: list[str] = []

    def _capture(message) -> None:
        messages.append(message.record["message"])

    sink_id = logger.add(_capture, level="WARNING")
    try:
        yield messages
    finally:
        logger.remove(sink_id)


@pytest.fixture
async def env(test_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    del test_client
    TenantRequestContext.clear()
    _FakeS3Adapter.reset()
    temp_root = tmp_path / "private"
    monkeypatch.setattr("app.modules.mp.evidence.service.EVIDENCE_TEMP_ROOT", temp_root)
    monkeypatch.setattr(StorageAdapterFactory, "create", staticmethod(lambda config: _FakeS3Adapter(config)))
    suffix = uuid.uuid4().hex[:10].upper()
    async with async_db_session() as db, db.begin():
        await db.execute(update(StorageNodeModel).values(is_default=False))
        ent = EnterpriseModel(enterprise_code=f"EA-{suffix}"[:32], name="T0032企业A", status=1)
        ent_b = EnterpriseModel(enterprise_code=f"EB-{suffix}"[:32], name="T0032企业B", status=1)
        db.add_all([ent, ent_b])
        await db.flush()
        storage = StorageNodeModel(
            name=f"s3-{suffix}",
            protocol="s3",
            port=443,
            username="ak",
            password=encrypt_password("sk"),
            bucket="evidence-test",
            endpoint="https://example.invalid",
            multipart_part_size=50,
            multipart_concurrency=6,
            multipart_memory_budget=512,
            is_default=True,
            status=0,
        )
        db.add(storage)
        await db.flush()

        project = BizProjectModel(
            tenant_id=ent.id, project_code=f"PRJ-2026-{suffix}", name="T0032 项目A", status=0
        )
        project_b = BizProjectModel(
            tenant_id=ent_b.id, project_code=f"PRJ-2026-B{suffix[:7]}", name="T0032 他租户项目", status=0
        )
        db.add_all([project, project_b])
        await db.flush()

        users: dict[str, tuple[UserModel, BizTenantMemberModel]] = {}
        for name in ("sz", "sp", "sp2", "sa", "sa2", "owner", "admpm", "admex", "admassign", "outsider"):
            users[name] = await _member(db, tenant_id=ent.id, name=name, suffix=suffix)
        users["other"] = await _member(db, tenant_id=ent_b.id, name="other", suffix=suffix)

        member_by_user = {user.id: member.id for user, member in users.values()}

        def member_id(name: str) -> int:
            return users[name][1].id

        appointments: dict[str, BizProjectMemberModel] = {}
        for name, role_code in (("sz", "SZ"), ("sp", "SP"), ("sp2", "SP"), ("sa", "SA"), ("sa2", "SA")):
            appointment = BizProjectMemberModel(
                tenant_id=ent.id,
                project_id=project.id,
                member_id=member_id(name),
                role_code=role_code,
                status=0,
            )
            db.add(appointment)
            await db.flush()
            appointments[name] = appointment
        db.add_all(
            [
                BizProjectMemberHazardModel(
                    tenant_id=ent.id,
                    project_member_id=appointments["sp"].id,
                    hazard_code="01",
                ),
                BizProjectMemberHazardModel(
                    tenant_id=ent.id,
                    project_member_id=appointments["sp2"].id,
                    hazard_code="01",
                ),
            ]
        )

        owner = BizTenantOwnerModel(tenant_id=ent.id, member_id=member_id("owner"), version=1)
        db.add(owner)
        for name, perm in (
            ("admpm", "project_manage"),
            ("admex", "tenant_evidence_export"),
            ("admassign", "project_member_assign"),
        ):
            admin = BizTenantAdminModel(tenant_id=ent.id, member_id=member_id(name))
            db.add(admin)
            await db.flush()
            db.add(
                BizTenantAdminPermissionModel(
                    tenant_id=ent.id,
                    admin_id=admin.id,
                    permission_code=perm,
                )
            )

        node_sa = await _add_node(
            db,
            tenant_id=ent.id,
            project_id=project.id,
            node_code="A-1-1",
            category_code="01",
            stage_code="02",
            capture_mode="P",
            min_duty_role="SA",
            site_part="1#基坑",
        )
        node_sp = await _add_node(
            db,
            tenant_id=ent.id,
            project_id=project.id,
            node_code="A-1-2",
            category_code="01",
            stage_code="02",
            capture_mode="V",
            min_duty_role="SP",
            site_part="1#基坑北侧",
        )
        node_cat2 = await _add_node(
            db,
            tenant_id=ent.id,
            project_id=project.id,
            node_code="A-2-1",
            category_code="02",
            stage_code="02",
            capture_mode="P",
            min_duty_role="SA",
            site_part="2#模板",
        )

        result = SimpleNamespace(
            suffix=suffix,
            tenant_id=ent.id,
            tenant_b_id=ent_b.id,
            project_id=project.id,
            project_id_b=project_b.id,
            node_id=storage.id,
            node_sa_id=node_sa.id,
            node_sp_id=node_sp.id,
            node_cat2_id=node_cat2.id,
            temp_root=temp_root,
            member_by_user=member_by_user,
            emp_nos={name: user_member[1].emp_no for name, user_member in users.items()},
        )
        for name, (user, member) in users.items():
            setattr(result, f"u_{name}", user.id)
            setattr(result, f"m_{name}", member.id)
        return result


async def _make_upload_session(
    env: SimpleNamespace,
    *,
    user_id: int,
    payload: bytes,
    filename: str = "scene.jpg",
    ext: str = ".jpg",
    project_id: int | None = None,
    tenant_id: int | None = None,
    status: str = "done",
    version_id: str | None = None,
) -> SimpleNamespace:
    tenant_id = tenant_id if tenant_id is not None else env.tenant_id
    project_id = project_id if project_id is not None else env.project_id
    session_uuid = uuid.uuid4().hex
    remote_key = f"evidence/{tenant_id}/{project_id}/{session_uuid}{ext}"
    version = version_id or f"ver-{uuid.uuid4().hex[:8]}"
    digest = _sha(payload)
    content_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".mp4": "video/mp4",
        ".pdf": "application/pdf",
    }[ext]
    async with async_db_session() as db, db.begin():
        session = BizEvidenceUploadSessionModel(
            uuid=session_uuid,
            tenant_id=tenant_id,
            project_id=project_id,
            storage_node_id=env.node_id,
            filename=filename,
            normalized_ext=ext,
            file_size=len(payload),
            sha256=digest,
            content_type=content_type,
            chunk_size=2 * 1024 * 1024,
            total_chunks=1,
            temp_path=str(env.temp_root / f"{session_uuid}.part"),
            status=status,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
            remote_key=remote_key,
            remote_version_id=version if status == "done" else None,
            legal_hold_status="pending",
            lock_version=1,
            created_id=user_id,
            updated_id=user_id,
        )
        db.add(session)
        await db.flush()
        _FakeS3Adapter.remote[(remote_key, version)] = payload
        return SimpleNamespace(
            id=session.id,
            uuid=session_uuid,
            remote_key=remote_key,
            version_id=version,
            sha256=digest,
        )


async def _create_draft(
    env: SimpleNamespace,
    user_id: int,
    *,
    payload: bytes | None = None,
    session: SimpleNamespace | None = None,
    node_id: int | None = None,
    scene: NonListScene | None = None,
    stage_code: str | None = None,
    media_kind: str = "photo",
    filename: str = "scene.jpg",
    ext: str = ".jpg",
    shot_at: datetime = SHOT_AT,
    client_clock: datetime | None = None,
    related_doc_nos: str = "",
    rectify_flag: str | None = None,
    attach_tag: str | None = None,
    core_risk_brief: str = "深基坑开挖风险",
    media_guid: uuid.UUID | None = None,
    seq: int | None = None,
    gps: str | None = None,
    tenant_id: int | None = None,
    project_id: int | None = None,
):
    payload = payload if payload is not None else _jpeg()
    if session is None:
        session = await _make_upload_session(
            env,
            user_id=user_id,
            payload=payload,
            filename=filename,
            ext=ext,
            tenant_id=tenant_id,
            project_id=project_id,
        )
    schema = EvidenceMediaDraftCreateSchema(
        session_id=session.uuid,
        project_node_id=node_id,
        nonlist_scene=scene,
        stage_code=stage_code,
        media_kind=media_kind,
        shot_at=shot_at,
        client_clock=client_clock or datetime.now(UTC),
        related_doc_nos=related_doc_nos,
        core_risk_brief=core_risk_brief,
        media_guid=media_guid or uuid.uuid4(),
        gps=gps,
        rectify_flag=rectify_flag,
        attach_tag=attach_tag,
        seq=seq,
    )
    _set_ctx(env, user_id, tenant_id=tenant_id)
    async with async_db_session() as db:
        return await EvidenceMediaService(_auth(user_id), db).create_draft(schema)


async def _medial_row(env: SimpleNamespace, media_id: int) -> BizEvidenceMediaModel:
    _set_ctx(env, env.u_owner)
    async with async_db_session() as db:
        row = await db.scalar(select(BizEvidenceMediaModel).where(BizEvidenceMediaModel.id == media_id))
        assert row is not None
        return row


async def _audit_rows(event_type: str, tenant_id: int) -> list[PlatIdentityAuditModel]:
    async with async_db_session() as db:
        return list(
            await db.scalars(
                select(PlatIdentityAuditModel)
                .where(
                    PlatIdentityAuditModel.event_type == event_type,
                    PlatIdentityAuditModel.tenant_id == tenant_id,
                )
                .order_by(PlatIdentityAuditModel.id)
            )
        )


def _media_dict(row: BizEvidenceMediaModel) -> dict:
    return {col.name: getattr(row, col.name) for col in BizEvidenceMediaModel.__table__.columns}


# ── 1. 模型/迁移共享契约 ─────────────────────────────────────────────────────


def test_media_model_contract_mapping_indexes_and_constraints() -> None:
    table = BizEvidenceMediaModel.__table__
    columns = table.columns
    assert table.name == "biz_evidence_media"
    assert META_FIELDS <= set(columns.keys())
    assert len(META_FIELDS) == 24
    assert columns["sha256"].name == "sha256" and columns["storage_path"].name == "storage_path"
    for physical in (
        "object_key",
        "version_id",
        "client_clock_drift_ms",
        "chain_tx_hash",
        "status",
        "integrity_status",
        "lock_status",
        "nonlist_scene",
        "attach_tag",
        "is_accident",
        "min_duty_role",
    ):
        assert physical in columns, physical
    assert isinstance(columns["client_clock_drift_ms"].type, sa.BigInteger)
    assert columns["attested_at"].nullable is True
    assert columns["project_node_id"].nullable is True
    assert columns["project_id"].nullable is False
    assert columns["upload_session_id"].nullable is False

    uniques = {
        constraint.name: tuple(column.name for column in constraint.columns)
        for constraint in table.constraints
        if isinstance(constraint, sa.UniqueConstraint)
    }
    assert uniques["uq_biz_evidence_media_upload_session_id"] == ("upload_session_id",)
    assert uniques["uq_biz_evidence_media_media_guid"] == ("media_guid",)
    assert uniques["uq_biz_evidence_media_object_key"] == ("object_key",)

    indexes = {index.name: tuple(column.name for column in index.columns) for index in table.indexes}
    assert indexes["ix_biz_evidence_media_tenant_project_node_status"] == (
        "tenant_id",
        "project_id",
        "project_node_id",
        "status",
    )
    assert indexes["ix_biz_evidence_media_tenant_project_created"] == (
        "tenant_id",
        "project_id",
        "created_id",
    )

    fks = {
        fk.parent.name: fk
        for fk in table.foreign_keys
    }
    for column_name, target in (
        ("project_id", "biz_project.id"),
        ("project_node_id", "biz_project_node.id"),
        ("upload_session_id", "biz_evidence_upload_session.id"),
    ):
        assert str(fks[column_name].column) == target
        assert fks[column_name].ondelete == "RESTRICT"


def test_media_table_identifiers_fit_mysql_64_char_limit() -> None:
    """MySQL 8 标识符上限 64 字符：新表全部 FK/约束/索引名称必须合法且 upload_session FK 使用短名。"""
    table = BizEvidenceMediaModel.__table__
    fk_constraints = {
        constraint.name: constraint
        for constraint in table.constraints
        if isinstance(constraint, sa.ForeignKeyConstraint)
    }
    identifiers = {
        constraint.name
        for constraint in table.constraints
        if isinstance(constraint, (sa.ForeignKeyConstraint, sa.UniqueConstraint, sa.PrimaryKeyConstraint))
    } | {index.name for index in table.indexes}
    assert all(name and len(name) <= 64 for name in identifiers), sorted(
        name for name in identifiers if not name or len(name) > 64
    )
    assert "fk_biz_evidence_media_upload_session" in fk_constraints
    assert fk_constraints["fk_biz_evidence_media_upload_session"].ondelete == "RESTRICT"
    assert len("fk_biz_evidence_media_upload_session") <= 64


def test_new_migration_is_single_head_and_matches_metadata(tmp_path: Path) -> None:
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory

    migration_path = BASE_DIR / "app" / "alembic" / "versions" / "2026_12_24_0000_a9b0c1d2e3f4.py"
    assert migration_path.is_file()
    spec = importlib.util.spec_from_file_location("t0032_media_migration", migration_path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == "a9b0c1d2e3f4"
    assert migration.down_revision == "f8a9b0c1d2e3"

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "app" / "alembic"))
    script_dir = ScriptDirectory.from_config(cfg)
    heads = script_dir.get_heads()
    assert len(heads) == 1, heads
    assert any(rev.revision == "a9b0c1d2e3f4" for rev in script_dir.walk_revisions())

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'media-mig.db'}")
    try:
        with engine.begin() as conn:
            deps = [
                table
                for table in MappedBase.metadata.sorted_tables
                if table.name not in {"biz_evidence_media", "biz_evidence_disposal_record"}
            ]
            MappedBase.metadata.create_all(conn, tables=deps)
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
            inspector = sa.inspect(conn)
            expected = MappedBase.metadata.tables["biz_evidence_media"]
            actual_columns = {column["name"]: column for column in inspector.get_columns("biz_evidence_media")}
            assert set(actual_columns) == set(expected.columns.keys())
            for column in expected.columns:
                actual = actual_columns[column.name]
                assert actual["nullable"] == column.nullable, column.name
            actual_indexes = {index["name"] for index in inspector.get_indexes("biz_evidence_media")}
            assert actual_indexes == {index.name for index in expected.indexes}
            actual_uniques = {
                constraint["name"]: tuple(constraint["column_names"])
                for constraint in inspector.get_unique_constraints("biz_evidence_media")
            }
            assert actual_uniques["uq_biz_evidence_media_upload_session_id"] == ("upload_session_id",)
            assert actual_uniques["uq_biz_evidence_media_media_guid"] == ("media_guid",)
            assert actual_uniques["uq_biz_evidence_media_object_key"] == ("object_key",)
            actual_fks = {
                tuple(fk["constrained_columns"]): fk for fk in inspector.get_foreign_keys("biz_evidence_media")
            }
            for columns_key in (("project_id",), ("project_node_id",), ("upload_session_id",)):
                fk_info = actual_fks[columns_key]
                assert "RESTRICT" in str(fk_info.get("ondelete") or fk_info.get("options"))
            assert actual_fks[("upload_session_id",)]["name"] == "fk_biz_evidence_media_upload_session"
            migration_identifiers = {
                *(fk["name"] for fk in actual_fks.values()),
                *actual_indexes,
                *(name for name in actual_uniques if name),
            }
            assert all(name and len(name) <= 64 for name in migration_identifiers), sorted(
                name for name in migration_identifiers if not name or len(name) > 64
            )
            with Operations.context(MigrationContext.configure(conn)):
                migration.downgrade()
            assert "biz_evidence_media" not in sa.inspect(conn).get_table_names()
    finally:
        engine.dispose()


# ── 2. 草稿创建、B304 与字段映射 ─────────────────────────────────────────────


async def test_draft_derives_b304_and_system_fields_and_replays_idempotently(env: SimpleNamespace) -> None:
    payload = _jpeg()
    session = await _make_upload_session(env, user_id=env.u_sa, payload=payload)
    media_guid = uuid.uuid4()
    draft = await _create_draft(
        env,
        env.u_sa,
        session=session,
        node_id=env.node_sa_id,
        related_doc_nos="A.0.3,A.0.6-2026-0118",
        gps="30.123,120.456",
        media_guid=media_guid,
        shot_at=SHOT_AT,
    )
    assert draft.status == "draft" and draft.integrity_status == "unchecked" and draft.lock_status == "pending"
    assert draft.attested_at is None
    assert draft.category_code == "01" and draft.stage_code == "02" and draft.node_code == "A-1-1"
    assert draft.capture_mode == "P" and draft.media_kind == "photo"
    assert draft.shooter_emp_no == env.emp_nos["sa"] and draft.uploader_emp_no == env.emp_nos["sa"]
    assert draft.sha256 == session.sha256 and draft.media_guid == str(media_guid)
    assert draft.related_doc_nos == "A.0.3,A.0.6-2026-0118" and draft.gps == "30.123,120.456"
    assert draft.ai_risk_labels is None and draft.ai_confidence is None and draft.ai_snapshot_ref is None
    expected_path = str(
        build_media_relpath(
            project_code=f"PRJ-2026-{env.suffix}",
            category_code="01",
            stage_code="02",
            node_code="A-1-1",
            capture_mode=CaptureMode.PHOTO_ONLY,
            shot_at=SHOT_AT,
            media=MediaKind.PHOTO,
        )
    )
    assert draft.storage_path == (
        f"PRJ-2026-{env.suffix}/01_基坑工程/02_施工过程中/20261201/photo/"
        f"PRJ-2026-{env.suffix}_01_02_A-1-1_P_20261201103000123.JPG"
    )
    assert draft.storage_path == expected_path
    dumped = draft.model_dump()
    assert "object_key" not in dumped and "version_id" not in dumped and "temp_path" not in dumped

    stored = await _medial_row(env, draft.id)
    stored_dict = _media_dict(stored)
    assert stored.object_key == session.remote_key and stored.version_id == session.version_id
    assert stored.attested_at is None
    assert stored.node_code == "A-1-1" and stored.project_node_id == env.node_sa_id
    assert stored.client_clock_drift_ms is not None
    assert set(META_FIELDS) <= set(stored_dict)

    replay = await _create_draft(
        env,
        env.u_sa,
        session=session,
        node_id=env.node_sa_id,
        related_doc_nos="A.0.3,A.0.6-2026-0118",
        gps="30.123,120.456",
        media_guid=media_guid,
        shot_at=SHOT_AT,
    )
    assert replay.id == draft.id

    with pytest.raises(ValidationError):
        EvidenceMediaDraftCreateSchema(
            session_id=session.uuid,
            project_node_id=env.node_sa_id,
            media_kind="photo",
            shot_at=SHOT_AT,
            client_clock=datetime.now(UTC),
            core_risk_brief="x",
            media_guid=uuid.uuid4(),
            storage_path="/evil/path.JPG",
        )
    with pytest.raises(ValidationError):
        EvidenceMediaDraftCreateSchema(
            session_id=session.uuid,
            project_node_id=env.node_sa_id,
            media_kind="photo",
            shot_at=SHOT_AT,
            client_clock=datetime.now(UTC),
            core_risk_brief="x",
            media_guid=uuid.uuid4(),
            **{"B301": "0" * 64},
        )


async def test_paper_and_nonlist_b304_and_filename_tag_mismatch_hard_reject(env: SimpleNamespace) -> None:
    paper_payload = b"%PDF-1.4\n" + b"x" * 64 + b"\n%%EOF"
    paper = await _create_draft(
        env,
        env.u_sa,
        payload=paper_payload,
        filename="doc.pdf",
        ext=".pdf",
        node_id=env.node_sa_id,
        media_kind="paper",
        related_doc_nos="A.0.6-2026-0118",
        shot_at=SHOT_AT,
    )
    assert paper.storage_path.endswith("/20261201/paper/PRJ-2026-" + env.suffix + "_01_02_A-1-1_A.0.6-2026-0118.pdf")

    with pytest.raises(CustomException, match="一个关联单据编号"):
        await _create_draft(
            env,
            env.u_sa,
            payload=paper_payload,
            filename="doc2.pdf",
            ext=".pdf",
            node_id=env.node_sa_id,
            media_kind="paper",
            related_doc_nos="A.0.3,A.0.6",
            shot_at=SHOT_AT,
        )

    emergency = await _create_draft(
        env,
        env.u_sa,
        node_id=None,
        scene=NonListScene.CROSS_CATEGORY_DRILL,
        stage_code="02",
        media_kind="photo",
        shot_at=SHOT_AT,
    )
    expected = str(
        build_nonlist_relpath(
            project_code=f"PRJ-2026-{env.suffix}",
            scene=NonListScene.CROSS_CATEGORY_DRILL,
            stage_code="02",
            shot_at=SHOT_AT,
            media=MediaKind.PHOTO,
            tag=AttachTag.EMERGENCY,
        )
    )
    assert emergency.category_code == "00" and emergency.node_code == "T-00"
    assert emergency.capture_mode == "P" and emergency.nonlist_scene == "跨类别应急演练"
    assert emergency.attach_tag == "YJ" and emergency.is_accident is False
    assert emergency.min_duty_role is None and emergency.project_node_id is None
    assert emergency.storage_path == expected
    assert f"/{NON_LIST_DIR}/跨类别应急演练/20261201/photo/" in emergency.storage_path

    bad_session = await _make_upload_session(
        env, user_id=env.u_sa, payload=_jpeg(), filename="camera_QZ.jpg", ext=".jpg"
    )
    with pytest.raises(CustomException, match="不一致"):
        await _create_draft(
            env,
            env.u_sa,
            session=bad_session,
            node_id=env.node_sa_id,
            shot_at=SHOT_AT,
        )
    with pytest.raises(CustomException, match="不一致"):
        await _create_draft(
            env,
            env.u_sa,
            payload=_jpeg(),
            filename="camera_QZ.jpg",
            node_id=env.node_sa_id,
            attach_tag="HW",
            shot_at=SHOT_AT,
        )
    unlocked = await _create_draft(
        env,
        env.u_sa,
        session=bad_session,
        node_id=env.node_sa_id,
        rectify_flag="QZ",
        shot_at=SHOT_AT,
    )
    assert unlocked.rectify_flag == "QZ" and unlocked.attach_tag == "QZ"
    assert unlocked.storage_path.endswith("_QZ.JPG")


async def test_p_video_requires_special_scene_tag_and_contract_guards(env: SimpleNamespace) -> None:
    video = b"\x00\x00\x00\x18ftypmp42" + b"x" * 128
    with pytest.raises(CustomException, match="只允许照片"):
        await _create_draft(
            env,
            env.u_sa,
            payload=video,
            filename="clip.mp4",
            ext=".mp4",
            media_kind="video",
            node_id=env.node_sa_id,
            shot_at=SHOT_AT,
        )
    unlocked = await _create_draft(
        env,
        env.u_sa,
        payload=video,
        filename="clip_QZ.mp4",
        ext=".mp4",
        media_kind="video",
        node_id=env.node_sa_id,
        rectify_flag="QZ",
        shot_at=SHOT_AT,
    )
    assert unlocked.media_kind == "video" and unlocked.capture_mode == "P"
    assert unlocked.storage_path.endswith("_QZ.MP4")

    with pytest.raises(CustomException, match="不一致"):
        await _create_draft(
            env,
            env.u_sa,
            payload=video,
            filename="clip_QZ.mp4",
            ext=".mp4",
            media_kind="video",
            node_id=env.node_sa_id,
            shot_at=SHOT_AT,
        )


# ── 3. 00 场景角色矩阵与查阅范围 ─────────────────────────────────────────────


async def test_00_role_matrix_and_visibility_scope(env: SimpleNamespace) -> None:
    emergency = await _create_draft(
        env,
        env.u_sa,
        node_id=None,
        scene=NonListScene.CROSS_CATEGORY_DRILL,
        stage_code="02",
        media_kind="photo",
        shot_at=SHOT_AT,
    )
    assert emergency.attach_tag == "YJ"
    inspection = await _create_draft(
        env,
        env.u_sp,
        node_id=None,
        scene=NonListScene.GENERAL_INSPECTION,
        stage_code="01",
        media_kind="photo",
        shot_at=SHOT_AT,
    )
    assert inspection.attach_tag == "JC"
    accident = await _create_draft(
        env,
        env.u_sp,
        node_id=None,
        scene=NonListScene.ACCIDENT_FORENSIC,
        stage_code="03",
        media_kind="photo",
        shot_at=SHOT_AT,
    )
    assert accident.attach_tag is None and accident.is_accident is True
    assert "/事故调查取证/" in accident.storage_path
    assert not accident.storage_path.endswith(("_YJ.JPG", "_JC.JPG"))

    for scene in (NonListScene.GENERAL_INSPECTION, NonListScene.ACCIDENT_FORENSIC):
        with pytest.raises(CustomException) as denied:
            await _create_draft(
                env,
                env.u_sa,
                node_id=None,
                scene=scene,
                stage_code="02",
                media_kind="photo",
                shot_at=SHOT_AT,
            )
        assert denied.value.code == RET.FORBIDDEN.code

    # 项目状态门禁：仅项目在监可提交
    for status in (ProjectStatus.PREPARING, ProjectStatus.STOPPED, ProjectStatus.COMPLETED):
        async with async_db_session() as db, db.begin():
            project = await db.get(BizProjectModel, env.project_id)
            assert project is not None
            project.status = int(status)
        session = await _make_upload_session(env, user_id=env.u_sa, payload=_jpeg())
        with pytest.raises(CustomException) as blocked:
            await _create_draft(
                env,
                env.u_sa,
                session=session,
                node_id=env.node_sa_id,
                shot_at=SHOT_AT,
            )
        assert blocked.value.code == RET.CONFLICT.code
        assert blocked.value.error_code == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS
        async with async_db_session() as db, db.begin():
            project = await db.get(BizProjectModel, env.project_id)
            assert project is not None
            project.status = int(ProjectStatus.IN_SUPERVISION)

    async def visible_ids(user_id: int) -> list[int]:
        _set_ctx(env, user_id)
        async with async_db_session() as db:
            rows = await EvidenceMediaService(_auth(user_id), db).list_media(env.project_id)
            return [row.id for row in rows]

    for full_user in (env.u_sz, env.u_owner, env.u_admpm, env.u_admex):
        ids = await visible_ids(full_user)
        assert {emergency.id, inspection.id, accident.id} <= set(ids)

    assert await visible_ids(env.u_sp) == [inspection.id, accident.id]
    assert await visible_ids(env.u_sa) == [emergency.id]
    with pytest.raises(CustomException) as admin_assign_denied:
        await visible_ids(env.u_admassign)
    assert admin_assign_denied.value.code == RET.FORBIDDEN.code
    with pytest.raises(CustomException):
        await visible_ids(env.u_outsider)

    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        service = EvidenceMediaService(_auth(env.u_sa), db)
        assert (await service.get_media(emergency.id)).id == emergency.id
        with pytest.raises(CustomException) as sp_media_denied:
            await service.get_media(inspection.id)
        assert sp_media_denied.value.code == RET.FORBIDDEN.code
    _set_ctx(env, env.u_sp)
    async with async_db_session() as db:
        service = EvidenceMediaService(_auth(env.u_sp), db)
        with pytest.raises(CustomException):
            await service.get_media(emergency.id)
    _set_ctx(env, env.u_owner)
    async with async_db_session() as db:
        assert (await EvidenceMediaService(_auth(env.u_owner), db).get_media(accident.id)).id == accident.id


async def test_b011_media_guid_is_globally_unique_across_tenants(env: SimpleNamespace) -> None:
    media_guid = uuid.uuid4()
    first = await _create_draft(
        env, env.u_sa, node_id=env.node_sa_id, media_guid=media_guid, shot_at=SHOT_AT
    )
    assert first.media_guid == str(media_guid)
    async with async_db_session() as db, db.begin():
        node_b = await _add_node(
            db,
            tenant_id=env.tenant_b_id,
            project_id=env.project_id_b,
            node_code="A-1-1",
            category_code="01",
            stage_code="02",
            capture_mode="P",
            min_duty_role="SA",
            site_part="B 项目部位",
        )
        db.add(
            BizProjectMemberModel(
                tenant_id=env.tenant_b_id,
                project_id=env.project_id_b,
                member_id=env.m_other,
                role_code="SA",
                status=0,
            )
        )
        await db.flush()
        node_b_id = node_b.id
    session_b = await _make_upload_session(
        env,
        user_id=env.u_other,
        payload=_jpeg(),
        tenant_id=env.tenant_b_id,
        project_id=env.project_id_b,
    )
    with pytest.raises(CustomException) as conflict:
        await _create_draft(
            env,
            env.u_other,
            session=session_b,
            node_id=node_b_id,
            media_guid=media_guid,
            shot_at=SHOT_AT,
            tenant_id=env.tenant_b_id,
            project_id=env.project_id_b,
        )
    assert conflict.value.code == RET.CONFLICT.code


async def test_non_00_visibility_by_node_scope_and_cross_tenant_isolation(env: SimpleNamespace) -> None:
    cat1_by_sa = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    cat2_by_sa = await _create_draft(env, env.u_sa, node_id=env.node_cat2_id, shot_at=SHOT_AT)
    cat1_by_sz = await _create_draft(env, env.u_sz, node_id=env.node_sa_id, shot_at=SHOT_AT)

    async def ids_for(user_id: int) -> list[int]:
        _set_ctx(env, user_id)
        async with async_db_session() as db:
            rows = await EvidenceMediaService(_auth(user_id), db).list_media(env.project_id)
            return [row.id for row in rows]

    assert await ids_for(env.u_sp) == [cat1_by_sa.id, cat1_by_sz.id]
    assert await ids_for(env.u_sa) == [cat1_by_sa.id, cat2_by_sa.id]
    for full_user in (env.u_sz, env.u_owner, env.u_admpm, env.u_admex):
        assert {cat1_by_sa.id, cat2_by_sa.id, cat1_by_sz.id} <= set(await ids_for(full_user))

    _set_ctx(env, env.u_sp)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as out_of_scope:
            await EvidenceMediaService(_auth(env.u_sp), db).get_media(cat2_by_sa.id)
        assert out_of_scope.value.code == RET.FORBIDDEN.code

    _set_ctx(env, env.u_other, tenant_id=env.tenant_b_id)
    async with async_db_session() as db:
        service = EvidenceMediaService(_auth(env.u_other), db)
        with pytest.raises(CustomException) as foreign_project:
            await service.list_media(env.project_id)
        assert foreign_project.value.code == RET.NOT_FOUND.code
        for media_id in (cat1_by_sa.id, cat2_by_sa.id):
            with pytest.raises(CustomException) as foreign_media:
                await service.get_media(media_id)
            assert foreign_media.value.code == RET.NOT_FOUND.code
            with pytest.raises(CustomException) as foreign_preview:
                await service.preview_media(media_id)
            assert foreign_preview.value.code == RET.NOT_FOUND.code
            with pytest.raises(CustomException) as foreign_hash:
                await service.verify_media_hash(media_id)
            assert foreign_hash.value.code == RET.NOT_FOUND.code
        with pytest.raises(CustomException) as foreign_seal:
            await service.seal_media(cat1_by_sa.id)
        assert foreign_seal.value.code == RET.NOT_FOUND.code
        with pytest.raises(CustomException) as foreign_delete:
            await service.delete_draft(cat1_by_sa.id)
        assert foreign_delete.value.code == RET.NOT_FOUND.code


# ── 4. seal 不可变、草稿软删、权限门禁 ────────────────────────────────────────


async def test_seal_freezes_b302_and_blocks_modification_or_deletion(env: SimpleNamespace) -> None:
    draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    assert draft.attested_at is None
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        sealed = await EvidenceMediaService(_auth(env.u_sa), db).seal_media(draft.id)
    assert sealed.status == "sealed" and sealed.lock_status == "pending"
    assert sealed.attested_at is not None
    assert sealed.storage_path == draft.storage_path and sealed.sha256 == draft.sha256
    first_row = await _medial_row(env, draft.id)
    first_attested = first_row.attested_at
    assert first_attested is not None
    assert first_row.status == "sealed" and first_row.lock_status == "pending"

    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        again = await EvidenceMediaService(_auth(env.u_sa), db).seal_media(draft.id)
        assert again.attested_at is not None
    second_row = await _medial_row(env, draft.id)
    assert second_row.attested_at == first_attested
    assert second_row.status == "sealed"

    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        with pytest.raises(CustomException, match="防篡改保护") as denied:
            await EvidenceMediaService(_auth(env.u_sa), db).delete_draft(draft.id)
        assert denied.value.code == RET.CONFLICT.code
    after = await _medial_row(env, draft.id)
    assert after.is_deleted is False and after.status == "sealed" and after.attested_at == first_attested

    # 草稿可软删；绝不删除远端对象
    deletable = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    _set_ctx(env, env.u_sp)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as not_creator:
            await EvidenceMediaService(_auth(env.u_sp), db).delete_draft(deletable.id)
        assert not_creator.value.code == RET.FORBIDDEN.code
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        deleted = await EvidenceMediaService(_auth(env.u_sa), db).delete_draft(deletable.id)
    assert deleted.deleted is True and deleted.id == deletable.id
    deleted_row = await _medial_row(env, deletable.id)
    assert deleted_row.is_deleted is True and deleted_row.deleted_id == env.u_sa
    assert deleted_row.status == "draft" and deleted_row.attested_at is None
    assert (deleted_row.object_key, deleted_row.version_id) in _FakeS3Adapter.remote
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as gone:
            await EvidenceMediaService(_auth(env.u_sa), db).seal_media(deletable.id)
        assert gone.value.code == RET.NOT_FOUND.code


async def test_seal_rejects_tampered_b304_and_draft_requires_valid_node(env: SimpleNamespace) -> None:
    draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    async with async_db_session() as db, db.begin():
        row = await db.get(BizEvidenceMediaModel, draft.id)
        assert row is not None
        row.storage_path = row.storage_path.replace("A-1-1", "A-1-2")
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        with pytest.raises(CustomException, match="固化复核失败"):
            await EvidenceMediaService(_auth(env.u_sa), db).seal_media(draft.id)
    stored = await _medial_row(env, draft.id)
    assert stored.status == "draft" and stored.attested_at is None

    session = await _make_upload_session(env, user_id=env.u_sa, payload=_jpeg())
    with pytest.raises(CustomException) as bad_node:
        await _create_draft(env, env.u_sa, session=session, node_id=999_999_999, shot_at=SHOT_AT)
    assert bad_node.value.code == RET.NOT_FOUND.code

    with pytest.raises(ValidationError):
        EvidenceMediaDraftCreateSchema(
            session_id=session.uuid,
            project_node_id=env.node_sa_id,
            nonlist_scene=NonListScene.CROSS_CATEGORY_DRILL,
            stage_code="02",
            media_kind="photo",
            shot_at=SHOT_AT,
            client_clock=datetime.now(UTC),
            core_risk_brief="x",
            media_guid=uuid.uuid4(),
        )


async def test_seal_rechecks_duty_gate_and_project_status(env: SimpleNamespace) -> None:
    cat2 = await _create_draft(env, env.u_sa, node_id=env.node_cat2_id, shot_at=SHOT_AT)
    _set_ctx(env, env.u_sp)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as cross_category:
            await EvidenceMediaService(_auth(env.u_sp), db).seal_media(cat2.id)
        assert cross_category.value.code == RET.FORBIDDEN.code
        assert cross_category.value.error_code == error_codes.NODE_DUTY_ROLE_FORBIDDEN

    _set_ctx(env, env.u_sz)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as sz_not_creator:
            await EvidenceMediaService(_auth(env.u_sz), db).seal_media(cat2.id)
        assert sz_not_creator.value.code == RET.FORBIDDEN.code
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        assert (await EvidenceMediaService(_auth(env.u_sa), db).seal_media(cat2.id)).status == "sealed"

    pending = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    async with async_db_session() as db, db.begin():
        project = await db.get(BizProjectModel, env.project_id)
        assert project is not None
        project.status = int(ProjectStatus.STOPPED)
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as blocked:
            await EvidenceMediaService(_auth(env.u_sa), db).seal_media(pending.id)
        assert blocked.value.code == RET.CONFLICT.code
        assert blocked.value.error_code == error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS


async def test_commit_outputs_do_not_touch_expired_orm_attributes(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """m-05：EXPIRE_ON_COMMIT=True 时草稿创建/软删/哈希核验的成功输出不得在 commit 后读取 ORM。"""
    monkeypatch.setattr(settings, "EXPIRE_ON_COMMIT", True)
    monkeypatch.setitem(async_db_session.kw, "expire_on_commit", True)

    draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    assert draft.id > 0 and draft.status == "draft" and draft.integrity_status == "unchecked"
    assert len(draft.sha256) == 64 and draft.storage_path.endswith(".JPG")

    removable = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        deleted = await EvidenceMediaService(_auth(env.u_sa), db).delete_draft(removable.id)
    assert deleted.id == removable.id and deleted.deleted is True

    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        verified = await EvidenceMediaService(_auth(env.u_sa), db).verify_media_hash(draft.id)
    assert verified.media_id == draft.id and verified.sha256 == draft.sha256
    assert verified.integrity_status == "valid" and verified.verified is True


# ── 5. 受控预览、即时哈希与 EX-11 / no-store ────────────────────────────────


def _http_app(env: SimpleNamespace, user_id: int, channel: str = "mp", *, tenant_id: int | None = None):
    from conftest import _app

    tid = tenant_id if tenant_id is not None else env.tenant_id
    mid = env.member_by_user[user_id]

    async def _request_db():
        async with async_db_session() as session, session.begin():
            TenantRequestContext.set(TenantRequestContext(tenant_id=tid, member_id=mid))
            try:
                yield session
            finally:
                TenantRequestContext.clear()

    _app.dependency_overrides[get_current_user] = lambda: _auth(user_id, channel)
    _app.dependency_overrides[db_getter] = _request_db
    return _app


@contextmanager
def _http(env: SimpleNamespace, user_id: int, channel: str = "mp", *, tenant_id: int | None = None):
    app = _http_app(env, user_id, channel, tenant_id=tenant_id)
    try:
        yield app
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(db_getter, None)


async def test_preview_hash_api_channel_guard_no_store_and_tamper_block(
    env: SimpleNamespace, test_client: TestClient, warning_messages: list[str]
) -> None:
    draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        sealed = await EvidenceMediaService(_auth(env.u_sa), db).seal_media(draft.id)
    media_id = sealed.id

    # 写入口：PC 渠道 403 EX-11（草稿/seal/草稿删除/上传初始化）
    with _http(env, env.u_sa, "pc"):
        draft_body = {
            "session_id": uuid.uuid4().hex,
            "project_node_id": env.node_sa_id,
            "media_kind": "photo",
            "shot_at": SHOT_AT.isoformat(),
            "client_clock": datetime.now(UTC).isoformat(),
            "core_risk_brief": "x",
            "media_guid": str(uuid.uuid4()),
        }
        response = test_client.post("/mp/evidence/media/drafts", json=draft_body)
        assert response.status_code == 403 and response.json()["error_code"] == "EX-11"
        response = test_client.post(f"/mp/evidence/media/{media_id}/seal")
        assert response.status_code == 403 and response.json()["error_code"] == "EX-11"
        response = test_client.delete(f"/mp/evidence/media/drafts/{media_id}")
        assert response.status_code == 403 and response.json()["error_code"] == "EX-11"
        response = test_client.post(
            "/mp/evidence/multipart/init",
            json={
                "project_id": env.project_id,
                "filename": "pc.jpg",
                "file_size": 64,
                "sha256": "1" * 64,
                "content_type": "image/jpeg",
            },
        )
        assert response.status_code == 403 and response.json()["error_code"] == "EX-11"

    stored_row = await _medial_row(env, media_id)
    # 只读 preview/hash 不因 PC 渠道被误拦；响应 no-store；租户侧只读路由存在且无写入口
    with _http(env, env.u_sa, "pc"):
        response = test_client.get(f"/mp/evidence/media/{media_id}/preview")
        assert response.status_code == 200, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        preview = response.json()["data"]
        assert set(preview) == {"url", "expires_in"}
        assert preview["expires_in"] == PREVIEW_URL_EXPIRE_SECONDS <= 300
        assert preview["url"].startswith("https://signed.invalid/")
        assert "object_key" not in preview and "version_id" not in preview and "temp_path" not in preview
        assert "storage_node" not in response.text
        assert _FakeS3Adapter.presign_calls[-1] == (
            stored_row.object_key,
            stored_row.version_id,
            PREVIEW_URL_EXPIRE_SECONDS,
        )

        response = test_client.post(f"/tenant/evidence/media/{media_id}/hash-verify")
        assert response.status_code == 200, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        body = response.json()["data"]
        assert body["media_id"] == media_id and body["integrity_status"] == "valid" and body["verified"] is True
        assert "object_key" not in response.text

        response = test_client.get(f"/tenant/evidence/media/projects/{env.project_id}")
        assert response.status_code == 200 and [row["id"] for row in response.json()["data"]] == [media_id]
        response = test_client.get(f"/tenant/evidence/media/{media_id}")
        assert response.status_code == 200 and response.json()["data"]["integrity_status"] == "valid"
        assert "object_key" not in response.text and "version_id" not in response.text

        assert test_client.post("/tenant/evidence/media/drafts", json={}).status_code in {404, 405}
        assert test_client.delete(f"/tenant/evidence/media/drafts/{media_id}").status_code in {404, 405}
        assert test_client.post(f"/tenant/evidence/media/{media_id}/seal").status_code in {404, 405}

        response = test_client.get("/tenant/evidence/media/projects/999999999")
        assert response.status_code in {404, 403}

    assert len(await _audit_rows("evidence_preview", env.tenant_id)) == 1
    assert len(await _audit_rows("evidence_hash_verify", env.tenant_id)) == 1
    assert (await _audit_rows("evidence_hash_verify", env.tenant_id))[0].result == "valid"

    # 篡改对象：hash-verify 必须提交 tampered + 审计后再以 EX-15 语义阻断；preview 硬拒且不再签发 URL
    row = await _medial_row(env, media_id)
    _FakeS3Adapter.remote[(row.object_key, row.version_id)] = b"\xff\xd8\xff" + b"tampered" * 20 + b"\xff\xd9"
    presign_before = len(_FakeS3Adapter.presign_calls)
    with _http(env, env.u_owner, "pc"):
        response = test_client.post(f"/tenant/evidence/media/{media_id}/hash-verify")
        assert response.status_code == 409, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        assert response.json()["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH == "EX-15"
        assert "哈希不一致" in response.text
    tampered = await _medial_row(env, media_id)
    assert tampered.integrity_status == "tampered" and tampered.status == "sealed"
    hash_audits = await _audit_rows("evidence_hash_verify", env.tenant_id)
    assert len(hash_audits) == 2 and hash_audits[-1].result == "tampered"
    assert '"integrity_status": "tampered"' in (hash_audits[-1].detail or "")

    with _http(env, env.u_owner, "pc"):
        response = test_client.get(f"/mp/evidence/media/{media_id}/preview")
        assert response.status_code == 409, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        assert response.json()["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH == "EX-15"
        assert "哈希不一致" in response.text
    assert len(_FakeS3Adapter.presign_calls) == presign_before
    preview_audits = await _audit_rows("evidence_preview", env.tenant_id)
    assert len(preview_audits) == 2 and preview_audits[-1].result == "tampered"
    assert "tampered" in (preview_audits[-1].detail or "")

    # 其余两个 preview/hash 端点本地捕获异常时同样保持 no-store 并写 warning；告警不含物理键/URL/敏感信息
    with _http(env, env.u_owner, "pc"):
        response = test_client.post("/mp/evidence/media/999999999/hash-verify")
        assert response.status_code == 404, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        response = test_client.get("/tenant/evidence/media/999999999/preview")
        assert response.status_code == 404, response.text
        assert response.headers.get("Cache-Control") == "no-store"
    logged = [message for message in warning_messages if "[证据媒体异常]" in message]
    tamper_logs = [message for message in logged if f"media_id={media_id} " in message]
    assert len(tamper_logs) == 2
    for message in tamper_logs:
        assert "code=409" in message and "error_code=EX-15" in message
        assert row.object_key not in message and row.version_id not in message
        assert "https://" not in message
    missing_logs = [message for message in logged if "media_id=999999999 " in message]
    assert len(missing_logs) == 2
    for message in missing_logs:
        assert "code=404" in message and "error_code=None" in message


async def test_preview_and_hash_require_visibility_permissions(env: SimpleNamespace) -> None:
    media = await _create_draft(env, env.u_sa, node_id=env.node_cat2_id, shot_at=SHOT_AT)
    _set_ctx(env, env.u_sp)
    async with async_db_session() as db:
        service = EvidenceMediaService(_auth(env.u_sp), db)
        with pytest.raises(CustomException) as denied:
            await service.preview_media(media.id)
        assert denied.value.code == RET.FORBIDDEN.code
    _set_ctx(env, env.u_sp)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as hash_denied:
            await EvidenceMediaService(_auth(env.u_sp), db).verify_media_hash(media.id)
        assert hash_denied.value.code == RET.FORBIDDEN.code
    assert _FakeS3Adapter.presign_calls == [] and _FakeS3Adapter.hash_calls == []


# ── 6. 时钟漂移与跨日 ────────────────────────────────────────────────────────


class _FixedDateTime(datetime):
    fixed: datetime = datetime(2026, 12, 1, 4, 0, 0, tzinfo=UTC)

    @classmethod
    def now(cls, tz=None):
        if tz is None:
            return cls.fixed.replace(tzinfo=None)
        return cls.fixed.astimezone(tz)


async def test_clock_drift_over_five_minutes_allowed_saved_and_audited(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed = datetime(2026, 12, 1, 4, 0, 0, tzinfo=UTC)  # Asia/Shanghai 12:00
    _FixedDateTime.fixed = fixed
    monkeypatch.setattr(media_service_module, "datetime", _FixedDateTime)
    payload = _jpeg()
    session = await _make_upload_session(env, user_id=env.u_sa, payload=payload)
    client_clock = fixed + timedelta(minutes=6)
    draft = await _create_draft(
        env,
        env.u_sa,
        session=session,
        node_id=env.node_sa_id,
        shot_at=datetime(2026, 11, 20, 2, 0, 0, tzinfo=UTC),
        client_clock=client_clock,
    )
    assert abs(draft.client_clock_drift_ms or 0) > CLOCK_DRIFT_LIMIT_MS
    assert draft.client_clock_drift_ms == 360_000
    row = await _medial_row(env, draft.id)
    assert row.client_clock_drift_ms == 360_000
    assert "20261120" in row.storage_path  # 目录日期仍取 B007，不把漂移字段塞入 B001~B304
    audits = await _audit_rows("evidence_clock_drift", env.tenant_id)
    assert len(audits) == 1 and '"client_clock_drift_ms": 360000' in (audits[0].detail or "")
    assert audits[0].result == "warning"
    assert '"severity": "warning"' in (audits[0].detail or "")
    assert "reason" not in (audits[0].detail or "")


async def test_clock_drift_cross_day_requires_over_limit_and_rejects_when_cross(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed = datetime(2026, 12, 1, 15, 58, 0, tzinfo=UTC)  # Asia/Shanghai 23:58
    _FixedDateTime.fixed = fixed
    monkeypatch.setattr(media_service_module, "datetime", _FixedDateTime)

    # 4 分钟偏差跨本地日但未超 5 分钟：仍放行
    session_small = await _make_upload_session(env, user_id=env.u_sa, payload=_jpeg())
    allowed = await _create_draft(
        env,
        env.u_sa,
        session=session_small,
        node_id=env.node_sa_id,
        shot_at=SHOT_AT,
        client_clock=fixed + timedelta(minutes=4),
    )
    assert allowed.client_clock_drift_ms == 240_000
    assert await _audit_rows("evidence_clock_drift", env.tenant_id) == []

    # 6 分钟且跨 Asia/Shanghai 本地日期：拒绝校准
    session_big = await _make_upload_session(env, user_id=env.u_sa, payload=_jpeg())
    with pytest.raises(CustomException, match="跨日") as blocked:
        await _create_draft(
            env,
            env.u_sa,
            session=session_big,
            node_id=env.node_sa_id,
            shot_at=SHOT_AT,
            client_clock=fixed + timedelta(minutes=6),
        )
    assert blocked.value.code == RET.CONFLICT.code
    _set_ctx(env, env.u_owner)
    async with async_db_session() as db:
        rows = list(
            await db.scalars(
                select(BizEvidenceMediaModel).where(BizEvidenceMediaModel.project_id == env.project_id)
            )
        )
    assert [row.id for row in rows] == [allowed.id]
    blocked_audits = await _audit_rows("evidence_clock_drift", env.tenant_id)
    assert len(blocked_audits) == 1
    blocked_audit = blocked_audits[0]
    assert blocked_audit.result == "blocked"
    detail = blocked_audit.detail or ""
    assert '"project_id": ' + str(env.project_id) in detail
    assert '"session_id": "' + session_big.uuid in detail
    assert '"client_clock_drift_ms": 360000' in detail
    assert '"reason": "cross_day"' in detail
    assert '"severity": "warning"' in detail


# ── 7. multipart 护栏：大小配置、异常清理、租约复核、默认 S3 源 ───────────────


async def test_upload_schema_limits_follow_settings(env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "EVIDENCE_PHOTO_MAX_SIZE", 1 * 1024 * 1024)
    with pytest.raises(ValidationError):
        EvidenceUploadInitSchema(
            project_id=env.project_id,
            filename="too-big.mp4",
            file_size=settings.EVIDENCE_VIDEO_MAX_SIZE + 1,
            sha256="1" * 64,
            content_type="video/mp4",
        )
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.u_sa), db)
        for filename, content_type in (
            ("over.jpg", "image/jpeg"),
            ("over.pdf", "application/pdf"),
        ):
            with pytest.raises(CustomException, match="1 MiB"):
                await service.create(
                    EvidenceUploadInitSchema(
                        project_id=env.project_id,
                        filename=filename,
                        file_size=1024 * 1024 + 1,
                        sha256="1" * 64,
                        content_type=content_type,
                    )
                )
        with pytest.raises(ValueError):
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="bad.txt",
                file_size=16,
                sha256="1" * 64,
                content_type="text/plain",
            )


async def test_upload_create_cleans_temp_on_preallocate_and_flush_failure(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.modules.mp.evidence import service as upload_service_module

    _set_ctx(env, env.u_sa)
    monkeypatch.setattr(upload_service_module, "uuid4_str", lambda: "t0032-cleanup-session")
    temp_path = env.temp_root / "t0032-cleanup-session.part"
    monkeypatch.setattr(upload_service_module.os, "fsync", lambda _fd: (_ for _ in ()).throw(RuntimeError("fsync boom")))
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.u_sa), db)
        with pytest.raises(RuntimeError, match="fsync boom"):
            await service.create(
                EvidenceUploadInitSchema(
                    project_id=env.project_id,
                    filename="cleanup.jpg",
                    file_size=64,
                    sha256="1" * 64,
                    content_type="image/jpeg",
                )
            )
    assert not temp_path.exists()

    monkeypatch.setattr(upload_service_module.os, "fsync", lambda _fd: None)
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        original_flush = db.flush

        async def _failing_flush() -> None:
            raise RuntimeError("flush boom")

        monkeypatch.setattr(db, "flush", _failing_flush)
        service = EvidenceUploadService(_auth(env.u_sa), db)
        with pytest.raises(RuntimeError, match="flush boom"):
            await service.create(
                EvidenceUploadInitSchema(
                    project_id=env.project_id,
                    filename="cleanup-flush.jpg",
                    file_size=64,
                    sha256="1" * 64,
                    content_type="image/jpeg",
                )
            )
        monkeypatch.setattr(db, "flush", original_flush)
    assert not temp_path.exists()


async def test_upload_magic_is_rejected_on_complete(env: SimpleNamespace) -> None:
    payload = b"not-a-jpeg-but-same-size"
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.u_sa), db)
        session = await service.create(
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="fake.jpg",
                file_size=len(payload),
                sha256=_sha(payload),
                content_type="image/jpeg",
            )
        )
        await db.commit()
        await service.put_chunk(session.session_id, 0, _sha(payload), _stream(payload))
        await db.commit()
        with pytest.raises(CustomException, match="文件签名"):
            await service.complete(session.session_id)
    assert _FakeS3Adapter.upload_calls == []


async def _stream(payload: bytes):
    yield payload


@pytest.mark.parametrize("corruption", ["missing", "size", "magic", "sha"])
async def test_expired_remote_uploading_lease_revalidates_local_file(
    env: SimpleNamespace, corruption: str
) -> None:
    payload = _jpeg(256)
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.u_sa), db)
        session = await service.create(
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="lease.jpg",
                file_size=len(payload),
                sha256=_sha(payload),
                content_type="image/jpeg",
            )
        )
        await db.commit()
        await service.put_chunk(session.session_id, 0, _sha(payload), _stream(payload))
        await db.commit()
        stored = await db.scalar(
            select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id)
        )
        assert stored is not None
        stored.status = "remote_uploading"
        stored.remote_started_at = datetime.now(UTC) - REMOTE_UPLOAD_LEASE - timedelta(seconds=5)
        stored.finalization_token = "old-token"
        stored.lock_version = 2
        await db.commit()
        temp_path = Path(stored.temp_path)
        if corruption == "missing":
            temp_path.unlink()
        elif corruption == "size":
            temp_path.write_bytes(payload + b"extra")
            temp_path.chmod(0o600)
        elif corruption == "magic":
            temp_path.write_bytes(b"bad" + payload[3:])
            temp_path.chmod(0o600)
        else:
            temp_path.write_bytes(payload[:-1] + bytes([payload[-1] ^ 0xFF]))
            temp_path.chmod(0o600)

        with pytest.raises(CustomException):
            await service.complete(session.session_id)
    assert _FakeS3Adapter.upload_calls == []
    _set_ctx(env, env.u_owner)
    async with async_db_session() as db:
        row = await db.scalar(
            select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id)
        )
        assert row is not None and row.status != "done"


async def test_valid_expired_remote_uploading_lease_reclaims_and_binds_version(env: SimpleNamespace) -> None:
    payload = _jpeg(256)
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        service = EvidenceUploadService(_auth(env.u_sa), db)
        session = await service.create(
            EvidenceUploadInitSchema(
                project_id=env.project_id,
                filename="lease-ok.jpg",
                file_size=len(payload),
                sha256=_sha(payload),
                content_type="image/jpeg",
            )
        )
        await db.commit()
        await service.put_chunk(session.session_id, 0, _sha(payload), _stream(payload))
        await db.commit()
        stored = await db.scalar(
            select(BizEvidenceUploadSessionModel).where(BizEvidenceUploadSessionModel.uuid == session.session_id)
        )
        assert stored is not None
        stored.status = "remote_uploading"
        stored.remote_started_at = datetime.now(UTC) - REMOTE_UPLOAD_LEASE - timedelta(seconds=5)
        stored.finalization_token = "stale-token"
        stored.lock_version = 2
        await db.commit()
        temp_path = Path(stored.temp_path)
        done = await service.complete(session.session_id)
        assert done.status == "done" and done.legal_hold_status == "pending"
        assert "remote_key" not in done.model_dump() and "remote_version_id" not in done.model_dump()
        assert not temp_path.exists()
        assert len(_FakeS3Adapter.upload_calls) == 1
        await db.refresh(stored)
        assert stored.remote_version_id and stored.remote_version_id.startswith("ver-")
        assert stored.legal_hold_status == "pending"
        assert stored.finalization_token != "stale-token"


async def test_evidence_source_requires_enabled_default_s3(env: SimpleNamespace) -> None:
    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        service = StorageNodeService(_auth(env.u_sa), db)
        assert (await service.get_active_source_for_evidence()).id == env.node_id
        assert (await service.get_active_source_for_evidence(env.node_id)).id == env.node_id

        disabled = StorageNodeModel(
            name=f"s3-off-{uuid.uuid4().hex[:6]}",
            protocol="s3",
            port=443,
            bucket="b",
            endpoint="https://example.invalid",
            is_default=False,
            status=1,
        )
        local_default = StorageNodeModel(
            name=f"local-default-{uuid.uuid4().hex[:6]}",
            protocol="local",
            port=0,
            bucket=None,
            is_default=False,
            status=0,
        )
        db.add_all([disabled, local_default])
        await db.flush()
        with pytest.raises(CustomException, match="已停用"):
            await service.get_active_source_for_evidence(disabled.id)
        with pytest.raises(CustomException, match="S3"):
            await service.get_active_source_for_evidence(local_default.id)

        await db.execute(update(StorageNodeModel).values(is_default=False))
        # 仅有启用的非默认 S3 源也不得退化使用
        db.add(
            StorageNodeModel(
                name=f"s3-nodefault-{uuid.uuid4().hex[:6]}",
                protocol="s3",
                port=443,
                bucket="b",
                endpoint="https://example.invalid",
                is_default=False,
                status=0,
            )
        )
        await db.flush()
        with pytest.raises(CustomException, match="默认"):
            await service.get_active_source_for_evidence()

        local_default.is_default = True
        await db.flush()
        with pytest.raises(CustomException, match="S3"):
            await service.get_active_source_for_evidence()


# ── 8. T-0032 返修回归：seal 归属、节点状态/整改范围、no-store 日志分级 ──────────


async def _update_node(env: SimpleNamespace, node_id: int, **values) -> None:
    _set_ctx(env, env.u_owner)
    async with async_db_session() as db, db.begin():
        node = await db.get(BizProjectNodeModel, node_id)
        assert node is not None
        for key, value in values.items():
            setattr(node, key, value)


def _seal_http(env: SimpleNamespace, test_client: TestClient, user_id: int, media_id: int):
    with _http(env, user_id, "mp"):
        return test_client.post(f"/mp/evidence/media/{media_id}/seal")


def _assert_no_media_payload(response, media) -> None:
    body = response.json()
    assert body["data"] is None and body["success"] is False
    text = response.text
    for leaked in (media.storage_path, media.sha256, media.media_guid, media.core_risk_brief):
        assert leaked and leaked not in text
    assert "object_key" not in text and "version_id" not in text and '"gps"' not in text


async def test_seal_non_creator_forbidden_without_metadata_or_state_change(
    env: SimpleNamespace, test_client: TestClient
) -> None:
    # SP2（及 SZ）对 SP1 的 00 非清单 draft/sealed 越权固化，均 403 且无元数据回显、不改状态
    sp1_nonlist = await _create_draft(
        env,
        env.u_sp,
        node_id=None,
        scene=NonListScene.GENERAL_INSPECTION,
        stage_code="01",
        shot_at=SHOT_AT,
    )
    for intruder in (env.u_sp2, env.u_sz):
        response = _seal_http(env, test_client, intruder, sp1_nonlist.id)
        assert response.status_code == 403, response.text
        _assert_no_media_payload(response, sp1_nonlist)
        row = await _medial_row(env, sp1_nonlist.id)
        assert row.status == "draft" and row.attested_at is None

    owner_seal = _seal_http(env, test_client, env.u_sp, sp1_nonlist.id)
    assert owner_seal.status_code == 200, owner_seal.text
    sealed_row = await _medial_row(env, sp1_nonlist.id)
    attested_at = sealed_row.attested_at
    assert sealed_row.status == "sealed" and attested_at is not None

    for intruder in (env.u_sp2, env.u_sz):
        response = _seal_http(env, test_client, intruder, sp1_nonlist.id)
        assert response.status_code == 403, response.text
        _assert_no_media_payload(response, sp1_nonlist)
        row = await _medial_row(env, sp1_nonlist.id)
        assert row.status == "sealed" and row.attested_at == attested_at

    again = _seal_http(env, test_client, env.u_sp, sp1_nonlist.id)
    assert again.status_code == 200, again.text
    assert (await _medial_row(env, sp1_nonlist.id)).attested_at == attested_at

    # SA2 对 SA1 清单证据 draft/sealed 越权固化
    sa1_manifest = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    response = _seal_http(env, test_client, env.u_sa2, sa1_manifest.id)
    assert response.status_code == 403, response.text
    _assert_no_media_payload(response, sa1_manifest)
    row = await _medial_row(env, sa1_manifest.id)
    assert row.status == "draft" and row.attested_at is None

    assert _seal_http(env, test_client, env.u_sa, sa1_manifest.id).status_code == 200
    manifest_attested = (await _medial_row(env, sa1_manifest.id)).attested_at
    response = _seal_http(env, test_client, env.u_sa2, sa1_manifest.id)
    assert response.status_code == 403, response.text
    _assert_no_media_payload(response, sa1_manifest)
    row = await _medial_row(env, sa1_manifest.id)
    assert row.status == "sealed" and row.attested_at == manifest_attested

    # SA2 对 SA1 的 00 跨类别应急演练 draft/sealed 越权固化
    sa1_drill = await _create_draft(
        env,
        env.u_sa,
        node_id=None,
        scene=NonListScene.CROSS_CATEGORY_DRILL,
        stage_code="02",
        shot_at=SHOT_AT,
    )
    response = _seal_http(env, test_client, env.u_sa2, sa1_drill.id)
    assert response.status_code == 403, response.text
    _assert_no_media_payload(response, sa1_drill)
    row = await _medial_row(env, sa1_drill.id)
    assert row.status == "draft" and row.attested_at is None

    assert _seal_http(env, test_client, env.u_sa, sa1_drill.id).status_code == 200
    drill_attested = (await _medial_row(env, sa1_drill.id)).attested_at
    response = _seal_http(env, test_client, env.u_sa2, sa1_drill.id)
    assert response.status_code == 403, response.text
    _assert_no_media_payload(response, sa1_drill)
    row = await _medial_row(env, sa1_drill.id)
    assert row.status == "sealed" and row.attested_at == drill_attested


async def test_seal_tampered_draft_returns_ex15_without_state_change(
    env: SimpleNamespace, test_client: TestClient
) -> None:
    draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    async with async_db_session() as db, db.begin():
        row = await db.get(BizEvidenceMediaModel, draft.id)
        assert row is not None
        row.integrity_status = "tampered"

    response = _seal_http(env, test_client, env.u_sa, draft.id)
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error_code"] == error_codes.EVIDENCE_INTEGRITY_MISMATCH == "EX-15"
    assert body["data"] is None
    stored = await _medial_row(env, draft.id)
    assert stored.status == "draft" and stored.attested_at is None and stored.integrity_status == "tampered"


@pytest.mark.parametrize("closed_status", ["closed_normal", "closed_rectified"])
async def test_node_media_rejects_closed_node_on_draft_and_seal(
    env: SimpleNamespace, closed_status: str
) -> None:
    draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    await _update_node(
        env,
        env.node_sa_id,
        node_status=closed_status,
        submitted_by_user_id=env.u_sa,
        submitted_role="SA",
    )

    session = await _make_upload_session(env, user_id=env.u_sa, payload=_jpeg())
    with pytest.raises(CustomException) as create_blocked:
        await _create_draft(
            env, env.u_sa, session=session, node_id=env.node_sa_id, shot_at=SHOT_AT
        )
    assert create_blocked.value.code == RET.CONFLICT.code
    _set_ctx(env, env.u_owner)
    async with async_db_session() as db:
        rows = list(
            await db.scalars(
                select(BizEvidenceMediaModel).where(BizEvidenceMediaModel.upload_session_id == session.id)
            )
        )
    assert rows == []

    _set_ctx(env, env.u_sa)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as seal_blocked:
            await EvidenceMediaService(_auth(env.u_sa), db).seal_media(draft.id)
    assert seal_blocked.value.code == RET.CONFLICT.code
    stored = await _medial_row(env, draft.id)
    assert stored.status == "draft" and stored.attested_at is None


async def test_pending_rectify_sa_scope_on_draft_and_seal(env: SimpleNamespace) -> None:
    sa2_draft = await _create_draft(env, env.u_sa2, node_id=env.node_sa_id, shot_at=SHOT_AT)
    await _update_node(
        env,
        env.node_sa_id,
        node_status="pending_rectify",
        has_defect=True,
        submitted_by_user_id=env.u_sa,
        submitted_role="SA",
        submitted_at=datetime.now(UTC),
    )

    session = await _make_upload_session(env, user_id=env.u_sa2, payload=_jpeg())
    with pytest.raises(CustomException) as sa2_create:
        await _create_draft(
            env, env.u_sa2, session=session, node_id=env.node_sa_id, shot_at=SHOT_AT
        )
    assert sa2_create.value.code == RET.FORBIDDEN.code
    assert sa2_create.value.error_code == error_codes.NODE_DUTY_ROLE_FORBIDDEN

    _set_ctx(env, env.u_sa2)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as sa2_seal_own:
            await EvidenceMediaService(_auth(env.u_sa2), db).seal_media(sa2_draft.id)
    assert sa2_seal_own.value.code == RET.FORBIDDEN.code
    assert sa2_seal_own.value.error_code == error_codes.NODE_DUTY_ROLE_FORBIDDEN
    row = await _medial_row(env, sa2_draft.id)
    assert row.status == "draft" and row.attested_at is None

    sa1_draft = await _create_draft(env, env.u_sa, node_id=env.node_sa_id, shot_at=SHOT_AT)
    _set_ctx(env, env.u_sa2)
    async with async_db_session() as db:
        with pytest.raises(CustomException) as sa2_seal_other:
            await EvidenceMediaService(_auth(env.u_sa2), db).seal_media(sa1_draft.id)
    assert sa2_seal_other.value.code == RET.FORBIDDEN.code
    assert sa2_seal_other.value.error_code == error_codes.NODE_DUTY_ROLE_FORBIDDEN

    for user_id in (env.u_sa, env.u_sp, env.u_sz):
        created = await _create_draft(env, user_id, node_id=env.node_sa_id, shot_at=SHOT_AT)
        _set_ctx(env, user_id)
        async with async_db_session() as db:
            sealed = await EvidenceMediaService(_auth(user_id), db).seal_media(created.id)
        assert sealed.status == "sealed" and sealed.attested_at is not None


async def test_no_store_helper_api_log_levels_and_error_fields(
    env: SimpleNamespace, test_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.common.response import SuccessResponse
    from app.modules.mp.evidence.response import no_store_error, no_store_json
    from app.modules.tenant.evidence.service import TenantEvidenceService

    records: list[tuple[str, str]] = []

    def _capture(message) -> None:
        text = message.record["message"]
        if "[证据媒体异常]" in text:
            records.append((message.record["level"].name, text))

    sink_id = logger.add(_capture, level="DEBUG")
    try:
        # 4xx：路由本地捕获 -> warning + no-store，错误响应字段保持完整
        with _http(env, env.u_owner, "pc"):
            response = test_client.get("/tenant/evidence/media/999999999/preview")
        assert response.status_code == 404, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        body = response.json()
        assert set(body) == {"code", "msg", "data", "status_code", "success", "error_code"}
        assert body["status_code"] == 404 and body["success"] is False and body["data"] is None
        assert body["error_code"] is None
        warning_logs = [entry for entry in records if "media_id=999999999 " in entry[1]]
        assert len(warning_logs) == 1 and warning_logs[0][0] == "WARNING"
        assert "object_key" not in response.text and "https://" not in response.text
        records.clear()

        # >=500：mp 路由本地捕获 -> error + no-store，保留原错误响应字段
        async def _preview_upstream_error(self, media_id: int):
            raise CustomException(
                msg="预览上游服务不可用",
                code=RET.BAD_GATEWAY.code,
                error_code="UPSTREAM_UNAVAILABLE",
            )

        monkeypatch.setattr(EvidenceMediaService, "preview_media", _preview_upstream_error)
        with _http(env, env.u_sa, "mp"):
            response = test_client.get("/mp/evidence/media/999999999/preview")
        assert response.status_code == 502, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        body = response.json()
        assert set(body) == {"code", "msg", "data", "status_code", "success", "error_code"}
        assert body["code"] == RET.BAD_GATEWAY.code and body["status_code"] == 502
        assert body["msg"] == "预览上游服务不可用" and body["error_code"] == "UPSTREAM_UNAVAILABLE"
        assert body["success"] is False and body["data"] is None
        error_logs = [entry for entry in records if "media_id=999999999 " in entry[1]]
        assert len(error_logs) == 1 and error_logs[0][0] == "ERROR"
        assert "object_key" not in response.text and "https://" not in response.text
        records.clear()

        # >=500：tenant 路由同样走共用实现 -> error + no-store
        async def _hash_upstream_error(self, media_id: int):
            raise CustomException(msg="哈希核验上游服务不可用", code=RET.SERVICE_UNAVAILABLE.code)

        monkeypatch.setattr(TenantEvidenceService, "verify_media_hash", _hash_upstream_error)
        with _http(env, env.u_owner, "pc"):
            response = test_client.post("/tenant/evidence/media/999999999/hash-verify")
        assert response.status_code == 503, response.text
        assert response.headers.get("Cache-Control") == "no-store"
        assert response.json()["status_code"] == 503
        tenant_error_logs = [entry for entry in records if "media_id=999999999 " in entry[1]]
        assert len(tenant_error_logs) == 1 and tenant_error_logs[0][0] == "ERROR"
        records.clear()

        # 共用 helper 边界行为：4xx warning、5xx error、成功/失败均 no-store
        warn_resp = no_store_error(
            CustomException(msg="业务冲突", code=RET.CONFLICT.code, error_code="BUG"), media_id=77
        )
        assert warn_resp.status_code == 409 and warn_resp.headers["Cache-Control"] == "no-store"
        err_resp = no_store_error(
            CustomException(msg="服务内部错误", code=RET.INTERNAL_SERVER_ERROR.code), media_id=78
        )
        assert err_resp.status_code == 500 and err_resp.headers["Cache-Control"] == "no-store"
        ok_resp = no_store_json(SuccessResponse(data={"ok": True}, msg="ok"))
        assert ok_resp.status_code == 200 and ok_resp.headers["Cache-Control"] == "no-store"
        levels_by_id = {
            ("77" if "media_id=77 " in entry[1] else "78"): entry[0]
            for entry in records
            if "media_id=77 " in entry[1] or "media_id=78 " in entry[1]
        }
        assert levels_by_id == {"77": "WARNING", "78": "ERROR"}
    finally:
        logger.remove(sink_id)
