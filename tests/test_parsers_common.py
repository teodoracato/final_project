import gzip
import io

import pytest

from app.parsers.common import ParseError, iter_text_lines


def test_reads_plain_text_lines_without_line_breaks():
    source = io.BytesIO(b"first\r\nsecond\nthird")

    assert list(iter_text_lines("calls.vcf", source)) == ["first", "second", "third"]


def test_reads_gzipped_lines_when_the_name_ends_in_gz():
    source = io.BytesIO(gzip.compress(b"a\nb\n"))

    assert list(iter_text_lines("calls.vcf.gz", source)) == ["a", "b"]


def test_plain_text_named_gz_is_rejected():
    source = io.BytesIO(b"##fileformat=VCFv4.2\n")

    with pytest.raises(ParseError, match="valid gzip archive"):
        list(iter_text_lines("fake.vcf.gz", source))


def test_truncated_gzip_is_rejected():
    compressed = gzip.compress(b"line\n" * 500)[:-20]

    with pytest.raises(ParseError, match="valid gzip archive"):
        list(iter_text_lines("calls.vcf.gz", io.BytesIO(compressed)))


def test_corrupt_gzip_data_is_rejected():
    # The gzip header is intact, but the compressed body is damaged (zlib.error, not EOFError).
    corrupt = bytearray(gzip.compress(b"chr1\t1\t.\tA\tG\t.\t.\t.\n" * 200))
    for index in range(12, len(corrupt) - 8, 7):
        corrupt[index] ^= 0xFF

    with pytest.raises(ParseError, match="valid gzip archive"):
        list(iter_text_lines("calls.vcf.gz", io.BytesIO(bytes(corrupt))))


def test_non_utf8_content_is_rejected():
    with pytest.raises(ParseError, match="valid text file"):
        list(iter_text_lines("calls.vcf", io.BytesIO(b"\xff\xfe bad\n")))


def test_source_is_left_open_after_reading():
    source = io.BytesIO(b"a\nb\n")

    list(iter_text_lines("calls.vcf", source))

    assert not source.closed
