import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidFileError, ProjectNotFoundError, VcfFileNotFoundError
from app.models.vcf import Variant, VcfFile
from app.parsers.common import ParseError, decode_content
from app.parsers.vcf_parser import has_valid_extension, parse_vcf
from app.repositories import project_repository, vcf_repository

logger = logging.getLogger(__name__)


async def _require_project(session: AsyncSession, project_id: int) -> None:
    if not await project_repository.project_exists(session, project_id):
        raise ProjectNotFoundError(project_id)


async def upload_vcf(
    session: AsyncSession, project_id: int, filename: str, content: bytes
) -> VcfFile:
    await _require_project(session, project_id)

    if not has_valid_extension(filename):
        logger.warning("Rejected VCF upload for project id=%d: wrong extension", project_id)
        raise InvalidFileError("File must have a .vcf or .vcf.gz extension")

    try:
        text = decode_content(filename, content)
        file_format, variants = parse_vcf(text)
    except ParseError as exc:
        logger.warning("Rejected VCF upload for project id=%d: %s", project_id, exc)
        raise InvalidFileError(str(exc)) from exc

    vcf_file = await vcf_repository.add_vcf_file(
        session, project_id, filename[:255], file_format, variants
    )
    await session.commit()
    # reload the row so uploaded_at (set by the database) is filled in
    await session.refresh(vcf_file)

    logger.info(
        "Uploaded VCF file id=%d to project id=%d with %d variant(s)",
        vcf_file.id,
        project_id,
        vcf_file.variant_count,
    )
    return vcf_file


async def list_vcf_files(session: AsyncSession, project_id: int) -> list[VcfFile]:
    await _require_project(session, project_id)
    return await vcf_repository.list_vcf_files(session, project_id)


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
