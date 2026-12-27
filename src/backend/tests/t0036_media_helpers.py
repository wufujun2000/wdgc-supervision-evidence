"""测试辅助：为既有 rectify-close 用例补齐 DEC-005 §六 4 项已固化媒体前置数据。"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.database import async_db_session
from app.core.tenant_context import cleared_tenant_context
from app.modules.mp.evidence.model import BizEvidenceMediaModel, BizEvidenceUploadSessionModel
from app.modules.task.storage.node.model import StorageNodeModel
from app.modules.tenant.project.model import BizProjectModel
from app.modules.tenant.project_node.model import BizProjectNodeModel


def seed_rectify_close_media(
    project_node_id: int,
    *,
    creator_user_id: int = 1,
    emp_no: str = "EMP0001",
    include: tuple[tuple[str, str], ...] = (
        ("photo", "QZ"),
        ("paper", "QZ"),
        ("photo", "HW"),
        ("paper", "HW"),
    ),
) -> list[int]:
    """为指定节点写入已固化（sealed）的 4 项整改齐件媒体行并返回 ID 列表。"""

    async def _do() -> list[int]:
        async with async_db_session() as db:
            with cleared_tenant_context():
                node = await db.get(BizProjectNodeModel, project_node_id)
                assert node is not None, f"node {project_node_id} not found"
                project = await db.get(BizProjectModel, node.project_id)
                assert project is not None, f"project {node.project_id} not found"
                storage = (
                    await db.scalars(
                        select(StorageNodeModel).where(StorageNodeModel.is_deleted.is_(False)).limit(1)
                    )
                ).first()
                if storage is None:
                    storage = StorageNodeModel(
                        name=f"test-s3-{uuid.uuid4().hex[:6]}",
                        protocol="s3",
                        host="127.0.0.1",
                        port=9000,
                        bucket="test-bucket",
                        region="cn-test",
                        is_default=True,
                        status=0,
                    )
                    db.add(storage)
                    await db.flush()

                now = datetime.now(UTC).replace(microsecond=123000)
                ids: list[int] = []
                for idx, (kind, flag) in enumerate(include, start=1):
                    ext = ".jpg"
                    sid = uuid.uuid4().hex
                    sha = hashlib.sha256(f"{project_node_id}-{kind}-{flag}-{sid}".encode()).hexdigest()
                    session = BizEvidenceUploadSessionModel(
                        tenant_id=node.tenant_id,
                        project_id=node.project_id,
                        storage_node_id=storage.id,
                        filename=f"seed_{kind}_{flag}_{idx}{ext}",
                        normalized_ext=ext,
                        file_size=1024,
                        sha256=sha,
                        content_type="image/jpeg",
                        chunk_size=1024,
                        total_chunks=1,
                        temp_path=f"/tmp/fake_{sid}{ext}",
                        status="done",
                        expires_at=now,
                        remote_key=f"evidence/{node.tenant_id}/{node.project_id}/{sid}{ext}",
                        remote_version_id=f"ver-{sid[:12]}",
                        legal_hold_status="pending",
                        created_id=creator_user_id,
                        updated_id=creator_user_id,
                    )
                    db.add(session)
                    await db.flush()

                    relpath = (
                        f"{project.project_code}/{node.category_code}_test/{node.stage_code}_test/"
                        f"20261226/{kind}/{project.project_code}_{node.category_code}_{node.stage_code}_"
                        f"{node.node_code}_{node.capture_mode}_20261226100000123-{idx:02d}_{flag}.JPG"
                    )
                    media = BizEvidenceMediaModel(
                        tenant_id=node.tenant_id,
                        project_id=node.project_id,
                        project_node_id=node.id,
                        upload_session_id=session.id,
                        object_key=session.remote_key,
                        version_id=session.remote_version_id or "v1",
                        status="sealed",
                        integrity_status="valid",
                        lock_status="pending",
                        project_code=project.project_code,
                        category_code=node.category_code,
                        stage_code=node.stage_code,
                        node_code=node.node_code,
                        capture_mode=node.capture_mode,
                        media_kind=kind,
                        shot_at=now,
                        shooter_emp_no=emp_no,
                        related_doc_nos="A.0.3-001" if (kind == "paper" and flag == "QZ") else ("B.0.9-001" if (kind == "paper" and flag == "HW") else ""),
                        core_risk_brief=f"整改齐件测试-{kind}-{flag}",
                        media_guid=str(uuid.uuid4()),
                        rectify_flag=flag,
                        sha256=sha,
                        attested_at=now,
                        uploader_emp_no=emp_no,
                        storage_path=relpath,
                        attach_tag=flag,
                        is_accident=False,
                        min_duty_role=node.min_duty_role,
                        created_id=creator_user_id,
                        updated_id=creator_user_id,
                    )
                    db.add(media)
                    await db.flush()
                    ids.append(media.id)
                await db.commit()
                return ids

    return asyncio.run(_do())
