import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette import formparsers

from offcut_api.dxf_import import MAX_DXF_BYTES
from offcut_api.main import app

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "dxf"
ENDPOINT = "/api/parts/import-dxf"
client = TestClient(app)


def upload(name, *, filename=None, units=None):
    path = FIXTURES / f"{name}.dxf"
    fields = {} if units is None else {"units": units}
    return client.post(
        ENDPOINT,
        files={"file": (filename or path.name, path.read_bytes(), "application/octet-stream")},
        data=fields,
    )


def test_dxf_multipart_import_returns_normalized_part():
    response = upload("translated", filename="../outside/part.txt")
    assert response.status_code == 200
    part = response.json()
    assert part["filename"] == "part.txt"
    assert part["outline_mm"] == [[0, 0], [100, 0], [100, 60], [0, 60]]
    assert part["source_origin_mm"] == {"x": -17, "y": 215}
    assert part["translation_mm"] == {"x": 17, "y": -215}
    assert part["bounds_mm"] == {"min": {"x": 0, "y": 0}, "max": {"x": 100, "y": 60}}
    assert part["width_mm"] == pytest.approx(100, abs=1e-8, rel=0)
    assert part["height_mm"] == pytest.approx(60, abs=1e-8, rel=0)
    assert part["area_mm2"] == pytest.approx(6000, abs=1e-8, rel=0)
    assert part["vertex_count"] == 4


def test_retry_unitless_file_with_inches():
    first = upload("unitless")
    assert first.status_code == 422
    assert first.json()["code"] == "missing_units"
    assert first.json()["details"]["allowed_units"] == ["mm", "in"]

    retry = upload("unitless", units="in")
    assert retry.status_code == 200
    part = retry.json()
    assert part["source_units"] == "unitless"
    assert part["resolved_units"] == "in"
    assert part["mm_per_source_unit"] == 25.4
    assert part["width_mm"] == pytest.approx(2540, abs=1e-8, rel=0)


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("malformed", "invalid_dxf"),
        ("binary", "invalid_dxf"),
        ("unsupported_entity", "unsupported_entity"),
        ("open", "unsupported_geometry"),
        ("nested", "multiple_outlines"),
        ("unsupported_units", "unsupported_units"),
        ("self_intersecting", "invalid_polygon"),
        ("too_many_vertices", "geometry_limit_exceeded"),
    ],
)
def test_structured_dxf_errors(fixture, code):
    response = upload(fixture)
    assert response.status_code == 422
    error = response.json()
    assert error["code"] == code
    assert error["message"]
    if code == "unsupported_entity":
        assert error["details"]["entity_types"] == ["CIRCLE"]
        assert error["details"]["entity_handles"]
    if code == "invalid_polygon":
        assert "intersect or touch" in error["message"]


def test_rejects_invalid_forms_and_documents_multipart():
    assert upload("unitless", units="ft").json()["code"] == "invalid_upload"
    no_file = client.post(ENDPOINT, json={"units": "mm"})
    assert no_file.status_code == 400
    assert no_file.json()["code"] == "invalid_upload"
    truncated = client.post(
        ENDPOINT,
        headers={"Content-Type": "multipart/form-data; boundary=dxf"},
        content=b'--dxf\r\nContent-Disposition: form-data; name="file"; filename="shape.dxf"\r\n\r\nincomplete',
    )
    assert truncated.status_code == 400
    operation = client.get("/openapi.json").json()["paths"][ENDPOINT]["post"]
    assert "multipart/form-data" in operation["requestBody"]["content"]


@pytest.fixture
def spools(monkeypatch):
    opened = []
    original = formparsers.SpooledTemporaryFile

    def tracked_spool(*args, **kwargs):
        spool = original(*args, **kwargs)
        opened.append(spool)
        return spool

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", tracked_spool)
    # Exercise actual on-disk spooling with the small committed fixtures.
    monkeypatch.setattr(formparsers.MultiPartParser, "spool_max_size", 32)
    return opened


@pytest.mark.parametrize(("name", "status"), [("rectangle", 200), ("malformed", 422)])
def test_upload_spool_is_closed(name, status, spools):
    assert upload(name).status_code == status
    assert len(spools) == 1
    assert spools[0].closed


def test_streamed_upload_exceeding_file_limit_stops_reading_and_closes_spool(spools):
    async def send():
        async def chunks():
            yield b'--dxf\r\nContent-Disposition: form-data; name="file"; filename="big.dxf"\r\n\r\n'
            for _ in range(MAX_DXF_BYTES // 65536):
                yield b"x" * 65536
            yield b"x" * 1024
            pytest.fail("The server continued reading after the file exceeded 5 MiB.")

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as session:
            return await session.post(
                ENDPOINT,
                headers={"Content-Type": "multipart/form-data; boundary=dxf"},
                content=chunks(),
            )

    result = asyncio.run(send())
    assert result.status_code == 413
    assert result.json()["code"] == "file_too_large"
    assert len(spools) == 1
    assert spools[0].closed


def test_rejects_oversized_declared_request_before_opening_a_spool(spools):
    response = client.post(
        ENDPOINT,
        headers={"Content-Type": "multipart/form-data; boundary=dxf", "Content-Length": str(6 * 1024 * 1024)},
        content=b"",
    )
    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"
    assert not spools
