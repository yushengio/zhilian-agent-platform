from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from minio import Minio

from src.core.config import get_settings


def test_upload():
    settings = get_settings()
    client = Minio(
        settings.MINIO_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=settings.MINIO_SECURE,
    )
    bucket_name = "knowledge-docs-test"
    object_name = "pytest-upload.txt"
    try:
        exists = client.bucket_exists(bucket_name)
    except Exception as exc:
        pytest.skip(f"MinIO 不可用: {type(exc).__name__}")
    try:
        if not exists:
            client.make_bucket(bucket_name)
        with TemporaryDirectory() as temporary_directory:
            source_path = Path(temporary_directory) / "upload.txt"
            source_path.write_bytes(b"chenguang test upload")
            client.fput_object(bucket_name, object_name, str(source_path))
        assert client.stat_object(bucket_name, object_name).size > 0
    finally:
        try:
            client.remove_object(bucket_name, object_name)
        except Exception:
            pass
