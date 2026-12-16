from collections.abc import Iterable

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vcf import Variant, VcfFile


async def add_vcf_file(
    session: AsyncSession,
    project_id: int,
    filename: str,
    file_format: str,
) -> VcfFile:
    """Add the file row and flush it, so its id can be used for the variants.

    variant_count starts at 0 and is set by the service once the variants are inserted.
    """
    vcf_file = VcfFile(
        project_id=project_id,
        filename=filename,
        file_format=file_format,
        variant_count=0,
    )
    session.add(vcf_file)
    await session.flush()
    return vcf_file


async def add_variants(
    session: AsyncSession, vcf_file_id: int, variants: Iterable[dict], batch_size: int
) -> int:
    """Insert variant rows in batches of batch_size. Returns the number inserted.

    Accepts any iterable, so the rows can be produced lazily while the file is parsed.
    """
    total = 0
    batch: list[dict] = []
    for variant in variants:
        batch.append({**variant, "vcf_file_id": vcf_file_id})
        if len(batch) >= batch_size:
            await session.execute(insert(Variant), batch)
            total += len(batch)
            batch = []
    if batch:
        await session.execute(insert(Variant), batch)
        total += len(batch)
    return total


async def list_vcf_files(
    session: AsyncSession, project_id: int, limit: int, offset: int
) -> list[VcfFile]:
    stmt = (
        select(VcfFile)
        .where(VcfFile.project_id == project_id)
        .order_by(VcfFile.id)
        .limit(limit)
        .offset(offset)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_vcf_file(session: AsyncSession, project_id: int, vcf_id: int) -> VcfFile | None:
    stmt = select(VcfFile).where(VcfFile.id == vcf_id, VcfFile.project_id == project_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_vcf_file_by_id(session: AsyncSession, vcf_id: int) -> VcfFile | None:
    """Look a VCF file up by id alone: the /analysis/{vcf_id} paths do not name the project."""
    return await session.get(VcfFile, vcf_id)


async def list_variants(
    session: AsyncSession, vcf_file_id: int, limit: int, offset: int
) -> list[Variant]:
    stmt = (
        select(Variant)
        .where(Variant.vcf_file_id == vcf_file_id)
        .order_by(Variant.id)
        .limit(limit)
        .offset(offset)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def delete_vcf_file(session: AsyncSession, project_id: int, vcf_id: int) -> bool:
    """Delete in a single statement. Its variants go with it (ON DELETE CASCADE)."""
    stmt = (
        delete(VcfFile)
        .where(VcfFile.id == vcf_id, VcfFile.project_id == project_id)
        .returning(VcfFile.id)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None
