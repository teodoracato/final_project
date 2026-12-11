import logging
from dataclasses import asdict, dataclass

from sqlalchemy import ColumnElement, case, delete, exists, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.models.annotation import Annotation
from app.models.vcf import Variant, VcfFile

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VariantKey:
    """The columns a variant is matched on (plus its id, to store the annotation)."""

    id: int
    chrom: str
    pos: int
    ref: str
    alt: str


@dataclass(frozen=True)
class NewAnnotation:
    """An annotation row to insert."""

    variant_id: int
    annotation_file_id: int
    gene: str | None
    clinical_significance: str | None


@dataclass(frozen=True)
class VariantFilter:
    """Conditions on variants; None means "no condition".

    Not the API schema: the filter endpoint gives one significance, the high-risk report a set.
    Gene and significance must hold on the same annotation.
    """

    min_quality: float | None = None
    max_quality: float | None = None
    min_af: float | None = None
    max_af: float | None = None
    chrom: str | None = None
    gene: str | None = None
    significances: frozenset[str] | None = None


# --- annotate -------------------------------------------------------------------------------


async def lock_vcf_file(session: AsyncSession, vcf_file_id: int) -> None:
    """SELECT ... FOR UPDATE: a second annotate run on the same file waits for the first to end.

    Without it, two runs would both delete, then both insert, and collide on the unique
    constraint. SQLite has no row locks and ignores FOR UPDATE.
    """
    await session.execute(select(VcfFile.id).where(VcfFile.id == vcf_file_id).with_for_update())


async def delete_annotations(session: AsyncSession, vcf_file_id: int) -> int:
    """Delete every annotation of the variants of a VCF file. Returns how many were deleted."""
    variant_ids = select(Variant.id).where(Variant.vcf_file_id == vcf_file_id)
    stmt = delete(Annotation).where(Annotation.variant_id.in_(variant_ids)).returning(Annotation.id)
    result = await session.execute(stmt)
    return len(result.scalars().all())


async def variant_keys(
    session: AsyncSession, vcf_file_id: int, after_id: int, limit: int
) -> list[VariantKey]:
    """Next page of variant keys, ordered by id (keyset pagination: "id > last id seen").

    Reference-only variants (ALT is NULL) are left out: a ClinVar row always has an ALT allele,
    so they can never match.
    """
    stmt = (
        select(Variant.id, Variant.chrom, Variant.pos, Variant.ref, Variant.alt)
        .where(
            Variant.vcf_file_id == vcf_file_id,
            Variant.id > after_id,
            Variant.alt.is_not(None),
        )
        .order_by(Variant.id)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return [VariantKey(*row) for row in result]


async def add_annotations(session: AsyncSession, annotations: list[NewAnnotation]) -> None:
    if annotations:
        await session.execute(insert(Annotation), [asdict(a) for a in annotations])
        logger.debug("Inserted %d annotation row(s)", len(annotations))


# --- variant queries ------------------------------------------------------------------------


def _conditions(vcf_file_id: int, where: VariantFilter) -> list[ColumnElement[bool]]:
    """Turn a VariantFilter into SQL WHERE conditions (they are joined with AND)."""
    conditions = [Variant.vcf_file_id == vcf_file_id]
    if where.min_quality is not None:
        conditions.append(Variant.qual >= where.min_quality)
    if where.max_quality is not None:
        conditions.append(Variant.qual <= where.max_quality)
    if where.min_af is not None:
        conditions.append(Variant.af >= where.min_af)
    if where.max_af is not None:
        conditions.append(Variant.af <= where.max_af)
    if where.chrom is not None:
        conditions.append(Variant.chrom == where.chrom)

    # Gene and significance live in the annotations table. EXISTS keeps one row per variant
    # (a JOIN would repeat a variant once per matching annotation).
    on_annotation = []
    if where.gene is not None:
        on_annotation.append(Annotation.gene == where.gene)
    if where.significances is not None:
        on_annotation.append(Annotation.clinical_significance.in_(where.significances))
    if on_annotation:
        conditions.append(exists().where(Annotation.variant_id == Variant.id, *on_annotation))
    return conditions


async def query_variants(
    session: AsyncSession, vcf_file_id: int, where: VariantFilter, limit: int, offset: int
) -> list[tuple[Variant, list[Annotation]]]:
    """A page of matching variants, each with all of its annotations. Two queries in total."""
    stmt = (
        select(Variant)
        .where(*_conditions(vcf_file_id, where))
        .order_by(Variant.id)
        .limit(limit)
        .offset(offset)
    )
    variants = list((await session.execute(stmt)).scalars().all())

    by_variant: dict[int, list[Annotation]] = {v.id: [] for v in variants}
    if by_variant:
        annotations = await session.execute(
            select(Annotation)
            .where(Annotation.variant_id.in_(by_variant.keys()))
            .order_by(Annotation.id)
        )
        for annotation in annotations.scalars():
            by_variant[annotation.variant_id].append(annotation)

    logger.debug("Variant query returned %d row(s) for VCF file id=%d", len(variants), vcf_file_id)
    return [(v, by_variant[v.id]) for v in variants]


# --- summary --------------------------------------------------------------------------------


async def quality_stats(
    session: AsyncSession, vcf_file_id: int
) -> tuple[int, float | None, float | None, float | None]:
    """count, mean, min, max of QUAL. Aggregates skip NULL: variants without QUAL are left out."""
    stmt = select(
        func.count(Variant.qual),
        func.avg(Variant.qual),
        func.min(Variant.qual),
        func.max(Variant.qual),
    ).where(Variant.vcf_file_id == vcf_file_id)
    count, mean, minimum, maximum = (await session.execute(stmt)).one()
    return count, mean, minimum, maximum


async def median_quality(session: AsyncSession, vcf_file_id: int, count: int) -> float | None:
    """Median of QUAL: sort, skip to the middle, read one value (or two for an even count).

    Works in both PostgreSQL and SQLite. In PostgreSQL alone,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY qual) does the same.
    """
    if count == 0:
        return None
    stmt = (
        select(Variant.qual)
        .where(Variant.vcf_file_id == vcf_file_id, Variant.qual.is_not(None))
        .order_by(Variant.qual)
        .offset((count - 1) // 2)
        .limit(1 if count % 2 else 2)
    )
    middle = [float(q) for q in (await session.execute(stmt)).scalars()]
    return sum(middle) / len(middle)


async def af_histogram(session: AsyncSession, vcf_file_id: int, buckets: int) -> dict[int, int]:
    """Count variants per AF bucket index 0..buckets-1, and -1 for variants without AF.

    Bucket i holds i/buckets <= AF < (i+1)/buckets; the last bucket also holds AF = 1.0.
    """
    af = Variant.af
    bucket = case(
        (af.is_(None), -1),
        *[(af < (i + 1) / buckets, i) for i in range(buckets - 1)],
        else_=buckets - 1,
    )
    stmt = select(bucket, func.count()).where(Variant.vcf_file_id == vcf_file_id).group_by(bucket)
    return {index: total for index, total in await session.execute(stmt)}


async def _count_by(
    session: AsyncSession,
    column: InstrumentedAttribute[str | None],
    vcf_file_id: int,
    limit: int | None,
) -> list[tuple[str, int]]:
    """Distinct variants per value of an annotation column, most first, ties by value."""
    total = func.count(Annotation.variant_id.distinct())
    stmt = (
        select(column, total)
        .join(Variant, Variant.id == Annotation.variant_id)
        .where(Variant.vcf_file_id == vcf_file_id, column.is_not(None))
        .group_by(column)
        .order_by(total.desc(), column)
        .limit(limit)
    )
    return [(str(value), int(n)) for value, n in await session.execute(stmt)]


async def top_genes(session: AsyncSession, vcf_file_id: int, limit: int) -> list[tuple[str, int]]:
    return await _count_by(session, Annotation.gene, vcf_file_id, limit)


async def significance_counts(session: AsyncSession, vcf_file_id: int) -> list[tuple[str, int]]:
    return await _count_by(session, Annotation.clinical_significance, vcf_file_id, None)
