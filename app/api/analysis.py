from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.parsers.clinvar_parser import Assembly
from app.schemas.analysis import (
    AnnotatedVariantRead,
    AnnotationRunRead,
    HighRiskParams,
    VariantFilterParams,
    VcfSummaryRead,
)
from app.services import analysis_service
from app.storage.file_storage import FileStorage, get_file_storage

router = APIRouter(prefix="/analysis/{vcf_id}", tags=["analysis"])

DEFAULT_ANALYSIS_PAGE_SIZE = 50
MAX_ANALYSIS_PAGE_SIZE = 1000

SessionDep = Annotated[AsyncSession, Depends(get_session)]
Limit = Annotated[int, Query(ge=1, le=MAX_ANALYSIS_PAGE_SIZE)]
Offset = Annotated[int, Query(ge=0)]


@router.post("/annotate", response_model=AnnotationRunRead)
async def annotate_vcf_file(
    vcf_id: int,
    session: SessionDep,
    storage: Annotated[FileStorage, Depends(get_file_storage)],
    assembly: Assembly = Assembly.GRCH38,
) -> AnnotationRunRead:
    """Annotate every variant of a VCF file with the ClinVar files of its project."""
    return await analysis_service.annotate(session, storage, vcf_id, assembly)


@router.get("/variants", response_model=list[AnnotatedVariantRead])
async def query_variants(
    vcf_id: int,
    params: Annotated[VariantFilterParams, Query()],
    session: SessionDep,
    limit: Limit = DEFAULT_ANALYSIS_PAGE_SIZE,
    offset: Offset = 0,
) -> list[AnnotatedVariantRead]:
    """A page of the variants that pass every given filter."""
    return await analysis_service.list_variants(session, vcf_id, params, limit, offset)


@router.get("/summary", response_model=VcfSummaryRead)
async def summarize_vcf_file(vcf_id: int, session: SessionDep) -> VcfSummaryRead:
    """Scientific overview of a VCF file."""
    return await analysis_service.summarize(session, vcf_id)


@router.get("/high-risk-variants", response_model=list[AnnotatedVariantRead])
async def high_risk_variants(
    vcf_id: int,
    params: Annotated[HighRiskParams, Query()],
    session: SessionDep,
    limit: Limit = DEFAULT_ANALYSIS_PAGE_SIZE,
    offset: Offset = 0,
) -> list[AnnotatedVariantRead]:
    """Pathogenic and likely pathogenic variants above the quality and AF thresholds."""
    return await analysis_service.high_risk_variants(session, vcf_id, params, limit, offset)
