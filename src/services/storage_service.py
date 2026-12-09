"""MinIO / S3-compatible Object Storage Service cho CV Upload & Pre-signed URLs (BO-01).

Kiến trúc 3 tầng:
- Object Storage (MinIO / S3): lưu file CV nhị phân gốc từ RAM stream, cấp Pre-signed URL tạm thời.
- PostgreSQL (Neon DB): chỉ lưu metadata + s3_key + file_hash + anonymized_text.
- RAM: bóc tách & redact trực tiếp trên bytes trong bộ nhớ, không ghi file tạm ra ổ cứng server.

Bảo mật:
- Không bao giờ ghi log access_key hoặc secret_key.
- Toàn bộ lệnh gọi boto3 chạy bất đồng bộ qua `asyncio.to_thread` để không chặn event loop.
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from src.config import Settings, get_settings

logger = logging.getLogger(__name__)


_STAGED_CACHE_MAX_BYTES = 64 * 1024 * 1024
_STAGED_CACHE_MAX_ENTRY_BYTES = 16 * 1024 * 1024
_STAGED_CACHE_TTL_SECONDS = 120.0
_STAGED_CACHE_LOCK = threading.Lock()
_STAGED_FILE_CACHE: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
_STAGED_CACHE_TOTAL_BYTES = 0


def _purge_expired_staged_locked(now: float) -> None:
    global _STAGED_CACHE_TOTAL_BYTES
    expired_keys = [k for k, (exp, _) in _STAGED_FILE_CACHE.items() if exp <= now]
    for k in expired_keys:
        _, blob = _STAGED_FILE_CACHE.pop(k)
        _STAGED_CACHE_TOTAL_BYTES = max(0, _STAGED_CACHE_TOTAL_BYTES - len(blob))


def cache_staged_file_bytes(s3_key: str, data: bytes) -> None:
    """Lưu tạm bytes vừa upload lên R2/S3 cho embedded worker đọc lại ngay (0ms), tự giải phóng sau 1 lần đọc."""
    global _STAGED_CACHE_TOTAL_BYTES
    if not s3_key or not data or len(data) > _STAGED_CACHE_MAX_ENTRY_BYTES:
        return
    now = time.monotonic()
    with _STAGED_CACHE_LOCK:
        _purge_expired_staged_locked(now)
        if s3_key in _STAGED_FILE_CACHE:
            _, prev = _STAGED_FILE_CACHE.pop(s3_key)
            _STAGED_CACHE_TOTAL_BYTES = max(0, _STAGED_CACHE_TOTAL_BYTES - len(prev))
        while _STAGED_FILE_CACHE and _STAGED_CACHE_TOTAL_BYTES + len(data) > _STAGED_CACHE_MAX_BYTES:
            _, oldest = _STAGED_FILE_CACHE.popitem(last=False)
            _STAGED_CACHE_TOTAL_BYTES = max(0, _STAGED_CACHE_TOTAL_BYTES - len(oldest))
        _STAGED_FILE_CACHE[s3_key] = (now + _STAGED_CACHE_TTL_SECONDS, data)
        _STAGED_CACHE_TOTAL_BYTES += len(data)


def pop_staged_file_bytes(s3_key: str) -> bytes | None:
    """Lấy và xóa ngay bytes khỏi bộ đệm RAM nếu còn hạn TTL; trả None nếu miss để fallback tải R2/S3."""
    global _STAGED_CACHE_TOTAL_BYTES
    if not s3_key:
        return None
    now = time.monotonic()
    with _STAGED_CACHE_LOCK:
        _purge_expired_staged_locked(now)
        entry = _STAGED_FILE_CACHE.pop(s3_key, None)
        if entry is None:
            return None
        expires_at, data = entry
        _STAGED_CACHE_TOTAL_BYTES = max(0, _STAGED_CACHE_TOTAL_BYTES - len(data))
        return data if expires_at > now else None


class StorageError(RuntimeError):
    """Lỗi giao tiếp MinIO / S3 Object Storage."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def clean_filename(file_name: str) -> str:
    """Chuẩn hóa tên file an toàn cho S3 Key (chống path traversal & ký tự đặc biệt)."""
    base = Path(file_name or "resume.bin").name
    cleaned = re.sub(r"[^a-zA-Z0-9._\-]", "_", base).strip("._")
    return cleaned[-150:] or "resume.bin"


def build_s3_key(campaign_id: uuid.UUID, file_hash: str, file_name: str) -> str:
    """Sinh S3 Key chuẩn: `campaigns/{campaign_id}/{file_hash[:16]}_{clean_filename}`."""
    return f"campaigns/{campaign_id}/{file_hash[:16]}_{clean_filename(file_name)}"


def build_redacted_s3_key(job_id: uuid.UUID, candidate_id: uuid.UUID) -> str:
    """Sinh S3/R2 Key cho bản PDF đã che vĩnh viễn PII: `resumes/{job_id}/{candidate_id}/redacted.pdf`."""
    return f"resumes/{job_id}/{candidate_id}/redacted.pdf"


class StorageService:
    """Async-safe wrapper cho boto3 S3 client (tương thích MinIO & AWS S3)."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str = "auto",
        use_ssl: bool = False,
        s3_client: Any | None = None,
    ) -> None:
        normalized_endpoint = (endpoint_url or "").strip().rstrip("/")
        # Nếu người dùng copy endpoint R2 có kèm sẵn /{bucket} ở cuối, tự động tách gọn
        if bucket and normalized_endpoint.endswith(f"/{bucket}"):
            normalized_endpoint = normalized_endpoint[: -(len(bucket) + 1)]
        self.endpoint_url = normalized_endpoint
        self._access_key = access_key
        self._secret_key = secret_key
        self.bucket = bucket
        self.region = region or "auto"
        # Cloudflare R2 luôn dùng HTTPS — tự động bật SSL nếu endpoint là https://
        self.use_ssl = True if self.endpoint_url.startswith("https://") else use_ssl
        self._client = s3_client

    @property
    def is_cloudflare_r2(self) -> bool:
        return "r2.cloudflarestorage.com" in self.endpoint_url.lower()

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> StorageService:
        cfg = settings or get_settings()
        return cls(
            endpoint_url=cfg.s3_endpoint_url or cfg.storage_endpoint,
            access_key=cfg.s3_access_key or cfg.storage_access_key,
            secret_key=cfg.s3_secret_key or cfg.storage_secret_key,
            bucket=cfg.s3_bucket_resumes or cfg.storage_bucket,
            region=cfg.s3_region or cfg.storage_region or "auto",
            use_ssl=cfg.s3_use_ssl,
        )

    def _get_client(self) -> Any:
        if self._client is None:
            # boto3 >= 1.36 bật mặc định CRC32 checksum gây lỗi trên Cloudflare R2 -> phải đặt when_required
            boto_config = Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                max_pool_connections=32,
                retries={"max_attempts": 3, "mode": "standard"},
            )
            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint_url or None,
                aws_access_key_id=self._access_key or None,
                aws_secret_access_key=self._secret_key or None,
                region_name="auto" if self.is_cloudflare_r2 else self.region,
                use_ssl=self.use_ssl,
                config=boto_config,
            )
        return self._client

    def _ensure_bucket_sync(self) -> bool:
        client = self._get_client()
        try:
            client.head_bucket(Bucket=self.bucket)
            return False
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code not in ("404", "NoSuchBucket", "NotFound"):
                raise StorageError("STORAGE_BUCKET_CHECK_FAILED", f"Không thể kiểm tra bucket '{self.bucket}'.") from exc

        create_kwargs: dict[str, Any] = {"Bucket": self.bucket}
        # Cloudflare R2 và region 'auto'/'us-east-1' KHÔNG chấp nhận LocationConstraint
        if not self.is_cloudflare_r2 and self.region and self.region not in ("us-east-1", "auto"):
            create_kwargs["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
        try:
            client.create_bucket(**create_kwargs)
            logger.info("Đã khởi tạo S3/R2 bucket '%s' tại %s.", self.bucket, self.endpoint_url)
            return True
        except (ClientError, BotoCoreError) as exc:
            raise StorageError("STORAGE_BUCKET_CREATE_FAILED", f"Không thể tạo bucket '{self.bucket}'.") from exc

    async def ensure_bucket_exists(self) -> bool:
        """Kiểm tra và tự động khởi tạo bucket nếu chưa tồn tại. Trả về True nếu vừa tạo mới."""
        return await asyncio.to_thread(self._ensure_bucket_sync)

    def _upload_sync(self, file_bytes: bytes, s3_key: str, content_type: str) -> dict[str, Any]:
        client = self._get_client()
        try:
            client.put_object(
                Bucket=self.bucket,
                Key=s3_key,
                Body=file_bytes,
                ContentType=content_type,
            )
        except (ClientError, BotoCoreError) as exc:
            logger.error("Upload lên Object Storage thất bại cho key='%s' (bucket='%s').", s3_key, self.bucket)
            raise StorageError(
                "STORAGE_UPLOAD_FAILED",
                "Không thể tải file CV lên Object Storage (MinIO/S3).",
            ) from exc

        return {
            "s3_key": s3_key,
            "bucket": self.bucket,
            "file_size": len(file_bytes),
        }

    async def upload_resume_file(
        self,
        file_bytes: bytes,
        file_name: str,
        content_type: str,
        campaign_id: uuid.UUID,
        file_hash: str,
    ) -> dict[str, Any]:
        """Upload file CV từ bytes trong RAM lên MinIO/S3, trả về metadata {s3_key, bucket, file_size}."""
        s3_key = build_s3_key(campaign_id, file_hash, file_name)
        return await asyncio.to_thread(self._upload_sync, file_bytes, s3_key, content_type)

    async def upload_file_at_key(
        self,
        file_bytes: bytes,
        s3_key: str,
        content_type: str,
    ) -> dict[str, Any]:
        """Upload bytes trực tiếp lên một S3/R2 key chỉ định (vd: `resumes/{job_id}/{candidate_id}/redacted.pdf`)."""
        return await asyncio.to_thread(self._upload_sync, file_bytes, s3_key, content_type)

    def _download_sync(self, s3_key: str) -> bytes:
        client = self._get_client()
        try:
            resp = client.get_object(Bucket=self.bucket, Key=s3_key)
            body = resp["Body"]
            try:
                return bytes(body.read())
            finally:
                body.close()
        except (ClientError, BotoCoreError) as exc:
            logger.error("Tải file từ Object Storage thất bại cho key='%s' (bucket='%s').", s3_key, self.bucket)
            raise StorageError(
                "STORAGE_DOWNLOAD_FAILED",
                "Không thể tải file CV từ Object Storage (MinIO/S3).",
            ) from exc

    async def download_file_bytes(self, s3_key: str) -> bytes:
        """Tải nội dung nhị phân của file từ MinIO/S3 vào RAM (dùng cho background extraction worker)."""
        if not s3_key:
            raise StorageError("STORAGE_KEY_MISSING", "Thiếu S3 key để tải file.")
        return await asyncio.to_thread(self._download_sync, s3_key)

    def _presign_sync(self, s3_key: str, expires_in: int, filename: str | None) -> str:
        client = self._get_client()
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": s3_key}
        if filename:
            safe_name = clean_filename(filename)
            params["ResponseContentDisposition"] = f'inline; filename="{safe_name}"'
        try:
            return str(
                client.generate_presigned_url(
                    ClientMethod="get_object",
                    Params=params,
                    ExpiresIn=expires_in,
                )
            )
        except (ClientError, BotoCoreError) as exc:
            logger.error("Không thể sinh Pre-signed URL cho key='%s' (bucket='%s').", s3_key, self.bucket)
            raise StorageError(
                "STORAGE_PRESIGN_FAILED",
                "Không thể tạo đường dẫn tải file CV gốc từ Object Storage.",
            ) from exc

    async def generate_presigned_download_url(
        self,
        s3_key: str,
        expires_in: int = 3600,
        *,
        filename: str | None = None,
    ) -> str:
        """Sinh Pre-signed URL tạm thời để frontend xem hoặc tải trực tiếp file CV gốc."""
        if not s3_key:
            raise StorageError("STORAGE_KEY_MISSING", "Hồ sơ không có đường dẫn S3 Key hợp lệ.")
        return await asyncio.to_thread(self._presign_sync, s3_key, expires_in, filename)


@lru_cache
def get_storage_service() -> StorageService:
    """Singleton StorageService cho ứng dụng (có thể override bằng FastAPI dependency_overrides)."""
    return StorageService.from_settings()
