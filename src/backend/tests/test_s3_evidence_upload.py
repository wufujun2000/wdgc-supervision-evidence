"""证据专用 S3 上传与受控读取：Versioning、VersionId 绑定、预签名与流式哈希。"""

from __future__ import annotations

import hashlib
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


class _StreamingBody:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.offset = 0
        self.read_sizes: list[int] = []
        self.closed = False

    def read(self, size: int) -> bytes:
        self.read_sizes.append(size)
        assert size <= 1024 * 1024
        chunk = self.payload[self.offset : self.offset + size]
        self.offset += len(chunk)
        return chunk

    def close(self) -> None:
        self.closed = True


class _Client:
    def __init__(
        self,
        *,
        existing: dict[str, Any] | None = None,
        versioning: str = "Enabled",
        payload: bytes = b"",
    ) -> None:
        self.existing = existing
        self.versioning = versioning
        self.uploads: list[dict[str, Any]] = []
        self.presigns: list[dict[str, Any]] = []
        self.get_calls: list[dict[str, Any]] = []
        self.payload = payload
        self.body: _StreamingBody | None = None
        self.head_count = 0

    def get_bucket_versioning(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs == {"Bucket": "evidence"}
        return {"Status": self.versioning}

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
        raise AssertionError("普通证据上传服务不得调用 Legal Hold ON/OFF")

    def generate_presigned_url(self, client_method: str, **kwargs: Any) -> str:
        self.presigns.append({"ClientMethod": client_method, **kwargs})
        return "https://signed.example/read-only"

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        self.get_calls.append(kwargs)
        self.body = _StreamingBody(self.payload)
        return {"Body": self.body}


def _adapter(client: _Client, part_size: int = 5) -> S3StorageAdapter:
    adapter = S3StorageAdapter.__new__(S3StorageAdapter)
    adapter.config = _config(part_size)
    adapter.bucket_name = "evidence"
    adapter.client = client  # type: ignore[assignment]
    return adapter


@pytest.mark.parametrize("size", [5 * 1024 * 1024 - 1, 5 * 1024 * 1024, 5 * 1024 * 1024 + 1])
async def test_evidence_upload_uses_5mib_transfer_and_returns_real_version(tmp_path: Path, size: int) -> None:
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


async def test_existing_same_sha_is_reused_without_legal_hold_call(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(existing={"VersionId": "existing-version", "Metadata": {"sha256": SHA.upper()}})
    result = await _adapter(client).upload_evidence(
        str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
    )
    assert result == ("evidence/1/2/session.jpg", "existing-version")
    assert client.uploads == []


async def test_existing_different_sha_never_overwrites(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(existing={"VersionId": "existing-version", "Metadata": {"sha256": "b" * 64}})
    with pytest.raises(CustomException, match="不同内容"):
        await _adapter(client).upload_evidence(
            str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
        )
    assert client.uploads == []


async def test_bucket_versioning_is_verified_before_upload(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(versioning="Suspended")
    with pytest.raises(CustomException, match="Versioning"):
        await _adapter(client).upload_evidence(
            str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
        )
    assert client.uploads == [] and client.head_count == 0


async def test_missing_version_id_fails_instead_of_fake_success(tmp_path: Path) -> None:
    local = tmp_path / "evidence.bin"
    local.write_bytes(b"local")
    client = _Client(existing={"Metadata": {"sha256": SHA}})
    with pytest.raises(CustomException, match="VersionId"):
        await _adapter(client).upload_evidence(
            str(local), "evidence/1/2/session.jpg", sha256=SHA, content_type="image/jpeg"
        )


async def test_evidence_preview_presigns_internal_key_and_version_id() -> None:
    client = _Client()
    url = await _adapter(client).get_evidence_url("evidence/1/2/session.jpg", "ver-1", 300)
    assert url == "https://signed.example/read-only"
    assert client.presigns == [
        {
            "ClientMethod": "get_object",
            "Params": {
                "Bucket": "evidence",
                "Key": "evidence/1/2/session.jpg",
                "VersionId": "ver-1",
            },
            "ExpiresIn": 300,
        }
    ]


async def test_hash_evidence_streams_in_chunks_and_closes_body() -> None:
    payload = b"x" * (2 * 1024 * 1024 + 123)
    client = _Client(payload=payload)
    digest = await _adapter(client).hash_evidence_object("evidence/1/2/session.jpg", "ver-1")
    assert digest == hashlib.sha256(payload).hexdigest()
    assert client.get_calls == [
        {"Bucket": "evidence", "Key": "evidence/1/2/session.jpg", "VersionId": "ver-1"}
    ]
    assert client.body is not None and client.body.closed
    assert client.body.read_sizes and all(size == 1024 * 1024 for size in client.body.read_sizes)
    assert len(client.body.read_sizes) == 4  # 3 个数据块 + 1 次 EOF 探测，未整文件载入内存
