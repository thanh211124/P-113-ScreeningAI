"""Mock unit tests cho MinIO / S3 StorageService (không yêu cầu bật server MinIO thật)."""

from __future__ import annotations

import logging
import uuid
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from src.main import app
from src.services.storage_service import StorageError, StorageService, build_s3_key, clean_filename


def _make_mock_service(*, region: str = "us-east-1", secret: str = "SUPER_SECRET_KEY_DO_NOT_LOG") -> tuple[StorageService, MagicMock]:
    mock_client = MagicMock()
    service = StorageService(
        endpoint_url="http://localhost:9000",
        access_key="minioadmin",
        secret_key=secret,
        bucket="bo01-resumes",
        region=region,
        use_ssl=False,
        s3_client=mock_client,
    )
    return service, mock_client


def test_build_s3_key_and_sanitize_filename():
    cid = uuid.UUID("11111111-2222-3333-4444-555555555555")
    file_hash = "abcdef1234567890" + "0" * 48
    key = build_s3_key(cid, file_hash, "../../CV Nguyễn Văn A (2026).pdf")

    assert key.startswith("campaigns/11111111-2222-3333-4444-555555555555/abcdef1234567890_")
    assert ".." not in key
    assert key.endswith(".pdf")
    assert clean_filename("../../../etc/passwd") == "passwd"


@pytest.mark.asyncio
async def test_ensure_bucket_exists_when_already_present():
    service, mock_client = _make_mock_service()
    mock_client.head_bucket.return_value = {}

    created = await service.ensure_bucket_exists()

    assert created is False
    mock_client.head_bucket.assert_called_once_with(Bucket="bo01-resumes")
    mock_client.create_bucket.assert_not_called()


@pytest.mark.asyncio
async def test_ensure_bucket_exists_creates_when_missing():
    service, mock_client = _make_mock_service(region="ap-southeast-1")
    mock_client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadBucket",
    )

    created = await service.ensure_bucket_exists()

    assert created is True
    mock_client.create_bucket.assert_called_once_with(
        Bucket="bo01-resumes",
        CreateBucketConfiguration={"LocationConstraint": "ap-southeast-1"},
    )


@pytest.mark.asyncio
async def test_upload_resume_file_from_ram_bytes():
    service, mock_client = _make_mock_service()
    cid = uuid.uuid4()
    raw_pdf = b"%PDF-1.4 fake binary resume content"
    file_hash = "9f86d081884c7d659a2feaa0c55ad015" + "a" * 32

    meta = await service.upload_resume_file(
        file_bytes=raw_pdf,
        file_name="senior_dev_cv.pdf",
        content_type="application/pdf",
        campaign_id=cid,
        file_hash=file_hash,
    )

    expected_key = f"campaigns/{cid}/9f86d081884c7d65_senior_dev_cv.pdf"
    assert meta == {
        "s3_key": expected_key,
        "bucket": "bo01-resumes",
        "file_size": len(raw_pdf),
    }
    mock_client.put_object.assert_called_once_with(
        Bucket="bo01-resumes",
        Key=expected_key,
        Body=raw_pdf,
        ContentType="application/pdf",
    )


@pytest.mark.asyncio
async def test_generate_presigned_download_url():
    service, mock_client = _make_mock_service()
    mock_client.generate_presigned_url.return_value = "http://localhost:9000/bo01-resumes/campaigns/1/abc_cv.pdf?X-Amz-Signature=xyz"

    url = await service.generate_presigned_download_url(
        "campaigns/1/abc_cv.pdf",
        expires_in=1800,
        filename="cv.pdf",
    )

    assert url.startswith("http://localhost:9000/bo01-resumes/")
    mock_client.generate_presigned_url.assert_called_once_with(
        ClientMethod="get_object",
        Params={
            "Bucket": "bo01-resumes",
            "Key": "campaigns/1/abc_cv.pdf",
            "ResponseContentDisposition": 'inline; filename="cv.pdf"',
        },
        ExpiresIn=1800,
    )


@pytest.mark.asyncio
async def test_storage_errors_never_leak_secret_key_to_logs(caplog):
    secret = "TOP_SECRET_MINIO_KEY_999999"
    service, mock_client = _make_mock_service(secret=secret)
    mock_client.put_object.side_effect = ClientError(
        {"Error": {"Code": "500", "Message": "Internal Error"}},
        "PutObject",
    )

    with caplog.at_level(logging.ERROR), pytest.raises(StorageError) as exc_info:
        await service.upload_resume_file(
            file_bytes=b"hello",
            file_name="cv.txt",
            content_type="text/plain",
            campaign_id=uuid.uuid4(),
            file_hash="a" * 64,
        )

    assert exc_info.value.code == "STORAGE_UPLOAD_FAILED"
    assert secret not in caplog.text
    assert secret not in str(exc_info.value)


def test_original_file_route_registered():
    paths = set(app.openapi()["paths"].keys())
    assert "/api/campaigns/{target_id}/screenings/{screening_id}/original-file" in paths


@pytest.mark.asyncio
async def test_cloudflare_r2_config_and_bucket_creation():
    """Đảm bảo Cloudflare R2 tự bật SSL, bỏ trailing /{bucket}, và không gửi LocationConstraint='auto'."""
    mock_client = MagicMock()
    mock_client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadBucket",
    )
    service = StorageService(
        endpoint_url="https://abc123.r2.cloudflarestorage.com/p-113-resumes/",
        access_key="r2-key",
        secret_key="r2-secret",
        bucket="p-113-resumes",
        region="auto",
        use_ssl=False,
        s3_client=mock_client,
    )

    assert service.is_cloudflare_r2 is True
    assert service.endpoint_url == "https://abc123.r2.cloudflarestorage.com"
    assert service.use_ssl is True

    created = await service.ensure_bucket_exists()
    assert created is True
    mock_client.create_bucket.assert_called_once_with(Bucket="p-113-resumes")


def test_staged_file_cache_pop_on_read_and_eviction(monkeypatch):
    from src.services import storage_service

    monkeypatch.setattr(storage_service, "_STAGED_CACHE_MAX_BYTES", 10)
    monkeypatch.setattr(storage_service, "_STAGED_CACHE_MAX_ENTRY_BYTES", 8)
    with storage_service._STAGED_CACHE_LOCK:
        storage_service._STAGED_FILE_CACHE.clear()
        storage_service._STAGED_CACHE_TOTAL_BYTES = 0

    storage_service.cache_staged_file_bytes("k1", b"123456")
    storage_service.cache_staged_file_bytes("k2", b"abcdef")
    # k1 evicted because 6 + 6 > 10
    assert storage_service.pop_staged_file_bytes("k1") is None
    assert storage_service.pop_staged_file_bytes("k2") == b"abcdef"
    # Pop-on-read removes k2 immediately
    assert storage_service.pop_staged_file_bytes("k2") is None
