import io
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from app.core.config import get_settings
from app.storage.file_storage import (
    LocalFileStorage,
    S3FileStorage,
    delete_stored_files,
    get_file_storage,
)

BUCKET = "test-bucket"
REGION = "eu-central-1"


@pytest.fixture
def s3_storage(monkeypatch: pytest.MonkeyPatch) -> Iterator[S3FileStorage]:
    """S3 storage backed by moto's fake S3: nothing reaches AWS and nothing costs money."""
    # Fake credentials, so boto3 can never pick up real ones from ~/.aws during tests.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        yield S3FileStorage(BUCKET, client)


def test_save_then_read_returns_same_bytes(s3_storage: S3FileStorage) -> None:
    s3_storage.save("annotations/a.tsv", io.BytesIO(b"chrom\tpos\n1\t100\n"))

    assert s3_storage.read("annotations/a.tsv") == b"chrom\tpos\n1\t100\n"


def test_save_copies_from_current_position(s3_storage: S3FileStorage) -> None:
    source = io.BytesIO(b"skipped|kept")
    source.seek(len(b"skipped|"))

    s3_storage.save("k", source)

    assert s3_storage.read("k") == b"kept"


def test_read_missing_key_raises_file_not_found(s3_storage: S3FileStorage) -> None:
    with pytest.raises(FileNotFoundError):
        s3_storage.read("does/not/exist")


def test_delete_removes_object(s3_storage: S3FileStorage) -> None:
    s3_storage.save("k", io.BytesIO(b"data"))

    s3_storage.delete("k")

    with pytest.raises(FileNotFoundError):
        s3_storage.read("k")


def test_delete_missing_key_is_no_error(s3_storage: S3FileStorage) -> None:
    s3_storage.delete("never/saved")


def test_errors_are_raised_as_oserror(s3_storage: S3FileStorage) -> None:
    missing_bucket = S3FileStorage("no-such-bucket", s3_storage.client)

    with pytest.raises(OSError):
        missing_bucket.save("k", io.BytesIO(b"data"))
    with pytest.raises(OSError):
        missing_bucket.read("k")
    with pytest.raises(OSError):
        missing_bucket.delete("k")


def test_delete_stored_files_logs_s3_failure(
    s3_storage: S3FileStorage, caplog: pytest.LogCaptureFixture
) -> None:
    delete_stored_files(S3FileStorage("no-such-bucket", s3_storage.client), ["k"])

    assert "Could not delete stored file key=k" in caplog.text


# --- choosing the storage from settings -------------------------------------------------


@pytest.fixture
def fresh_settings() -> Iterator[None]:
    """Both functions cache their result; clear them so each test reads its own env vars."""
    get_settings.cache_clear()
    get_file_storage.cache_clear()
    yield
    get_settings.cache_clear()
    get_file_storage.cache_clear()


def test_local_backend_uses_upload_dir(
    fresh_settings: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))

    storage = get_file_storage()

    assert isinstance(storage, LocalFileStorage)
    assert storage.base_dir == tmp_path


def test_s3_backend_uses_bucket_from_settings(
    fresh_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET", BUCKET)

    storage = get_file_storage()

    assert isinstance(storage, S3FileStorage)
    assert storage.bucket == BUCKET


def test_s3_backend_without_bucket_fails_clearly(
    fresh_settings: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    # An empty value, not delenv: a .env file on your computer might still set S3_BUCKET.
    monkeypatch.setenv("S3_BUCKET", "")

    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        get_file_storage()
