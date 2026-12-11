import logging
import time
from typing import BinaryIO

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import InvalidFileError, ProjectNotFoundError, VcfFileNotFoundError
from app.models.vcf import Variant, VcfFile
from app.parsers.common import ParseError, iter_text_lines
from app.parsers.vcf_parser import has_valid_extension, parse_vcf
from app.repositories import project_repository, vcf_repository

logger = logging.getLogger(__name__)


async def _require_project(session: AsyncSession, project_id: int) -> None:
    if not await project_repository.project_exists(session, project_id):
        raise ProjectNotFoundError(project_id)


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


async def upload_vcf(
    session: AsyncSession, project_id: int, filename: str, source: BinaryIO
) -> VcfFile:
    """Parse a VCF file line by line and store its variants.

    Uploading the same file twice is allowed. Each upload is stored as its own VcfFile
    with its own variants. No duplicate check is made.
    """
    started = time.perf_counter()
    await _require_project(session, project_id)

    if not has_valid_extension(filename):
        logger.warning(
            "Rejected VCF upload %r for project id=%d: wrong extension", filename, project_id
        )
        raise InvalidFileError("File must have a .vcf or .vcf.gz extension")

    try:
        file_format, variants = parse_vcf(iter_text_lines(filename, source))
        vcf_file = await vcf_repository.add_vcf_file(
            session, project_id, filename[:255], file_format
        )
        variant_count = await vcf_repository.add_variants(
            session, vcf_file.id, variants, batch_size=get_settings().variant_batch_size
        )
        vcf_file.variant_count = variant_count
    except ParseError as exc:
        # Drop the file row and any variants already inserted for it.
        await session.rollback()
        logger.warning("Rejected VCF upload %r for project id=%d: %s", filename, project_id, exc)
        raise InvalidFileError(str(exc)) from exc

    await session.commit()
    # reload the row so uploaded_at (set by the database) is filled in
    await session.refresh(vcf_file)

    logger.info(
        "Uploaded VCF file id=%d %r to project id=%d with %d variant(s) in %.1f ms",
        vcf_file.id,
        filename,
        project_id,
        variant_count,
        _elapsed_ms(started),
    )
    return vcf_file


async def list_vcf_files(
    session: AsyncSession, project_id: int, limit: int, offset: int
) -> list[VcfFile]:
    await _require_project(session, project_id)
    return await vcf_repository.list_vcf_files(session, project_id, limit=limit, offset=offset)


async def get_vcf_file(
    session: AsyncSession, project_id: int, vcf_id: int, limit: int, offset: int
) -> tuple[VcfFile, list[Variant]]:
    await _require_project(session, project_id)
    vcf_file = await vcf_repository.get_vcf_file(session, project_id, vcf_id)
    if vcf_file is None:
        raise VcfFileNotFoundError(vcf_id)
    variants = await vcf_repository.list_variants(session, vcf_id, limit=limit, offset=offset)
    return vcf_file, variants


async def delete_vcf_file(session: AsyncSession, project_id: int, vcf_id: int) -> None:
    await _require_project(session, project_id)
    deleted = await vcf_repository.delete_vcf_file(session, project_id, vcf_id)
    if not deleted:
        raise VcfFileNotFoundError(vcf_id)

    await session.commit()
    logger.info("Deleted VCF file id=%d from project id=%d", vcf_id, project_id)
