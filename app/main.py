import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse

from app.api import analysis, annotation_files, projects, vcf_files
from app.core.config import get_settings
from app.core.exceptions import (
    AnnotationFileNotFoundError,
    InvalidFileError,
    ProjectNameTakenError,
    ProjectNotFoundError,
    VcfFileNotFoundError,
)
from app.core.logging_config import setup_logging
from app.db.session import get_engine

logger = logging.getLogger(__name__)
access_logger = logging.getLogger("app.access")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    setup_logging(get_settings().log_level)
    logger.info("Application started")
    yield
    await get_engine().dispose()
    logger.info("Application stopped")


app = FastAPI(lifespan=lifespan)
app.include_router(projects.router)
app.include_router(vcf_files.router)
app.include_router(annotation_files.router)
app.include_router(analysis.router)


@app.middleware("http")
async def log_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    start = time.perf_counter()
    # If the handler raises, call_next re-raises it. Log the access line in
    # "finally" anyway, so a crashed request still shows up as a 500.
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration_ms = (time.perf_counter() - start) * 1000
        access_logger.info(
            "%s %s -> %d (%.1f ms)", request.method, request.url.path, status_code, duration_ms
        )


@app.exception_handler(ProjectNotFoundError)
async def project_not_found_handler(_: Request, exc: ProjectNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ProjectNameTakenError)
async def project_name_taken_handler(_: Request, exc: ProjectNameTakenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


@app.exception_handler(VcfFileNotFoundError)
async def vcf_file_not_found_handler(_: Request, exc: VcfFileNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(AnnotationFileNotFoundError)
async def annotation_file_not_found_handler(
    _: Request, exc: AnnotationFileNotFoundError
) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(InvalidFileError)
async def invalid_file_handler(_: Request, exc: InvalidFileError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, content={"detail": str(exc)}
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # The full traceback goes to the log only. The client gets a generic body.
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


@app.get("/")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
