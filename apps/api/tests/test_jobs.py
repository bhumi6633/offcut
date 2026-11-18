from uuid import uuid4
from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
import pytest

from offcut_api import jobs
from offcut_api.database import transaction
from offcut_api.jobs import JobDraft, write_job
from offcut_api.main import app
from test_stock import stock_data

client = TestClient(app)


def job_data(**changes):
    return {
        "name": str(uuid4()), "grade": "S235", "thickness_mm": "1.250",
        "sheet": {"width_mm": 210, "height_mm": 130},
        "edge_margin_mm": 5, "part_spacing_mm": 0,
        "parts": [{
            "part_id": "panel", "filename": "rect.dxf", "quantity": 4,
            "outline_mm": [[12, 20], [112, 20], [112, 80], [12, 80], [12, 20]],
            "allowed_rotations": [0, 90],
            "import_metadata": {"source_units": "mm", "resolved_units": "mm", "mm_per_source_unit": 1},
        }], **changes,
    }


def test_job_roundtrip_and_revision(migrated_database):
    body = job_data()
    response = client.post("/api/jobs", json=body)
    assert response.status_code == 201
    job = response.json()
    endpoint = "/api/jobs/" + job["id"]
    assert job["parts"][0]["outline_mm"] == [[0, 0], [0, 60], [100, 60], [100, 0]]
    assert job["parts"][0]["import_metadata"]["resolved_units"] == "mm"
    assert client.get(endpoint).json() == job
    assert client.get("/api/jobs", params={"limit": 1}).json()[0]["id"] == job["id"]
    assert client.put(endpoint, json={**body, "revision": 1}).status_code == 200
    assert client.put(endpoint, json={**body, "revision": 1}).json()["code"] == "revision_conflict"


def test_job_checks_stock_and_native_geometry(migrated_database):
    stock = client.post("/api/stock", json=stock_data()).json()
    for change in ({"thickness_mm": "1.251"}, {"grade": "S355"}):
        result = client.post("/api/jobs", json=job_data(stock_id=stock["id"], **change))
        assert result.status_code == 409
        assert result.json()["code"] == "incompatible_stock"
    malformed = job_data()
    malformed["parts"][0]["outline_mm"] = [[0, 0], [1, 1], [0, 1], [1, 0]]
    assert client.post("/api/jobs", json=malformed).json()["code"] == "invalid_geometry"
    client.post(f"/api/stock/{stock['id']}/archive", json={"revision": stock["revision"]})
    assert client.post("/api/jobs", json=job_data(stock_id=stock["id"])).json()["code"] == "stock_archived"


def test_failed_part_insert_rolls_back_job_and_material(migrated_database, monkeypatch):
    payload = job_data(grade=str(uuid4()))

    @contextmanager
    def fail_insert():
        with transaction() as connection:
            class Connection:
                def execute(self, query, params=None):
                    if str(query).strip().startswith("INSERT INTO job_parts"):
                        return connection.execute(text("SELECT 1 / 0"))
                    return connection.execute(query, params)

            yield Connection()

    monkeypatch.setattr(jobs, "transaction", fail_insert)
    with pytest.raises(DBAPIError):
        write_job(JobDraft.model_validate(payload))
    with transaction() as connection:
        assert connection.execute(text("SELECT count(*) FROM jobs WHERE name=:name"), {"name": payload["name"]}).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM materials WHERE grade=:grade"), {"grade": payload["grade"].upper()}).scalar_one() == 0
