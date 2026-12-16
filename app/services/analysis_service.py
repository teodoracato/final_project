import asyncio
import logging
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import VcfFileNotFoundError
from app.models.annotation import Annotation, AnnotationFile
from app.models.vcf import Variant, VcfFile
from app.parsers.clinvar_parser import Assembly, ClinvarEntry, iter_clinvar_entries
from app.parsers.common import decode_content
from app.repositories import analysis_repository, annotation_repository, vcf_repository
from app.repositories.analysis_repository import NewAnnotation, VariantFilter, VariantKey
from app.schemas.analysis import (
    AfBucket,
    AfDistribution,
    AnnotatedVariantRead,
    AnnotationRead,
    AnnotationRunRead,
    GeneCount,
    HighRiskParams,
    QualityStats,
    SignificanceCount,
    VariantFilterParams,
    VcfSummaryRead,
)
from app.schemas.vcf import VariantRead
from app.storage.file_storage import FileStorage

logger = logging.getLogger(__name__)

KEY_PAGE_SIZE = 5000  # variant keys held in memory at a time while matching
AF_BUCKETS = 10
TOP_GENES = 10
HIGH_RISK_SIGNIFICANCES = frozenset({"Pathogenic", "Likely_pathogenic"})

type MatchKey = tuple[str, int, str, str]


@dataclass(frozen=True)
class Hit:
    """What one annotation file says about one variant key."""

    annotation_file_id: int
    gene: str | None
    clinical_significance: str | None


type Lookup = dict[MatchKey, list[Hit]]


# --- pure functions: the scientific matching rules, no database, easy to unit test ---------


def match_key(chrom: str, pos: int, ref: str, alt: str) -> MatchKey:
    """Key both sides the same way: "chr1" and "1", "chrM" and "MT", any letter case."""
    name = chrom.strip().upper().removeprefix("CHR")
    return ("MT" if name == "M" else name, pos, ref.upper(), alt.upper())


def add_entries(lookup: Lookup, annotation_file_id: int, entries: Iterable[ClinvarEntry]) -> int:
    """Add the entries of one file to the lookup. The first entry of a file wins for a key."""
    added = 0
    for entry in entries:
        hits = lookup.setdefault(match_key(entry.chrom, entry.pos, entry.ref, entry.alt), [])
        if hits and hits[-1].annotation_file_id == annotation_file_id:
            continue  # same file, same variant again: the unique constraint allows one row
        hits.append(Hit(annotation_file_id, entry.gene, entry.clinical_significance))
        added += 1
    return added


def match_variants(keys: Iterable[VariantKey], lookup: Lookup) -> list[NewAnnotation]:
    """One annotation per variant and per annotation file that knows the variant."""
    return [
        NewAnnotation(key.id, hit.annotation_file_id, hit.gene, hit.clinical_significance)
        for key in keys
        for hit in lookup.get(match_key(key.chrom, key.pos, key.ref, key.alt), [])
    ]


def _load_entries(
    storage: FileStorage,
    storage_key: str,
    annotation_file_id: int,
    assembly: Assembly,
    lookup: Lookup,
) -> int:
    """Read one stored annotation file and add its entries. Blocking work: runs in a thread."""
    text = decode_content(storage_key, storage.read(storage_key))
    return add_entries(lookup, annotation_file_id, iter_clinvar_entries(text, assembly))


# --- use cases ------------------------------------------------------------------------------


async def _require_vcf(session: AsyncSession, vcf_id: int) -> VcfFile:
    vcf_file = await vcf_repository.get_vcf_file_by_id(session, vcf_id)
    if vcf_file is None:
        logger.warning("VCF file id=%d not found", vcf_id)
        raise VcfFileNotFoundError(vcf_id)
    return vcf_file


async def _load_clinvar(
    storage: FileStorage, annotation_files: Sequence[AnnotationFile], assembly: Assembly
) -> tuple[Lookup, int]:
    """Read every annotation file into one lookup. Returns the lookup and the entry count.

    Reads files only, never the database, so a missing or broken file cannot touch the
    annotations that are already stored.
    """
    lookup: Lookup = {}
    entries = 0
    for annotation_file in annotation_files:
        added = await asyncio.to_thread(
            _load_entries,
            storage,
            annotation_file.storage_key,
            annotation_file.id,
            assembly,
            lookup,
        )
        if added == 0:
            logger.warning(
                "Annotation file id=%d has no entries for assembly %s", annotation_file.id, assembly
            )
        entries += added
    return lookup, entries


async def _store_matches(
    session: AsyncSession, vcf_id: int, lookup: Lookup
) -> tuple[int, int, int]:
    """Replace the annotations of a VCF file with the matches in the lookup, page by page.

    Returns (deleted, stored, annotated variants). Does not commit: the caller does.
    """
    await analysis_repository.lock_vcf_file(session, vcf_id)
    replaced = await analysis_repository.delete_annotations(session, vcf_id)
    annotations = annotated = after_id = 0
    while keys := await analysis_repository.variant_keys(session, vcf_id, after_id, KEY_PAGE_SIZE):
        rows = match_variants(keys, lookup)
        await analysis_repository.add_annotations(session, rows)
        annotations += len(rows)
        annotated += len({row.variant_id for row in rows})
        after_id = keys[-1].id
    return replaced, annotations, annotated


async def annotate(
    session: AsyncSession, storage: FileStorage, vcf_id: int, assembly: Assembly
) -> AnnotationRunRead:
    """Match every variant of a VCF file against every annotation file of its project.

    A new run replaces the previous run's annotations. Everything happens in one transaction:
    if anything fails, nothing is committed and the old annotations stay.
    """
    start = time.perf_counter()
    vcf_file = await _require_vcf(session, vcf_id)
    annotation_files = await annotation_repository.list_annotation_files(
        session, vcf_file.project_id
    )
    if not annotation_files:
        logger.warning(
            "No annotation files to apply: VCF file id=%d, project id=%d",
            vcf_id,
            vcf_file.project_id,
        )

    lookup, entries = await _load_clinvar(storage, annotation_files, assembly)
    replaced, annotations, annotated = await _store_matches(session, vcf_id, lookup)
    await session.commit()

    logger.info(
        "Annotated VCF file id=%d (assembly=%s, files=%d, entries=%d, annotations=%d, "
        "annotated variants=%d, replaced=%d) in %.1f ms",
        vcf_id,
        assembly,
        len(annotation_files),
        entries,
        annotations,
        annotated,
        replaced,
        (time.perf_counter() - start) * 1000,
    )
    return AnnotationRunRead(
        vcf_file_id=vcf_id,
        assembly=assembly,
        annotation_files=len(annotation_files),
        entries=entries,
        annotations=annotations,
        annotated_variants=annotated,
    )


def _to_read(rows: list[tuple[Variant, list[Annotation]]]) -> list[AnnotatedVariantRead]:
    return [
        AnnotatedVariantRead(
            **VariantRead.model_validate(variant).model_dump(),
            annotations=[AnnotationRead.model_validate(a) for a in annotations],
        )
        for variant, annotations in rows
    ]


async def list_variants(
    session: AsyncSession, vcf_id: int, params: VariantFilterParams, limit: int, offset: int
) -> list[AnnotatedVariantRead]:
    await _require_vcf(session, vcf_id)
    where = VariantFilter(
        min_quality=params.min_quality,
        max_quality=params.max_quality,
        min_af=params.min_af,
        max_af=params.max_af,
        chrom=params.chrom,
        gene=params.gene,
        significances=None if params.significance is None else frozenset({params.significance}),
    )
    rows = await analysis_repository.query_variants(session, vcf_id, where, limit, offset)
    return _to_read(rows)


async def high_risk_variants(
    session: AsyncSession, vcf_id: int, params: HighRiskParams, limit: int, offset: int
) -> list[AnnotatedVariantRead]:
    """Pathogenic / likely pathogenic variants with QUAL >= min_qual and AF >= min_af."""
    await _require_vcf(session, vcf_id)
    where = VariantFilter(
        min_quality=params.min_qual,
        min_af=params.min_af,
        significances=HIGH_RISK_SIGNIFICANCES,
    )
    rows = await analysis_repository.query_variants(session, vcf_id, where, limit, offset)
    return _to_read(rows)


async def summarize(session: AsyncSession, vcf_id: int) -> VcfSummaryRead:
    vcf_file = await _require_vcf(session, vcf_id)

    count, mean, minimum, maximum = await analysis_repository.quality_stats(session, vcf_id)
    median = await analysis_repository.median_quality(session, vcf_id, count)

    histogram = await analysis_repository.af_histogram(session, vcf_id, AF_BUCKETS)
    buckets = [
        AfBucket(lower=i / AF_BUCKETS, upper=(i + 1) / AF_BUCKETS, count=histogram.get(i, 0))
        for i in range(AF_BUCKETS)
    ]

    genes = await analysis_repository.top_genes(session, vcf_id, TOP_GENES)
    significances = await analysis_repository.significance_counts(session, vcf_id)

    return VcfSummaryRead(
        vcf_file_id=vcf_id,
        total_variants=vcf_file.variant_count,
        quality=QualityStats(count=count, mean=mean, median=median, min=minimum, max=maximum),
        allele_frequency=AfDistribution(buckets=buckets, missing=histogram.get(-1, 0)),
        top_genes=[GeneCount(gene=g, variant_count=n) for g, n in genes],
        clinical_significance=[
            SignificanceCount(clinical_significance=s, variant_count=n) for s, n in significances
        ],
    )
