import gzip

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vcf import Variant

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
VALID_VCF = (
    HEADER
    + "chr1\t100\trs1\tA\tG\t50\tPASS\tAF=0.25;DP=10\n"
    + "chr2\t200\t.\tC\tT,A\t.\t.\tAF=0.1,0.2;DB\n"
)
BAD_AF_VCF = HEADER + "chr1\t1\t.\tA\tG,T\t.\t.\tAF=0.5\n"
REFERENCE_ONLY_VCF = HEADER + "chr3\t300\t.\tG\t.\t.\t.\t.\n"
# The third line has a bad position, so the file must be rejected after the first line was read.
BAD_POSITION_VCF = HEADER + "chr1\t1\t.\tA\tG\t.\t.\t.\nchr1\tnot_a_number\t.\tA\tG\t.\t.\t.\n"


async def create_project(client: AsyncClient, name: str = "VCF project") -> int:
    response = await client.post("/projects/", json={"name": name})
    return response.json()["id"]


async def upload(client: AsyncClient, project_id: int, filename: str, content: bytes):
    files = {"file": (filename, content)}
    return await client.post(f"/projects/{project_id}/vcf/", files=files)


async def count_variants(session: AsyncSession, vcf_id: int) -> int:
    stmt = select(func.count()).select_from(Variant).where(Variant.vcf_file_id == vcf_id)
    return await session.scalar(stmt)


async def test_upload_vcf(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    assert response.status_code == 201
    data = response.json()
    assert data["filename"] == "calls.vcf"
    assert data["project_id"] == project_id
    assert data["variant_count"] == 3  # the multi-allelic line becomes two rows


async def test_upload_gzipped_vcf(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "calls.vcf.gz", gzip.compress(VALID_VCF.encode()))

    assert response.status_code == 201
    assert response.json()["variant_count"] == 3


async def test_upload_rejects_wrong_extension(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "calls.txt", VALID_VCF.encode())

    assert response.status_code == 422


async def test_upload_rejects_fake_gzip(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "fake.vcf.gz", VALID_VCF.encode())

    assert response.status_code == 422


async def test_upload_rejects_corrupt_gzip_body(client: AsyncClient):
    project_id = await create_project(client)
    corrupt = bytearray(gzip.compress(VALID_VCF.encode() * 200))
    for index in range(12, len(corrupt) - 8, 7):
        corrupt[index] ^= 0xFF

    response = await upload(client, project_id, "corrupt.vcf.gz", bytes(corrupt))

    assert response.status_code == 422


async def test_upload_rejects_af_count_mismatch(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "bad_af.vcf", BAD_AF_VCF.encode())

    assert response.status_code == 422
    assert "Line 3" in response.json()["detail"]


async def test_failed_upload_stores_nothing(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "broken.vcf", BAD_POSITION_VCF.encode())

    assert response.status_code == 422
    assert "Line 4" in response.json()["detail"]
    listing = await client.get(f"/projects/{project_id}/vcf/")
    assert listing.json() == []  # the file row written before the error is rolled back


async def test_upload_stores_alt_dot_as_null(client: AsyncClient):
    project_id = await create_project(client)
    created = await upload(client, project_id, "ref_only.vcf", REFERENCE_ONLY_VCF.encode())

    response = await client.get(f"/projects/{project_id}/vcf/{created.json()['id']}")

    variant = response.json()["variants"][0]
    assert variant["alt"] is None
    assert variant["ref"] == "G"
    assert variant["variant_id"] is None
    assert variant["qual"] is None


async def test_upload_same_file_twice_creates_two_records(client: AsyncClient):
    project_id = await create_project(client)

    first = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())
    second = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]
    listing = await client.get(f"/projects/{project_id}/vcf/")
    assert len(listing.json()) == 2


async def test_upload_to_unknown_project(client: AsyncClient):
    response = await upload(client, 999, "calls.vcf", VALID_VCF.encode())

    assert response.status_code == 404


async def test_upload_over_size_limit_returns_413(client: AsyncClient, limit_upload_size):
    limit_upload_size(len(VALID_VCF.encode()) - 1)
    project_id = await create_project(client)

    response = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    assert response.status_code == 413
    listing = await client.get(f"/projects/{project_id}/vcf/")
    assert listing.json() == []


async def test_upload_at_size_limit_is_accepted(client: AsyncClient, limit_upload_size):
    limit_upload_size(len(VALID_VCF.encode()))
    project_id = await create_project(client)

    response = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    assert response.status_code == 201


async def test_list_vcf_files(client: AsyncClient):
    project_id = await create_project(client)
    await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    response = await client.get(f"/projects/{project_id}/vcf/")

    assert response.status_code == 200
    assert [item["filename"] for item in response.json()] == ["calls.vcf"]


async def test_list_vcf_files_is_paginated(client: AsyncClient):
    project_id = await create_project(client)
    for name in ["a.vcf", "b.vcf", "c.vcf"]:
        await upload(client, project_id, name, VALID_VCF.encode())

    response = await client.get(f"/projects/{project_id}/vcf/?limit=2&offset=1")

    assert [item["filename"] for item in response.json()] == ["b.vcf", "c.vcf"]


async def test_list_vcf_files_rejects_out_of_range_limit(client: AsyncClient):
    project_id = await create_project(client)

    assert (await client.get(f"/projects/{project_id}/vcf/?limit=0")).status_code == 422
    assert (await client.get(f"/projects/{project_id}/vcf/?limit=1001")).status_code == 422


async def test_list_vcf_files_unknown_project(client: AsyncClient):
    response = await client.get("/projects/999/vcf/")

    assert response.status_code == 404


async def test_get_vcf_file_with_variants(client: AsyncClient):
    project_id = await create_project(client)
    created = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())
    vcf_id = created.json()["id"]

    response = await client.get(f"/projects/{project_id}/vcf/{vcf_id}")

    assert response.status_code == 200
    variants = response.json()["variants"]
    assert [(v["alt"], v["af"]) for v in variants] == [("G", 0.25), ("T", 0.1), ("A", 0.2)]
    assert variants[0]["variant_id"] == "rs1"
    assert variants[1]["variant_id"] is None


async def test_get_vcf_file_paginates_variants(client: AsyncClient):
    project_id = await create_project(client)
    created = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())
    vcf_id = created.json()["id"]

    response = await client.get(f"/projects/{project_id}/vcf/{vcf_id}?limit=1&offset=1")

    assert [v["alt"] for v in response.json()["variants"]] == ["T"]


async def test_get_unknown_vcf_file(client: AsyncClient):
    project_id = await create_project(client)

    response = await client.get(f"/projects/{project_id}/vcf/999")

    assert response.status_code == 404


async def test_delete_vcf_file(client: AsyncClient):
    project_id = await create_project(client)
    created = await upload(client, project_id, "calls.vcf", VALID_VCF.encode())
    vcf_id = created.json()["id"]

    response = await client.delete(f"/projects/{project_id}/vcf/{vcf_id}")
    assert response.status_code == 204

    response = await client.get(f"/projects/{project_id}/vcf/{vcf_id}")
    assert response.status_code == 404


async def test_delete_vcf_file_removes_its_variants_only(
    client: AsyncClient, session: AsyncSession
):
    project_id = await create_project(client)
    deleted_id = (await upload(client, project_id, "a.vcf", VALID_VCF.encode())).json()["id"]
    kept_id = (await upload(client, project_id, "b.vcf", VALID_VCF.encode())).json()["id"]

    response = await client.delete(f"/projects/{project_id}/vcf/{deleted_id}")

    assert response.status_code == 204
    assert await count_variants(session, deleted_id) == 0
    assert await count_variants(session, kept_id) == 3


async def test_deleting_project_removes_its_variants(client: AsyncClient, session: AsyncSession):
    project_id = await create_project(client)
    vcf_id = (await upload(client, project_id, "calls.vcf", VALID_VCF.encode())).json()["id"]

    response = await client.delete(f"/projects/{project_id}/")

    assert response.status_code == 204
    assert await count_variants(session, vcf_id) == 0


async def test_delete_unknown_vcf_file(client: AsyncClient):
    project_id = await create_project(client)

    response = await client.delete(f"/projects/{project_id}/vcf/999")

    assert response.status_code == 404
