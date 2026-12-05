from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectRead
from app.services import project_service
from app.storage.file_storage import FileStorage, get_file_storage

router = APIRouter(prefix="/projects", tags=["projects"])

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


@router.get("/", response_model=list[ProjectRead])
async def list_projects(
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Project]:
    return await project_service.list_projects(session, limit=limit, offset=offset)


@router.post("/", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def add_project(
    data: ProjectCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Project:
    return await project_service.create_project(session, data)


@router.delete("/{project_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> None:
    await project_service.delete_project(session, storage, project_id)
