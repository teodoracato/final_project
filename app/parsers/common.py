import gzip


class ParseError(Exception):
    """Base class for errors raised when an uploaded file cannot be parsed."""


def decode_content(filename: str, content: bytes) -> str:
    """Decompress .gz files, then decode the bytes as UTF-8 text."""
    if filename.lower().endswith(".gz"):
        try:
            content = gzip.decompress(content)
        except OSError as exc:
            raise ParseError("File is not a valid gzip archive") from exc
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("File is not a valid text file") from exc
