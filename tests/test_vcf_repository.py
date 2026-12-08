from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vcf import Variant
from app.repositories import project_repository, vcf_repository


def make_variant(pos: int) -> dict:
    return {
        "chrom": "chr1",
        "pos": pos,
        "variant_id": None,
        "ref": "A",
        "alt": "G",
        "qual": None,
        "filter": None,
        "af": None,
    }


async def test_add_variants_inserts_every_row_across_batches(session: AsyncSession, monkeypatch):
    # A batch size of 2 makes 5 rows go out as three statements: 2, 2 and 1.
    monkeypatch.setattr(vcf_repository, "VARIANT_BATCH_SIZE", 2)
    project = await project_repository.add_project(session, "batch project")
    vcf_file = await vcf_repository.add_vcf_file(session, project.id, "a.vcf", "VCFv4.2")

    inserted = await vcf_repository.add_variants(
        session, vcf_file.id, (make_variant(pos) for pos in range(5))
    )
    await session.commit()

    assert inserted == 5
    count = await session.scalar(select(func.count()).select_from(Variant))
    assert count == 5


async def test_add_variants_accepts_an_empty_iterable(session: AsyncSession):
    project = await project_repository.add_project(session, "empty project")
    vcf_file = await vcf_repository.add_vcf_file(session, project.id, "a.vcf", "VCFv4.2")

    inserted = await vcf_repository.add_variants(session, vcf_file.id, iter([]))

    assert inserted == 0
