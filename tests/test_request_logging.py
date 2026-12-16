import logging

from httpx import AsyncClient

from app.core.logging_config import RequestIdFilter, request_id_var

VCF_CONTENT = (
    b"##fileformat=VCFv4.2\n"
    b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
    b"chr1\t1\t.\tA\tG\t.\t.\t.\n"
)


async def test_response_echoes_a_valid_request_id(client: AsyncClient):
    response = await client.get("/", headers={"X-Request-ID": "abc-123.DEF_9"})

    assert response.headers["X-Request-ID"] == "abc-123.DEF_9"


async def test_response_gets_a_generated_request_id_when_none_is_sent(client: AsyncClient):
    response = await client.get("/")

    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32
    assert all(char in "0123456789abcdef" for char in request_id)


async def test_unsafe_request_id_is_replaced(client: AsyncClient):
    # Spaces and line breaks could forge log lines, so the client's value is not kept.
    response = await client.get("/", headers={"X-Request-ID": "bad id\nINFO fake line"})

    assert response.headers["X-Request-ID"] != "bad id\nINFO fake line"
    assert len(response.headers["X-Request-ID"]) == 32


async def test_too_long_request_id_is_replaced(client: AsyncClient):
    response = await client.get("/", headers={"X-Request-ID": "a" * 65})

    assert len(response.headers["X-Request-ID"]) == 32


def test_request_id_filter_adds_the_current_request_id():
    token = request_id_var.set("req-42")
    try:
        record = logging.LogRecord("app", logging.INFO, __file__, 1, "message", None, None)
        RequestIdFilter().filter(record)
    finally:
        request_id_var.reset(token)

    assert record.request_id == "req-42"


def test_request_id_filter_uses_placeholder_outside_a_request():
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "message", None, None)

    RequestIdFilter().filter(record)

    assert record.request_id == "-"


async def test_upload_log_has_file_name_and_duration(client: AsyncClient, caplog):
    caplog.set_level(logging.INFO, logger="app.services.vcf_service")
    created = await client.post("/projects/", json={"name": "logged project"})
    project_id = created.json()["id"]

    await client.post(f"/projects/{project_id}/vcf/", files={"file": ("calls.vcf", VCF_CONTENT)})

    messages = [r.getMessage() for r in caplog.records if "Uploaded VCF file" in r.getMessage()]
    assert len(messages) == 1
    assert "'calls.vcf'" in messages[0]
    assert " ms" in messages[0]
