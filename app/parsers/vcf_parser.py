from collections.abc import Iterable, Iterator

from app.parsers.common import ParseError

ALLOWED_EXTENSIONS = (".vcf", ".vcf.gz")
REQUIRED_COLUMNS = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO"]
MISSING_VALUE = "."

NumberedLines = Iterator[tuple[int, str]]


class VcfParseError(ParseError):
    """Raised when an uploaded file is not a valid VCF file."""


def has_valid_extension(filename: str) -> bool:
    return filename.lower().endswith(ALLOWED_EXTENSIONS)


def _empty_to_none(value: str) -> str | None:
    return None if value == MISSING_VALUE else value


def _to_float(value: str, line_number: int) -> float | None:
    if value == MISSING_VALUE:
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise VcfParseError(f"Line {line_number}: invalid number '{value}'") from exc


def _parse_info(info: str) -> dict[str, str]:
    result = {}
    if info == MISSING_VALUE:
        return result
    for item in info.split(";"):
        if "=" in item:
            key, value = item.split("=", 1)
            result[key] = value
        else:
            result[item] = ""
    return result


def _read_header(numbered_lines: NumberedLines) -> str:
    """Consume the meta lines and the #CHROM line. Return the ##fileformat value."""
    file_format = None
    for line_number, line in numbered_lines:
        if not line.strip():
            continue
        if line.startswith("##"):
            if line.startswith("##fileformat="):
                file_format = line.split("=", 1)[1].strip()
            continue
        if not line.startswith("#CHROM"):
            raise VcfParseError(f"Line {line_number}: data found before #CHROM header")
        if line.split("\t")[:8] != REQUIRED_COLUMNS:
            raise VcfParseError(f"Line {line_number}: invalid header line")
        if file_format is None or not file_format.startswith("VCF"):
            raise VcfParseError("Missing or invalid ##fileformat line")
        return file_format
    raise VcfParseError("Missing #CHROM header line")


def _parse_data_line(line: str, line_number: int) -> list[dict]:
    """Turn one variant line into one row per ALT allele."""
    fields = line.split("\t")
    if len(fields) < 8:
        raise VcfParseError(f"Line {line_number}: expected at least 8 columns")

    chrom, pos, variant_id, ref, alt, qual, filter_value, info = fields[:8]

    try:
        position = int(pos)
    except ValueError as exc:
        raise VcfParseError(f"Line {line_number}: invalid position '{pos}'") from exc

    alts = [_empty_to_none(single) for single in alt.split(",")]
    info_values = _parse_info(info)
    af_values = info_values["AF"].split(",") if "AF" in info_values else []

    if af_values and len(af_values) != len(alts):
        raise VcfParseError(
            f"Line {line_number}: AF has {len(af_values)} value(s) for {len(alts)} ALT allele(s)"
        )

    qual_value = _to_float(qual, line_number)
    variant_id_value = _empty_to_none(variant_id)
    filter_text = _empty_to_none(filter_value)

    return [
        {
            "chrom": chrom,
            "pos": position,
            "variant_id": variant_id_value,
            "ref": ref,
            "alt": single_alt,
            "qual": qual_value,
            "filter": filter_text,
            "af": _to_float(af_values[index], line_number) if af_values else None,
        }
        for index, single_alt in enumerate(alts)
    ]


def _iter_variants(numbered_lines: NumberedLines) -> Iterator[dict]:
    for line_number, line in numbered_lines:
        if not line.strip():
            continue
        yield from _parse_data_line(line, line_number)


def parse_vcf(lines: Iterable[str]) -> tuple[str, Iterator[dict]]:
    """Check the header and return (file_format, variant rows).

    The header is checked straight away, so a bad header raises here. The data lines are
    parsed lazily while the returned iterator is consumed, so the whole file never has to
    be held in memory. A bad data line raises VcfParseError during that iteration.
    """
    numbered_lines = enumerate(lines, start=1)
    file_format = _read_header(numbered_lines)
    return file_format, _iter_variants(numbered_lines)
