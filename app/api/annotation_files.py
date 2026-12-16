from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.pagination import DEFAULT_PAGE_SIZE, Limit, Offset
from app.api.uploads import get_max_upload_bytes, spooled_upload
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
    max_bytes: Annotated[int, Depends(get_max_upload_bytes)],
) -> AnnotationFile:
    """Upload a ClinVar .txt or .tsv file (optionally .gz).

    The same file can be uploaded more than once. Each upload is stored as its own file.
    Returns 413 when the file is larger than the upload limit (`MAX_UPLOAD_BYTES`).
    """
    async with spooled_upload(file, max_bytes) as source:
        return await annotation_service.upload_annotation(
            session, storage, project_id, file.filename or "", source
        )


@router.get("/", response_model=list[AnnotationFileRead])
async def list_annotation_files(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Limit = DEFAULT_PAGE_SIZE,
    offset: Offset = 0,
) -> list[AnnotationFile]:
    return await annotation_service.list_annotation_files(
        session, project_id, limit=limit, offset=offset
    )


@router.delete("/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_annotation_file(
    project_id: int,
    annotation_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> None:
    await annotation_service.delete_annotation_file(session, storage, project_id, annotation_id)
