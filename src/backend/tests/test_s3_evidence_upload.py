"""证据专用 S3 保护上传：Versioning、ObjectLock、VersionId 与 LegalHold。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.core.exceptions import CustomException
from app.modules.task.storage.core.base import StorageAdapterConfig, StorageProtocol
from app.modules.task.storage.core.s3_adapter import S3StorageAdapter

SHA = "a" * 64


def _config(part_size: int = 5) -> StorageAdapterConfig:
    return StorageAdapterConfig(
        protocol=StorageProtocol.S3,
        port=443,
        endpoint="https://example.invalid",
        bucket="evidence",
        username="ak",
        password="sk",
        multipart_part_size=part_size,
        multipart_concurrency=2,
        multipart_memory_budget=32,
    )


def _not_found() -> ClientError:
    return ClientError({"Error": {"Code": "404", "Message": "not found"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")


class _Client:
    def __init__(self, *, existing: dict[str, Any] | None = None, versioning: str = "Enabled", lock: str = "Enabled") -> None:
        self.existing = existing
        self.versioning = versioning
        self.lock = lock
        self.uploads: list[dict[str, Any]] = []
        self.holds: list[dict[str, Any]] = []
        self.head_count = 0

    def get_bucket_versioning(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs == {"Bucket": "evidence"}
        return {"Status": self.versioning}

    def get_object_lock_configuration(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs == {"Bucket": "evidence"}
        return {"ObjectLockConfiguration": {"ObjectLockEnabled": self.lock}}

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs == {"Bucket": "evidence", "Key": "evidence/1/2/session.jpg"}
        self.head_count += 1
        if self.existing is None and self.head_count == 1:
            raise _not_found()
        if self.existing is not None:
            return self.existing
        return {"VersionId": "new-version", "Metadata": {"sha256": SHA}, "ContentLength": 5 * 1024 * 1024 + 1}

    def upload_file(self, local_path: str, bucket: str, key: str, **kwargs: Any) -> None:
        self.uploads.append({"local_path": local_path, "Bucket": bucket, "Key": key, **kwargs})

    def put_object_legal_hold(self, **kwargs: Any) -> None:
        self.holds.append(kwargs)


def _adapter(client: _Client, part_size: int = 5) -> S3StorageAdapter:
    adapter = S3StorageAdapter.__new__(S3StorageAdapter)
    adapter.config = _config(part_size)
    adapter.bucket_name = "evidence"
    adapter.client = client  # type: ignore[assignment]
    return adapter


@pytest.mark.parametrize("size", [5 * 1024 * 1024 - 1, 5 * 1024 * 1024, 5 * 1024 * 1024 + 1])
async def test_evidence_upload_uses_5mib_transfer_and_locks_returned_version(tmp_path: Path, size: int) -> None:
    # 三种文件尺寸都只验证 SDK 配置与调用，不触发真实云或真实 Multipart IO。
    local = tmp_path / f"evidence-{size}.bin"
    local.write_bytes(b"local")
    client = _Client()
    result = await _adapter(client).upload_evidence(
        str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
    )
    assert result == ("evidence/1/2/session.jpg", "new-version")
    assert len(client.uploads) == 1
    upload = client.uploads[0]
    assert upload["ExtraArgs"] == {"Metadata": {"sha256": SHA}, "ContentType": "image/jpeg"}
    config = upload["Config"]
    assert config.multipart_threshold == 5 * 1024 * 1024
    assert config.multipart_chunksize == 5 * 1024 * 1024
    assert config.max_concurrency == 2
    assert client.holds == [
        {
            "Bucket": "evidence",
            "Key": "evidence/1/2/session.jpg",
            "VersionId": "new-version",
            "LegalHold": {"Status": "ON"},
        }
    ]


async def test_existing_same_sha_is_reused_and_hold_reasserted(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(existing={"VersionId": "existing-version", "Metadata": {"sha256": SHA.upper()}})
    result = await _adapter(client).upload_evidence(
        str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
    )
    assert result == ("evidence/1/2/session.jpg", "existing-version")
    assert client.uploads == []
    assert client.holds[0]["VersionId"] == "existing-version"


async def test_existing_different_sha_never_overwrites(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(existing={"VersionId": "existing-version", "Metadata": {"sha256": "b" * 64}})
    with pytest.raises(CustomException, match="不同内容"):
        await _adapter(client).upload_evidence(
            str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
        )
    assert client.uploads == [] and client.holds == []


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"versioning": "Suspended"}, "Versioning"),
        ({"lock": "Disabled"}, "ObjectLock"),
    ],
)
async def test_bucket_protection_is_verified_before_upload(tmp_path: Path, kwargs: dict[str, Any], message: str) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(**kwargs)
    with pytest.raises(CustomException, match=message):
        await _adapter(client).upload_evidence(
            str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
        )
    assert client.uploads == [] and client.holds == [] and client.head_count == 0


async def test_missing_version_id_fails_instead_of_fake_success(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(existing={"Metadata": {"sha256": SHA}})
    with pytest.raises(CustomException, match="VersionId"):
        await _adapter(client).upload_evidence(
            str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
        )
    assert client.holds == []
