"""The original VCF file is kept in file storage next to the parsed variants."""

import gzip
from pathlib import Path
from typing import BinaryIO

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import app
from app.repositories import project_repository, vcf_repository
from app.storage.file_storage import LocalFileStorage, get_file_storage

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
VALID_VCF = HEADER + "chr1\t100\trs1\tA\tG\t50\tPASS\tAF=0.25\n"
BAD_POSITION_VCF = HEADER + "chr1\tnot_a_number\t.\tA\tG\t.\t.\t.\n"


async def create_project(client: AsyncClient, name: str = "Storage project") -> int:
    response = await client.post("/projects/", json={"name": name})
    return response.json()["id"]


async def upload(client: AsyncClient, project_id: int, filename: str, content: bytes):
    files = {"file": (filename, content)}
    return await client.post(f"/projects/{project_id}/vcf/", files=files)


def stored_files(storage: LocalFileStorage) -> list[Path]:
    """Every file currently in the test storage folder."""
    return [path for path in storage.base_dir.rglob("*") if path.is_file()]


async def test_upload_keeps_original_file(client: AsyncClient, file_storage: LocalFileStorage):
    project_id = await create_project(client)

    response = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    assert response.status_code == 201
    [stored] = stored_files(file_storage)
    assert stored.parent.name == "vcf"
    assert stored.name.endswith(".vcf")
    assert stored.read_bytes() == VALID_VCF.encode()


async def test_upload_keeps_gzipped_file_as_uploaded(
    client: AsyncClient, file_storage: LocalFileStorage
):
    project_id = await create_project(client)
    compressed = gzip.compress(VALID_VCF.encode())

    response = await upload(client, project_id, "calls.vcf.gz", compressed)

    assert response.status_code == 201
    [stored] = stored_files(file_storage)
    assert stored.name.endswith(".vcf.gz")
    assert stored.read_bytes() == compressed  # stored as uploaded, not unpacked


async def test_rejected_upload_stores_no_file(client: AsyncClient, file_storage: LocalFileStorage):
    project_id = await create_project(client)

    response = await upload(client, project_id, "broken.vcf", BAD_POSITION_VCF.encode())

    assert response.status_code == 422
    assert stored_files(file_storage) == []


class FailingStorage:
    """A storage whose save always fails, like S3 being unreachable."""

    def save(self, key: str, source: BinaryIO) -> None:
        raise OSError("storage is down")

    def read(self, key: str) -> bytes:
        raise FileNotFoundError(key)

    def delete(self, key: str) -> None:
        pass


async def test_failed_save_stores_no_rows(client: AsyncClient):
    project_id = await create_project(client)
    app.dependency_overrides[get_file_storage] = FailingStorage

    with pytest.raises(OSError):
        await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    listing = await client.get(f"/projects/{project_id}/vcf/")
    assert listing.json() == []  # the file row and its variants were not committed


async def test_delete_vcf_file_removes_stored_file(
    client: AsyncClient, file_storage: LocalFileStorage
):
    project_id = await create_project(client)
    vcf_id = (await upload(client, project_id, "calls.vcf", VALID_VCF.encode())).json()["id"]

    response = await client.delete(f"/projects/{project_id}/vcf/{vcf_id}")

    assert response.status_code == 204
    assert stored_files(file_storage) == []


async def test_deleting_project_removes_stored_vcf_files(
    client: AsyncClient, file_storage: LocalFileStorage
):
    project_id = await create_project(client)
    await upload(client, project_id, "a.vcf", VALID_VCF.encode())
    await upload(client, project_id, "b.vcf.gz", gzip.compress(VALID_VCF.encode()))

    response = await client.delete(f"/projects/{project_id}/")

    assert response.status_code == 204
    assert stored_files(file_storage) == []


async def test_delete_file_uploaded_before_files_were_kept(session: AsyncSession):
    # Rows from before this change have no storage key: deleting them must still work.
    project = await project_repository.add_project(session, "old project")
    vcf_file = await vcf_repository.add_vcf_file(session, project.id, "old.vcf", "VCFv4.2")
    await session.commit()

    assert await vcf_repository.list_storage_keys(session, project.id) == []
    deleted, storage_key = await vcf_repository.delete_vcf_file(session, project.id, vcf_file.id)

    assert deleted is True
    assert storage_key is None
