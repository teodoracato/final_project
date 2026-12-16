from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.parsers.clinvar_parser import Assembly, normalize_significance
from app.schemas.vcf import VariantRead

# --- query parameters -----------------------------------------------------------------------


class VariantFilterParams(BaseModel):
    """Filters of GET /analysis/{vcf_id}/variants. All optional; bounds are inclusive."""

    model_config = ConfigDict(str_strip_whitespace=True)

    min_quality: float | None = None
    max_quality: float | None = None
    min_af: float | None = Field(default=None, ge=0, le=1)
    max_af: float | None = Field(default=None, ge=0, le=1)
    chrom: str | None = Field(default=None, min_length=1, max_length=50)
    gene: str | None = Field(default=None, min_length=1, max_length=100)
    significance: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("significance")
    @classmethod
    def _normalize_significance(cls, value: str | None) -> str | None:
        """Accept "Likely pathogenic" as well as "Likely_pathogenic"; reject "na" and "-"."""
        if value is None:
            return None
        normalized = normalize_significance(value)
        if normalized is None:
            raise ValueError("significance must name a clinical significance")
        return normalized

    @model_validator(mode="after")
    def _check_ranges(self) -> Self:
        """A minimum above its maximum can never match, so it is a client error (422)."""
        for low, high, name in (
            (self.min_quality, self.max_quality, "quality"),
            (self.min_af, self.max_af, "af"),
        ):
            if low is not None and high is not None and low > high:
                raise ValueError(f"min_{name} must not be greater than max_{name}")
        return self


class HighRiskParams(BaseModel):
    """Thresholds of GET /analysis/{vcf_id}/high-risk-variants (defaults from the task)."""

    min_qual: float = 100
    min_af: float = Field(default=0.1, ge=0, le=1)


# --- responses ------------------------------------------------------------------------------


class AnnotationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    annotation_file_id: int
    gene: str | None
    clinical_significance: str | None


class AnnotatedVariantRead(VariantRead):
    """A variant with every annotation it has (an empty list when ClinVar does not know it)."""

    annotations: list[AnnotationRead]


class AnnotationRunRead(BaseModel):
    """Result of POST /analysis/{vcf_id}/annotate."""

    vcf_file_id: int
    assembly: Assembly
    annotation_files: int  # how many annotation files of the project were applied
    entries: int  # how many usable ClinVar rows they gave
    annotations: int  # how many annotation rows were stored
    annotated_variants: int  # how many distinct variants got at least one annotation


class QualityStats(BaseModel):
    """Statistics over the variants that have a QUAL value."""

    count: int
    mean: float | None
    median: float | None
    min: float | None
    max: float | None


class AfBucket(BaseModel):
    """Variants with lower <= AF < upper; the last bucket also holds AF = 1.0."""

    lower: float
    upper: float
    count: int


class AfDistribution(BaseModel):
    buckets: list[AfBucket]
    missing: int  # variants without AF


class GeneCount(BaseModel):
    gene: str
    variant_count: int


class SignificanceCount(BaseModel):
    clinical_significance: str
    variant_count: int


class VcfSummaryRead(BaseModel):
    vcf_file_id: int
    total_variants: int
    quality: QualityStats
    allele_frequency: AfDistribution
    top_genes: list[GeneCount]
    clinical_significance: list[SignificanceCount]
