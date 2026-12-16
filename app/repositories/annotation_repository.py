from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.annotation import AnnotationFile


async def add_annotation_file(session: AsyncSession, annotation_file: AnnotationFile) -> None:
    session.add(annotation_file)
    await session.flush()


async def list_annotation_files(
    session: AsyncSession, project_id: int, limit: int | None = None, offset: int = 0
) -> list[AnnotationFile]:
    """A page of the project's annotation files. Without a limit, every file is returned."""
    stmt = (
        select(AnnotationFile)
        .where(AnnotationFile.project_id == project_id)
        .order_by(AnnotationFile.id)
        .offset(offset)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_storage_keys(session: AsyncSession, project_id: int) -> list[str]:
    stmt = select(AnnotationFile.storage_key).where(AnnotationFile.project_id == project_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def delete_annotation_file(
    session: AsyncSession, project_id: int, annotation_id: int
) -> str | None:
    """Delete in a single statement. Returns the storage key of the removed file, if any."""
    stmt = (
        delete(AnnotationFile)
        .where(AnnotationFile.id == annotation_id, AnnotationFile.project_id == project_id)
        .returning(AnnotationFile.storage_key)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()
