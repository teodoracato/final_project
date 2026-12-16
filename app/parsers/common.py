import gzip
import zlib
from collections.abc import Iterator
from typing import BinaryIO


class ParseError(Exception):
    """Base class for errors raised when an uploaded file cannot be parsed."""


def decode_content(filename: str, content: bytes) -> str:
    """Decompress .gz files, then decode the bytes as UTF-8 text (for a stored file)."""
    if filename.lower().endswith(".gz"):
        try:
            content = gzip.decompress(content)
        except OSError as exc:
            raise ParseError("File is not a valid gzip archive") from exc
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("File is not a valid text file") from exc


def iter_text_lines(filename: str, source: BinaryIO) -> Iterator[str]:
    """Yield the lines of an uploaded file one at a time, without the line break.

    Gzip files (.gz) are decompressed while they are read, so the whole file is never
    held in memory. Problems with the content are raised as ParseError during iteration.
    The source is not closed.
    """
    is_gzip = filename.lower().endswith(".gz")
    stream = gzip.GzipFile(fileobj=source, mode="rb") if is_gzip else source
    try:
        for raw_line in stream:
            yield raw_line.decode("utf-8").rstrip("\r\n")
    except UnicodeDecodeError as exc:
        raise ParseError("File is not a valid text file") from exc
    except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
        # zlib.error: the header is fine but the compressed data inside is corrupt.
        raise ParseError("File is not a valid gzip archive") from exc
