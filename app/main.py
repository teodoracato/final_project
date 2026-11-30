import logging
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse

from app.api import projects
from app.core.config import get_settings
from app.core.exceptions import ProjectNameTakenError, ProjectNotFoundError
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


@app.middleware("http")
async def log_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    access_logger.info(
        "%s %s -> %d (%.1f ms)", request.method, request.url.path, response.status_code, duration_ms
    )
    return response


@app.exception_handler(ProjectNotFoundError)
async def project_not_found_handler(_: Request, exc: ProjectNotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ProjectNameTakenError)
async def project_name_taken_handler(_: Request, exc: ProjectNameTakenError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


@app.get("/")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
