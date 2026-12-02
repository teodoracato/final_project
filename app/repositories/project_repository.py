from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project


async def list_projects(session: AsyncSession, limit: int, offset: int) -> list[Project]:
    stmt = select(Project).order_by(Project.id).limit(limit).offset(offset)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_project_by_name(session: AsyncSession, name: str) -> Project | None:
    result = await session.execute(select(Project).where(Project.name == name))
    return result.scalar_one_or_none()


async def add_project(session: AsyncSession, name: str) -> Project:
    project = Project(name=name)
    session.add(project)
    # flush sends the INSERT now so database errors (such as a duplicate name)
    # surface here; committing is the service layer's job.
    await session.flush()
    return project


async def delete_project(session: AsyncSession, project_id: int) -> bool:
    """Delete in a single statement. Returns True if a row was removed."""
    stmt = delete(Project).where(Project.id == project_id).returning(Project.id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def project_exists(session: AsyncSession, project_id: int) -> bool:
    return await session.get(Project, project_id) is not None
