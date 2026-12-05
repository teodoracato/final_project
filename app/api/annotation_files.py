from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.annotation import AnnotationFile
from app.schemas.annotation import AnnotationFileRead
from app.services import annotation_service
from app.storage.file_storage import FileStorage, get_file_storage

router = APIRouter(prefix="/projects/{project_id}/annotation", tags=["annotation"])


@router.post("/", response_model=AnnotationFileRead, status_code=status.HTTP_201_CREATED)
async def upload_annotation(
    project_id: int,
    file: UploadFile,
    session: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> AnnotationFile:
    content = await file.read()
    return await annotation_service.upload_annotation(
        session, storage, project_id, file.filename or "", content
    )


@router.get("/", response_model=list[AnnotationFileRead])
async def list_annotation_files(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AnnotationFile]:
    return await annotation_service.list_annotation_files(session, project_id)


@router.delete("/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_annotation_file(
    project_id: int,
    annotation_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> None:
    await annotation_service.delete_annotation_file(session, storage, project_id, annotation_id)
