import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import BinaryIO

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import UploadTooLargeError

READ_CHUNK_BYTES = 1024 * 1024
# Uploads up to this size stay in memory. Larger ones spill over to a temporary file on disk.
SPOOL_MEMORY_BYTES = 8 * 1024 * 1024


def get_max_upload_bytes() -> int:
    return get_settings().max_upload_bytes


@asynccontextmanager
async def spooled_upload(upload: UploadFile, max_bytes: int) -> AsyncIterator[BinaryIO]:
    """Copy an upload into a temporary file one chunk at a time, rewound to the start.

    Raises UploadTooLargeError as soon as the upload passes max_bytes. The temporary file
    is deleted when the block ends.
    """
    with tempfile.SpooledTemporaryFile(max_size=SPOOL_MEMORY_BYTES) as spool:
        received = 0
        while chunk := await upload.read(READ_CHUNK_BYTES):
            received += len(chunk)
            if received > max_bytes:
                raise UploadTooLargeError(max_bytes)
            spool.write(chunk)
        spool.seek(0)
        yield spool
