import logging
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Any, BinaryIO, Protocol

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class FileStorage(Protocol):
    """Where the raw bytes of uploaded files are kept."""

    def save(self, key: str, source: BinaryIO) -> None: ...

    def read(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


def delete_stored_files(storage: FileStorage, keys: list[str]) -> None:
    """Remove files from storage. A failure is logged, it does not undo the database change."""
    for key in keys:
        try:
            storage.delete(key)
        except OSError:
            logger.error("Could not delete stored file key=%s", key, exc_info=True)


class LocalFileStorage:
    """Keeps uploaded files in a folder on the local disk."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def save(self, key: str, source: BinaryIO) -> None:
        """Copy the stream from its current position to the end into the file at key."""
        path = self.base_dir / key
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as target:
            shutil.copyfileobj(source, target)

    def read(self, key: str) -> bytes:
        return (self.base_dir / key).read_bytes()

    def delete(self, key: str) -> None:
        (self.base_dir / key).unlink(missing_ok=True)


class S3FileStorage:
    """Keeps uploaded files as objects in an Amazon S3 bucket.

    Errors are raised as OSError (FileNotFoundError for a missing key), the same errors
    LocalFileStorage raises, so the rest of the app does not depend on which storage it uses.
    """

    def __init__(self, bucket: str, client: Any) -> None:
        self.bucket = bucket
        self.client = client

    def save(self, key: str, source: BinaryIO) -> None:
        """Upload the stream from its current position to the end as the object at key."""
        try:
            self.client.upload_fileobj(source, self.bucket, key)
        except (BotoCoreError, ClientError) as exc:
            raise OSError(f"Could not save s3://{self.bucket}/{key}") from exc

    def read(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
            return response["Body"].read()
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "NoSuchKey":
                raise FileNotFoundError(f"s3://{self.bucket}/{key}") from exc
            raise OSError(f"Could not read s3://{self.bucket}/{key}") from exc
        except BotoCoreError as exc:
            raise OSError(f"Could not read s3://{self.bucket}/{key}") from exc

    def delete(self, key: str) -> None:
        """Delete the object at key. Like unlink(missing_ok=True), a missing key is no error."""
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise OSError(f"Could not delete s3://{self.bucket}/{key}") from exc


@lru_cache
def get_file_storage() -> FileStorage:
    """Build the storage chosen by STORAGE_BACKEND once, on first use."""
    settings = get_settings()
    if settings.storage_backend == "s3":
        if not settings.s3_bucket:
            raise RuntimeError("STORAGE_BACKEND=s3 needs S3_BUCKET to be set")
        # boto3 finds the credentials itself: ~/.aws/credentials on your computer,
        # the task's IAM role when the app runs on ECS. They never appear in the code.
        client = boto3.client("s3", region_name=settings.aws_region)
        return S3FileStorage(settings.s3_bucket, client)
    return LocalFileStorage(Path(settings.upload_dir))
