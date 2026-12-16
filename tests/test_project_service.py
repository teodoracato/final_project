import logging

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ProjectNameTakenError, ProjectNotFoundError
from app.repositories import project_repository
from app.schemas.project import ProjectCreate
from app.services import project_service
from app.storage.file_storage import LocalFileStorage


async def test_create_project_returns_saved_project(session: AsyncSession):
    project = await project_service.create_project(session, ProjectCreate(name="Alpha"))

    assert project.id is not None
    assert project.name == "Alpha"
    assert project.created_at is not None


async def test_create_project_rejects_duplicate_name(session: AsyncSession):
    await project_service.create_project(session, ProjectCreate(name="Alpha"))

    with pytest.raises(ProjectNameTakenError) as exc_info:
        await project_service.create_project(session, ProjectCreate(name="Alpha"))
    assert exc_info.value.name == "Alpha"


async def test_create_project_handles_race_on_insert(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """Two requests can pass the duplicate check at the same time.

    The database unique constraint must still stop the second insert, and the
    service must turn that into ProjectNameTakenError rather than a raw
    IntegrityError.
    """
    await project_service.create_project(session, ProjectCreate(name="Alpha"))

    async def pretend_name_is_free(_session, _name):
        return None

    monkeypatch.setattr(project_repository, "get_project_by_name", pretend_name_is_free)

    with pytest.raises(ProjectNameTakenError):
        await project_service.create_project(session, ProjectCreate(name="Alpha"))


async def test_list_projects_applies_limit_and_offset(session: AsyncSession):
    for name in ["A", "B", "C", "D"]:
        await project_service.create_project(session, ProjectCreate(name=name))

    projects = await project_service.list_projects(session, limit=2, offset=1)
    assert [p.name for p in projects] == ["B", "C"]


async def test_delete_project_removes_row(session: AsyncSession, file_storage: LocalFileStorage):
    project = await project_service.create_project(session, ProjectCreate(name="Alpha"))

    await project_service.delete_project(session, file_storage, project.id)

    assert await project_service.list_projects(session, limit=20, offset=0) == []


async def test_delete_missing_project_raises_not_found(
    session: AsyncSession, file_storage: LocalFileStorage
):
    with pytest.raises(ProjectNotFoundError) as exc_info:
        await project_service.delete_project(session, file_storage, 999)
    assert exc_info.value.project_id == 999


async def test_creating_project_is_logged(session: AsyncSession, caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="app")

    await project_service.create_project(session, ProjectCreate(name="Alpha"))

    assert any("Created project" in r.getMessage() for r in caplog.records)


async def test_duplicate_is_logged_as_warning(
    session: AsyncSession, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="app")
    await project_service.create_project(session, ProjectCreate(name="Alpha"))

    with pytest.raises(ProjectNameTakenError):
        await project_service.create_project(session, ProjectCreate(name="Alpha"))

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any("duplicate project name" in r.getMessage() for r in warnings)


async def test_deleting_project_is_logged(
    session: AsyncSession, file_storage: LocalFileStorage, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="app")
    project = await project_service.create_project(session, ProjectCreate(name="Alpha"))

    await project_service.delete_project(session, file_storage, project.id)

    assert any("Deleted project" in r.getMessage() for r in caplog.records)
