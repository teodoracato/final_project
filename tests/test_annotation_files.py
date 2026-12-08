import gzip

import pytest
from httpx import AsyncClient

from app.parsers.clinvar_parser import SIMPLIFIED_COLUMNS, ClinvarParseError, parse_clinvar
from app.storage.file_storage import LocalFileStorage

SIMPLIFIED_HEADER = "\t".join(SIMPLIFIED_COLUMNS)
SIMPLIFIED_FILE = "\n".join(
    [
        SIMPLIFIED_HEADER,
        # valid: numeric AlleleID, chromosome, start <= stop
        "15041\tIndel\tNM_014855.3(AP5Z1):c.80_83del\tAP5Z1\tPathogenic\t"
        "criteria provided, single submitter\tGRCh38\t7\t4781213\t4781216\tGGAT\tG",
        "\t".join(
            ["15042", "snv", "name", "GENE", "Benign", "-", "GRCh38", "1", "100", "100", "A", "G"]
        ),
        # invalid: no coordinates
        "\t".join(
            ["15043", "snv", "name", "GENE", "Benign", "-", "GRCh38", "na", "-1", "-1", "-", "-"]
        ),
        # invalid: a column is missing
        "15044\tsingle nucleotide variant\tname",
    ]
)
# The NCBI file has 32 or more columns and starts its header with "#AlleleID".
FULL_COLUMNS = ["AlleleID", "Type", "Name", "Chromosome", "Start", "Stop"] + [
    f"Extra{i}" for i in range(30)
]
FULL_FILE = "\n".join(
    [
        "#" + "\t".join(FULL_COLUMNS),
        "\t".join(["1", "snv", "name", "X", "5", "5"] + ["x"] * 30),
    ]
)
# 35 columns, so it passes the length check, but it has no Chromosome column.
NO_CHROMOSOME_COLUMNS = ["AlleleID", "Type", "Name", "Start", "Stop"] + [
    f"Extra{i}" for i in range(30)
]
NO_CHROMOSOME_FILE = "\n".join(
    [
        "#" + "\t".join(NO_CHROMOSOME_COLUMNS),
        "\t".join(["1", "snv", "name", "5", "5"] + ["x"] * 30),
    ]
)


async def create_project(client: AsyncClient, name: str = "Annotation project") -> int:
    response = await client.post("/projects/", json={"name": name})
    return response.json()["id"]


async def upload(client: AsyncClient, project_id: int, filename: str, content: bytes):
    files = {"file": (filename, content)}
    return await client.post(f"/projects/{project_id}/annotation/", files=files)


def stored_files(storage: LocalFileStorage) -> list[str]:
    return [p.name for p in storage.base_dir.rglob("*") if p.is_file()]


def test_parser_counts_valid_entries_in_simplified_format():
    summary = parse_clinvar(SIMPLIFIED_FILE.splitlines())

    assert summary.column_format == "simplified"
    assert summary.entry_count == 2
    assert summary.invalid_count == 2


def test_parser_detects_full_format():
    summary = parse_clinvar(FULL_FILE.splitlines())

    assert summary.column_format == "full"
    assert summary.entry_count == 1


def test_parser_rejects_full_header_without_chromosome():
    with pytest.raises(ClinvarParseError, match="Chromosome"):
        parse_clinvar(NO_CHROMOSOME_FILE.splitlines())


async def test_upload_annotation(client: AsyncClient, file_storage: LocalFileStorage):
    project_id = await create_project(client)

    response = await upload(client, project_id, "clinvar.tsv", SIMPLIFIED_FILE.encode())

    assert response.status_code == 201
    data = response.json()
    assert data["filename"] == "clinvar.tsv"
    assert data["column_format"] == "simplified"
    assert data["entry_count"] == 2
    assert data["invalid_count"] == 2
    assert "storage_key" not in data  # the storage location stays on the server
    assert len(stored_files(file_storage)) == 1


async def test_upload_gzipped_full_format(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(
        client, project_id, "variant_summary.txt.gz", gzip.compress(FULL_FILE.encode())
    )

    assert response.status_code == 201
    assert response.json()["column_format"] == "full"


async def test_upload_full_header_without_chromosome_returns_422(
    client: AsyncClient, file_storage: LocalFileStorage
):
    project_id = await create_project(client)

    response = await upload(client, project_id, "variant_summary.txt", NO_CHROMOSOME_FILE.encode())

    assert response.status_code == 422
    assert "Chromosome" in response.json()["detail"]
    assert stored_files(file_storage) == []


async def test_upload_rejects_wrong_extension(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "clinvar.csv", SIMPLIFIED_FILE.encode())

    assert response.status_code == 422


async def test_upload_rejects_unknown_header(client: AsyncClient, file_storage: LocalFileStorage):
    project_id = await create_project(client)

    response = await upload(client, project_id, "clinvar.tsv", b"gene\tscore\nBRCA1\t1\n")

    assert response.status_code == 422
    assert "Line 1" in response.json()["detail"]
    assert stored_files(file_storage) == []  # nothing is stored for a rejected file


async def test_upload_rejects_empty_file(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "clinvar.tsv", b"")

    assert response.status_code == 422


async def test_upload_to_unknown_project(client: AsyncClient):
    response = await upload(client, 999, "clinvar.tsv", SIMPLIFIED_FILE.encode())

    assert response.status_code == 404


async def test_upload_over_size_limit_returns_413(
    client: AsyncClient, file_storage: LocalFileStorage, limit_upload_size
):
    limit_upload_size(len(SIMPLIFIED_FILE.encode()) - 1)
    project_id = await create_project(client)

    response = await upload(client, project_id, "clinvar.tsv", SIMPLIFIED_FILE.encode())

    assert response.status_code == 413
    assert stored_files(file_storage) == []


async def test_list_annotation_files(client: AsyncClient):
    project_id = await create_project(client)
    await upload(client, project_id, "clinvar.tsv", SIMPLIFIED_FILE.encode())

    response = await client.get(f"/projects/{project_id}/annotation/")

    assert response.status_code == 200
    assert [item["filename"] for item in response.json()] == ["clinvar.tsv"]


async def test_list_annotation_files_is_paginated(client: AsyncClient):
    project_id = await create_project(client)
    for name in ["a.tsv", "b.tsv", "c.tsv"]:
        await upload(client, project_id, name, SIMPLIFIED_FILE.encode())

    response = await client.get(f"/projects/{project_id}/annotation/?limit=2&offset=2")

    assert [item["filename"] for item in response.json()] == ["c.tsv"]


async def test_list_annotation_files_unknown_project(client: AsyncClient):
    response = await client.get("/projects/999/annotation/")

    assert response.status_code == 404


async def test_delete_annotation_file(client: AsyncClient, file_storage: LocalFileStorage):
    project_id = await create_project(client)
    created = await upload(client, project_id, "clinvar.tsv", SIMPLIFIED_FILE.encode())
    annotation_id = created.json()["id"]

    response = await client.delete(f"/projects/{project_id}/annotation/{annotation_id}")

    assert response.status_code == 204
    assert stored_files(file_storage) == []
    listing = await client.get(f"/projects/{project_id}/annotation/")
    assert listing.json() == []


async def test_delete_unknown_annotation_file(client: AsyncClient):
    project_id = await create_project(client)

    response = await client.delete(f"/projects/{project_id}/annotation/999")

    assert response.status_code == 404


async def test_deleting_project_removes_stored_files(
    client: AsyncClient, file_storage: LocalFileStorage
):
    project_id = await create_project(client)
    await upload(client, project_id, "clinvar.tsv", SIMPLIFIED_FILE.encode())

    response = await client.delete(f"/projects/{project_id}/")

    assert response.status_code == 204
    assert stored_files(file_storage) == []
