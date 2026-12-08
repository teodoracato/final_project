from collections.abc import Iterable
from dataclasses import dataclass

from app.parsers.common import ParseError

ALLOWED_EXTENSIONS = (".txt", ".tsv", ".txt.gz", ".tsv.gz")

FULL_FORMAT = "full"
SIMPLIFIED_FORMAT = "simplified"
FULL_FORMAT_MIN_COLUMNS = 32
SIMPLIFIED_COLUMNS = [
    "AlleleID",
    "Type",
    "Name",
    "GeneSymbol",
    "ClinicalSignificance",
    "ReviewStatus",
    "Assembly",
    "Chromosome",
    "Start",
    "Stop",
    "ReferenceAlleleVCF",
    "AlternateAlleleVCF",
]
# Both formats must have these columns for an entry to be checked.
ENTRY_COLUMNS = ("AlleleID", "Chromosome", "Start", "Stop")
MISSING_VALUES = {"", "na", "-"}


class ClinvarParseError(ParseError):
    """Raised when an uploaded file is not a valid ClinVar annotation file."""


@dataclass
class ClinvarSummary:
    column_format: str
    entry_count: int
    invalid_count: int


def has_valid_extension(filename: str) -> bool:
    return filename.lower().endswith(ALLOWED_EXTENSIONS)


def _detect_format(columns: list[str]) -> str:
    if columns[0] == "AlleleID" and len(columns) >= FULL_FORMAT_MIN_COLUMNS:
        missing = [name for name in ENTRY_COLUMNS if name not in columns]
        if missing:
            raise ClinvarParseError(
                "Line 1: full ClinVar header is missing required column(s): " + ", ".join(missing)
            )
        return FULL_FORMAT
    if columns == SIMPLIFIED_COLUMNS:
        return SIMPLIFIED_FORMAT
    raise ClinvarParseError(
        "Line 1: header is neither the full ClinVar format "
        f"(AlleleID first, at least {FULL_FORMAT_MIN_COLUMNS} columns) "
        f"nor the simplified {len(SIMPLIFIED_COLUMNS)}-column format"
    )


def _is_positive_int(value: str) -> bool:
    return value.isdigit() and int(value) > 0


def _is_valid_entry(fields: list[str], column_count: int, positions: dict[str, int]) -> bool:
    """A valid entry has every column, a numeric AlleleID and genomic coordinates."""
    if len(fields) != column_count:
        return False
    allele_id = fields[positions["AlleleID"]]
    chromosome = fields[positions["Chromosome"]]
    start = fields[positions["Start"]]
    stop = fields[positions["Stop"]]
    return (
        allele_id.isdigit()
        and chromosome.strip().lower() not in MISSING_VALUES
        and _is_positive_int(start)
        and _is_positive_int(stop)
        and int(start) <= int(stop)
    )


def parse_clinvar(lines: Iterable[str]) -> ClinvarSummary:
    """Count the valid and invalid entries, reading one line at a time."""
    rows = iter(lines)
    header = next(rows, "")
    if not header.strip():
        raise ClinvarParseError("Line 1: file is empty or has no header")

    # The NCBI file starts its header with "#AlleleID"; the simplified one does not.
    columns = header.lstrip("#").split("\t")
    column_format = _detect_format(columns)
    positions = {name: columns.index(name) for name in ENTRY_COLUMNS}

    entry_count = 0
    invalid_count = 0
    for line in rows:
        if not line.strip():
            continue
        if _is_valid_entry(line.split("\t"), len(columns), positions):
            entry_count += 1
        else:
            invalid_count += 1

    return ClinvarSummary(column_format, entry_count, invalid_count)
