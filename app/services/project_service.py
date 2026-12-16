import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ProjectNameTakenError, ProjectNotFoundError
from app.models.project import Project
from app.repositories import annotation_repository, project_repository, vcf_repository
from app.schemas.project import ProjectCreate
from app.storage.file_storage import FileStorage, delete_stored_files

logger = logging.getLogger(__name__)


async def list_projects(session: AsyncSession, limit: int, offset: int) -> list[Project]:
    projects = await project_repository.list_projects(session, limit=limit, offset=offset)
    logger.debug("Listed %d project(s) limit=%d offset=%d", len(projects), limit, offset)
    return projects


async def create_project(session: AsyncSession, data: ProjectCreate) -> Project:
    if await project_repository.get_project_by_name(session, data.name) is not None:
        logger.warning("Rejected duplicate project name %r", data.name)
        raise ProjectNameTakenError(data.name)

    try:
        project = await project_repository.add_project(session, data.name)
        await session.commit()
    except IntegrityError as exc:
        # Another request inserted the same name between our check and our insert.
        await session.rollback()
        logger.warning("Rejected duplicate project name %r (race on insert)", data.name)
        raise ProjectNameTakenError(data.name) from exc

    await session.refresh(project)
    logger.info("Created project id=%d name=%r", project.id, project.name)
    return project


async def delete_project(session: AsyncSession, storage: FileStorage, project_id: int) -> None:
    # Collect the keys before the delete: once the rows are gone, the keys are gone too.
    storage_keys = await annotation_repository.list_storage_keys(session, project_id)
    storage_keys += await vcf_repository.list_storage_keys(session, project_id)
    deleted = await project_repository.delete_project(session, project_id)
    if not deleted:
        logger.info("Delete skipped, project id=%d does not exist", project_id)
        raise ProjectNotFoundError(project_id)

    await session.commit()
    delete_stored_files(storage, storage_keys)
    logger.info("Deleted project id=%d", project_id)
