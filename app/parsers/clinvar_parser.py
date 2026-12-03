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


def _is_valid_entry(fields: list[str], columns: list[str]) -> bool:
    """A valid entry has every column, a numeric AlleleID and genomic coordinates."""
    if len(fields) != len(columns):
        return False
    row = dict(zip(columns, fields, strict=True))
    return (
        row["AlleleID"].isdigit()
        and row["Chromosome"].strip().lower() not in MISSING_VALUES
        and _is_positive_int(row["Start"])
        and _is_positive_int(row["Stop"])
        and int(row["Start"]) <= int(row["Stop"])
    )


def parse_clinvar(text: str) -> ClinvarSummary:
    lines = text.splitlines()
    if not lines or not lines[0].strip():
        raise ClinvarParseError("Line 1: file is empty or has no header")

    # The NCBI file starts its header with "#AlleleID"; the simplified one does not.
    columns = lines[0].lstrip("#").split("\t")
    column_format = _detect_format(columns)

    entry_count = 0
    invalid_count = 0
    for line in lines[1:]:
        if not line.strip():
            continue
        if _is_valid_entry(line.split("\t"), columns):
            entry_count += 1
        else:
            invalid_count += 1

    return ClinvarSummary(column_format, entry_count, invalid_count)
