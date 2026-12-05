from typing import Annotated

from fastapi import APIRouter, Depends, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.models.vcf import VcfFile
from app.schemas.vcf import VariantRead, VcfFileDetail, VcfFileRead
from app.services import vcf_service

router = APIRouter(prefix="/projects/{project_id}/vcf", tags=["vcf"])

DEFAULT_VARIANT_PAGE_SIZE = 100
MAX_VARIANT_PAGE_SIZE = 1000


@router.post("/", response_model=VcfFileRead, status_code=status.HTTP_201_CREATED)
async def upload_vcf(
    project_id: int,
    file: UploadFile,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> VcfFile:
    content = await file.read()
    return await vcf_service.upload_vcf(session, project_id, file.filename or "", content)


@router.get("/", response_model=list[VcfFileRead])
async def list_vcf_files(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[VcfFile]:
    return await vcf_service.list_vcf_files(session, project_id)


@router.get("/{vcf_id}", response_model=VcfFileDetail)
async def get_vcf_file(
    project_id: int,
    vcf_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=MAX_VARIANT_PAGE_SIZE)] = DEFAULT_VARIANT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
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
) -> None:
    await vcf_service.delete_vcf_file(session, project_id, vcf_id)
