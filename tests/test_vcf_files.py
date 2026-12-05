import gzip

from httpx import AsyncClient

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
VALID_VCF = (
    HEADER
    + "chr1\t100\trs1\tA\tG\t50\tPASS\tAF=0.25;DP=10\n"
    + "chr2\t200\t.\tC\tT,A\t.\t.\tAF=0.1,0.2;DB\n"
)
BAD_AF_VCF = HEADER + "chr1\t1\t.\tA\tG,T\t.\t.\tAF=0.5\n"


async def create_project(client: AsyncClient, name: str = "VCF project") -> int:
    response = await client.post("/projects/", json={"name": name})
    return response.json()["id"]


async def upload(client: AsyncClient, project_id: int, filename: str, content: bytes):
    files = {"file": (filename, content)}
    return await client.post(f"/projects/{project_id}/vcf/", files=files)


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


async def test_upload_rejects_af_count_mismatch(client: AsyncClient):
    project_id = await create_project(client)

    response = await upload(client, project_id, "bad_af.vcf", BAD_AF_VCF.encode())

    assert response.status_code == 422
    assert "Line 3" in response.json()["detail"]


async def test_upload_to_unknown_project(client: AsyncClient):
    response = await upload(client, 999, "calls.vcf", VALID_VCF.encode())

    assert response.status_code == 404


async def test_list_vcf_files(client: AsyncClient):
    project_id = await create_project(client)
    await upload(client, project_id, "calls.vcf", VALID_VCF.encode())

    response = await client.get(f"/projects/{project_id}/vcf/")

    assert response.status_code == 200
    assert [item["filename"] for item in response.json()] == ["calls.vcf"]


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


async def test_delete_unknown_vcf_file(client: AsyncClient):
    project_id = await create_project(client)

    response = await client.delete(f"/projects/{project_id}/vcf/999")

    assert response.status_code == 404
