from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.pagination import DEFAULT_PAGE_SIZE, Limit, Offset
from app.api.uploads import get_max_upload_bytes, spooled_upload
from app.db.session import get_session
from app.models.vcf import VcfFile
from app.schemas.vcf import VariantRead, VcfFileDetail, VcfFileRead
from app.services import vcf_service
from app.storage.file_storage import FileStorage, get_file_storage

router = APIRouter(prefix="/projects/{project_id}/vcf", tags=["vcf"])


@router.post("/", response_model=VcfFileRead, status_code=status.HTTP_201_CREATED)
async def upload_vcf(
    project_id: int,
    file: UploadFile,
    session: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
    max_bytes: Annotated[int, Depends(get_max_upload_bytes)],
) -> VcfFile:
    """Upload a .vcf or .vcf.gz file and store its variants.

    The same file can be uploaded more than once. Each upload becomes a separate VCF file
    record with its own copy of the variants, and no duplicate check is made.

    The original file is also kept in file storage (a local folder or S3).

    Returns 413 when the file is larger than the upload limit (`MAX_UPLOAD_BYTES`).
    """
    async with spooled_upload(file, max_bytes) as source:
        return await vcf_service.upload_vcf(
            session, storage, project_id, file.filename or "", source
        )


@router.get("/", response_model=list[VcfFileRead])
async def list_vcf_files(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Limit = DEFAULT_PAGE_SIZE,
    offset: Offset = 0,
) -> list[VcfFile]:
    return await vcf_service.list_vcf_files(session, project_id, limit=limit, offset=offset)


@router.get("/{vcf_id}", response_model=VcfFileDetail)
async def get_vcf_file(
    project_id: int,
    vcf_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Limit = DEFAULT_PAGE_SIZE,
    offset: Offset = 0,
) -> VcfFileDetail:
    vcf_file, variants = await vcf_service.get_vcf_file(
        session, project_id, vcf_id, limit=limit, offset=offset
    )
    return VcfFileDetail(
        **VcfFileRead.model_validate(vcf_file).model_dump(),
        variants=[VariantRead.model_validate(variant) for variant in variants],
    )


@router.delete("/{vcf_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vcf_file(
    project_id: int,
    vcf_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> None:
    await vcf_service.delete_vcf_file(session, storage, project_id, vcf_id)
