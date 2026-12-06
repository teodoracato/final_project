import re
from collections.abc import Iterator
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


def parse_clinvar(text: str) -> ClinvarSummary:
    """Detect the format and count valid and invalid rows (used on upload)."""
    lines, columns, column_format = _read_header(text)

    entry_count = 0
    invalid_count = 0
    for fields in _data_rows(lines):
        if _is_valid_entry(fields, columns):
            entry_count += 1
        else:
            invalid_count += 1

    return ClinvarSummary(column_format, entry_count, invalid_count)


def iter_clinvar_entries(text: str, assembly: Assembly) -> Iterator[ClinvarEntry]:
    """Yield the valid rows of one assembly that carry a VCF position and VCF alleles.

    Rows of the other assembly, or without a usable position or alleles, are skipped.
    A full-format file without the PositionVCF / allele columns yields nothing.
    """
    lines, columns, column_format = _read_header(text)
    position_column = POSITION_COLUMN[column_format]
    if not {position_column, REF_COLUMN, ALT_COLUMN} <= set(columns):
        return

    for fields in _data_rows(lines):
        if not _is_valid_entry(fields, columns):
            continue
        row = dict(zip(columns, fields, strict=True))
        entry = _to_entry(row, position_column, assembly)
        if entry is not None:
            yield entry


# --- helpers shared by parse_clinvar and iter_clinvar_entries -------------------------------


def _read_header(text: str) -> tuple[list[str], list[str], str]:
    lines = text.splitlines()
    if not lines or not lines[0].strip():
        raise ClinvarParseError("Line 1: file is empty or has no header")
    # The NCBI file starts its header with "#AlleleID"; the simplified one does not.
    columns = lines[0].lstrip("#").split("\t")
    return lines, columns, _detect_format(columns)


def _data_rows(lines: list[str]) -> Iterator[list[str]]:
    """The fields of every non-blank line after the header."""
    for line in lines[1:]:
        if line.strip():
            yield line.split("\t")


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


def _known(value: str) -> str | None:
    value = value.strip()
    return None if value.lower() in MISSING_VALUES else value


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
