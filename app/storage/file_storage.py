import shutil
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

from app.core.config import get_settings


class FileStorage(Protocol):
    """Where the raw bytes of uploaded files are kept."""

    def save(self, key: str, source: BinaryIO) -> None: ...

    def delete(self, key: str) -> None: ...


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

    def delete(self, key: str) -> None:
        (self.base_dir / key).unlink(missing_ok=True)


@lru_cache
def get_file_storage() -> FileStorage:
    return LocalFileStorage(Path(get_settings().upload_dir))
