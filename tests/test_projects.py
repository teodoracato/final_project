import logging

import pytest
from httpx import AsyncClient


async def test_health_check(client: AsyncClient):
    response = await client.get("/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_list_projects_empty(client: AsyncClient):
    response = await client.get("/projects/")
    assert response.status_code == 200
    assert response.json() == []


async def test_create_project(client: AsyncClient):
    response = await client.post("/projects/", json={"name": "Test project"})
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Test project"
    assert "id" in data
    assert "created_at" in data


async def test_create_project_invalid(client: AsyncClient):
    response = await client.post("/projects/", json={})
    assert response.status_code == 422


async def test_create_project_rejects_empty_name(client: AsyncClient):
    response = await client.post("/projects/", json={"name": ""})
    assert response.status_code == 422


async def test_create_project_rejects_whitespace_only_name(client: AsyncClient):
    response = await client.post("/projects/", json={"name": "   "})
    assert response.status_code == 422


async def test_create_project_rejects_name_longer_than_255(client: AsyncClient):
    response = await client.post("/projects/", json={"name": "x" * 256})
    assert response.status_code == 422


async def test_create_project_accepts_name_of_exactly_255(client: AsyncClient):
    response = await client.post("/projects/", json={"name": "x" * 255})
    assert response.status_code == 201


async def test_create_project_strips_surrounding_whitespace(client: AsyncClient):
    response = await client.post("/projects/", json={"name": "  Alpha  "})
    assert response.status_code == 201
    assert response.json()["name"] == "Alpha"


async def test_create_duplicate_project_returns_409(client: AsyncClient):
    await client.post("/projects/", json={"name": "Alpha"})
    response = await client.post("/projects/", json={"name": "Alpha"})
    assert response.status_code == 409
    assert "Alpha" in response.json()["detail"]


async def test_duplicate_detected_after_whitespace_is_stripped(client: AsyncClient):
    await client.post("/projects/", json={"name": "Alpha"})
    response = await client.post("/projects/", json={"name": "  Alpha  "})
    assert response.status_code == 409


async def test_list_projects_returns_created_projects_in_id_order(client: AsyncClient):
    for name in ["First", "Second", "Third"]:
        await client.post("/projects/", json={"name": name})

    response = await client.get("/projects/")
    assert response.status_code == 200
    assert [p["name"] for p in response.json()] == ["First", "Second", "Third"]


async def test_list_projects_pagination(client: AsyncClient):
    for i in range(5):
        await client.post("/projects/", json={"name": f"Project {i}"})

    page1 = (await client.get("/projects/", params={"limit": 2, "offset": 0})).json()
    page2 = (await client.get("/projects/", params={"limit": 2, "offset": 2})).json()
    page3 = (await client.get("/projects/", params={"limit": 2, "offset": 4})).json()

    assert [p["name"] for p in page1] == ["Project 0", "Project 1"]
    assert [p["name"] for p in page2] == ["Project 2", "Project 3"]
    assert [p["name"] for p in page3] == ["Project 4"]


async def test_list_projects_uses_default_page_size_of_20(client: AsyncClient):
    for i in range(25):
        await client.post("/projects/", json={"name": f"Project {i:02d}"})

    response = await client.get("/projects/")
    assert len(response.json()) == 20


async def test_list_projects_rejects_limit_above_maximum(client: AsyncClient):
    response = await client.get("/projects/", params={"limit": 101})
    assert response.status_code == 422


async def test_list_projects_rejects_zero_limit(client: AsyncClient):
    response = await client.get("/projects/", params={"limit": 0})
    assert response.status_code == 422


async def test_list_projects_rejects_negative_offset(client: AsyncClient):
    response = await client.get("/projects/", params={"offset": -1})
    assert response.status_code == 422


async def test_delete_project(client: AsyncClient):
    created = await client.post("/projects/", json={"name": "To delete"})
    project_id = created.json()["id"]

    response = await client.delete(f"/projects/{project_id}/")
    assert response.status_code == 204

    response = await client.delete(f"/projects/{project_id}/")
    assert response.status_code == 404
    assert response.json()["detail"] == f"Project {project_id} not found"


async def test_deleted_project_no_longer_listed(client: AsyncClient):
    created = await client.post("/projects/", json={"name": "Gone soon"})
    await client.delete(f"/projects/{created.json()['id']}/")

    response = await client.get("/projects/")
    assert response.json() == []


async def test_deleted_name_can_be_reused(client: AsyncClient):
    created = await client.post("/projects/", json={"name": "Reusable"})
    await client.delete(f"/projects/{created.json()['id']}/")

    response = await client.post("/projects/", json={"name": "Reusable"})
    assert response.status_code == 201


async def test_each_request_is_access_logged(client: AsyncClient, caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="app.access")

    await client.get("/projects/")

    assert any("GET /projects/ -> 200" in r.getMessage() for r in caplog.records)
