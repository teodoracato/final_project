import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum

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

# The simplified format keeps the VCF position in Start. In the full NCBI format, Start is the
# HGVS position (different for indels), so the VCF position has its own column.
POSITION_COLUMN = {SIMPLIFIED_FORMAT: "Start", FULL_FORMAT: "PositionVCF"}
REF_COLUMN = "ReferenceAlleleVCF"
ALT_COLUMN = "AlternateAlleleVCF"
# Case-sensitive on purpose: ClinVar writes alleles in upper case; "na" (missing) must not match.
ALLELE_PATTERN = re.compile(r"[ACGTN]+")


class Assembly(StrEnum):
    """Reference genome build. ClinVar lists each variant once per build, at different positions."""

    GRCH37 = "GRCh37"
    GRCH38 = "GRCh38"


class ClinvarParseError(ParseError):
    """Raised when an uploaded file is not a valid ClinVar annotation file."""


@dataclass
class ClinvarSummary:
    column_format: str
    entry_count: int
    invalid_count: int


@dataclass(frozen=True)
class ClinvarEntry:
    """A ClinVar row that can be matched to a VCF variant."""

    chrom: str
    pos: int
    ref: str
    alt: str
    gene: str | None
    clinical_significance: str | None


def has_valid_extension(filename: str) -> bool:
    return filename.lower().endswith(ALLOWED_EXTENSIONS)


def normalize_significance(value: str) -> str | None:
    """Write a significance as the ClinVar VCF does: "Likely pathogenic" -> "Likely_pathogenic"."""
    known = _known(value)
    return None if known is None else "_".join(known.split())


def parse_clinvar(lines: Iterable[str]) -> ClinvarSummary:
    """Detect the format and count valid and invalid rows, one line at a time (used on upload)."""
    column_format, columns, rows = _read_header(lines)
    positions = _positions(columns)

    entry_count = 0
    invalid_count = 0
    for fields in _data_rows(rows):
        if _is_valid_entry(fields, len(columns), positions):
            entry_count += 1
        else:
            invalid_count += 1

    return ClinvarSummary(column_format, entry_count, invalid_count)


def iter_clinvar_entries(text: str, assembly: Assembly) -> Iterator[ClinvarEntry]:
    """Yield the valid rows of one assembly that carry a VCF position and VCF alleles.

    Rows of the other assembly, or without a usable position or alleles, are skipped.
    A full-format file without the PositionVCF / allele columns yields nothing.
    """
    column_format, columns, rows = _read_header(text.splitlines())
    position_column = POSITION_COLUMN[column_format]
    if not {position_column, REF_COLUMN, ALT_COLUMN} <= set(columns):
        return

    positions = _positions(columns)
    for fields in _data_rows(rows):
        if not _is_valid_entry(fields, len(columns), positions):
            continue
        row = dict(zip(columns, fields, strict=True))
        entry = _to_entry(row, position_column, assembly)
        if entry is not None:
            yield entry


# --- helpers shared by parse_clinvar and iter_clinvar_entries -------------------------------


def _read_header(lines: Iterable[str]) -> tuple[str, list[str], Iterator[str]]:
    """Return the format, the column names and the lines that follow the header."""
    rows = iter(lines)
    header = next(rows, "")
    if not header.strip():
        raise ClinvarParseError("Line 1: file is empty or has no header")
    # The NCBI file starts its header with "#AlleleID"; the simplified one does not.
    columns = header.lstrip("#").split("\t")
    return _detect_format(columns), columns, rows


def _data_rows(lines: Iterable[str]) -> Iterator[list[str]]:
    """The fields of every non-blank line after the header."""
    for line in lines:
        if line.strip():
            yield line.split("\t")


def _positions(columns: list[str]) -> dict[str, int]:
    """Column index of each entry column, looked up once per file instead of once per row."""
    return {name: columns.index(name) for name in ENTRY_COLUMNS}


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


def _known(value: str) -> str | None:
    value = value.strip()
    return None if value.lower() in MISSING_VALUES else value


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


def _to_entry(row: dict[str, str], position_column: str, assembly: Assembly) -> ClinvarEntry | None:
    pos = row[position_column].strip()
    ref = row[REF_COLUMN].strip()
    alt = row[ALT_COLUMN].strip()
    usable = (
        row.get("Assembly", "").strip() == assembly
        and _is_positive_int(pos)
        and ALLELE_PATTERN.fullmatch(ref) is not None
        and ALLELE_PATTERN.fullmatch(alt) is not None
    )
    if not usable:
        return None
    return ClinvarEntry(
        chrom=row["Chromosome"].strip(),
        pos=int(pos),
        ref=ref,
        alt=alt,
        gene=_known(row.get("GeneSymbol", "")),
        clinical_significance=normalize_significance(row.get("ClinicalSignificance", "")),
    )
