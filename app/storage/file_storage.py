import logging
import shutil
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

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


@lru_cache
def get_file_storage() -> FileStorage:
    return LocalFileStorage(Path(get_settings().upload_dir))
