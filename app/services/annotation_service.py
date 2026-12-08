import logging
import time
import uuid
from typing import BinaryIO

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AnnotationFileNotFoundError, InvalidFileError, ProjectNotFoundError
from app.models.annotation import AnnotationFile
from app.parsers.clinvar_parser import has_valid_extension, parse_clinvar
from app.parsers.common import ParseError, iter_text_lines
from app.repositories import annotation_repository, project_repository
from app.storage.file_storage import FileStorage

logger = logging.getLogger(__name__)


async def _require_project(session: AsyncSession, project_id: int) -> None:
    if not await project_repository.project_exists(session, project_id):
        raise ProjectNotFoundError(project_id)


def delete_stored_files(storage: FileStorage, keys: list[str]) -> None:
    """Remove files from storage. A failure is logged, it does not undo the database change."""
    for key in keys:
        try:
            storage.delete(key)
        except OSError:
            logger.error("Could not delete stored file key=%s", key, exc_info=True)


async def upload_annotation(
    session: AsyncSession,
    storage: FileStorage,
    project_id: int,
    filename: str,
    source: BinaryIO,
) -> AnnotationFile:
    started = time.perf_counter()
    await _require_project(session, project_id)

    if not has_valid_extension(filename):
        logger.warning(
            "Rejected annotation upload %r for project id=%d: wrong extension",
            filename,
            project_id,
        )
        raise InvalidFileError("File must have a .txt or .tsv extension (optionally .gz)")

    try:
        summary = parse_clinvar(iter_text_lines(filename, source))
    except ParseError as exc:
        logger.warning(
            "Rejected annotation upload %r for project id=%d: %s", filename, project_id, exc
        )
        raise InvalidFileError(str(exc)) from exc

    # The storage key is built by the server, never from the client's file name.
    suffix = ".gz" if filename.lower().endswith(".gz") else ""
    storage_key = f"annotations/{uuid.uuid4().hex}.tsv{suffix}"

    annotation_file = AnnotationFile(
        project_id=project_id,
        filename=filename[:255],
        storage_key=storage_key,
        column_format=summary.column_format,
        entry_count=summary.entry_count,
        invalid_count=summary.invalid_count,
    )
    # Parsing read the upload to the end, so rewind it before copying it to storage.
    source.seek(0)
    try:
        storage.save(storage_key, source)
        await annotation_repository.add_annotation_file(session, annotation_file)
        await session.commit()
    except Exception:
        # The row was not saved (or the copy failed), so no stored file may stay behind.
        delete_stored_files(storage, [storage_key])
        raise
    await session.refresh(annotation_file)

    logger.info(
        "Uploaded annotation file id=%d %r to project id=%d (%s format, %d valid, %d invalid) "
        "in %.1f ms",
        annotation_file.id,
        filename,
        project_id,
        summary.column_format,
        summary.entry_count,
        summary.invalid_count,
        (time.perf_counter() - started) * 1000,
    )
    return annotation_file


async def list_annotation_files(
    session: AsyncSession, project_id: int, limit: int, offset: int
) -> list[AnnotationFile]:
    await _require_project(session, project_id)
    return await annotation_repository.list_annotation_files(
        session, project_id, limit=limit, offset=offset
    )


async def delete_annotation_file(
    session: AsyncSession, storage: FileStorage, project_id: int, annotation_id: int
) -> None:
    await _require_project(session, project_id)
    storage_key = await annotation_repository.delete_annotation_file(
        session, project_id, annotation_id
    )
    if storage_key is None:
        raise AnnotationFileNotFoundError(annotation_id)

    await session.commit()
    # Remove the file only after the commit, so a failed commit never loses a file.
    delete_stored_files(storage, [storage_key])
    logger.info("Deleted annotation file id=%d from project id=%d", annotation_id, project_id)
