from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from offcut_api import runs
from offcut_api.database import transaction
from offcut_api.main import app
from test_jobs import job_data
from test_stock import stock_data

client = TestClient(app)
fixture = Path(__file__).resolve().parents[3] / "fixtures" / "dxf" / "translated.dxf"


def registered_stock(**changes):
    response = client.post("/api/stock", json=stock_data(**changes))
    assert response.status_code == 201
    return response.json()


def saved_job(**changes):
    response = client.post("/api/jobs", json=job_data(**changes))
    assert response.status_code == 201
    return response.json()


def create_run(job, mode="comparison"):
    response = client.post(f"/api/jobs/{job['id']}/runs", json={"revision": job["revision"], "mode": mode})
    assert response.status_code == 201, response.text
    return response.json()


def test_import_to_reload_uses_stored_sheet_and_preserves_history(migrated_database):
    imported = client.post("/api/parts/import-dxf", files={"file": (fixture.name, fixture.read_bytes())}).json()
    draft = job_data(sheet={"width_mm": 1, "height_mm": 1})
    part = draft["parts"][0]
    part.update(filename=imported["filename"], outline_mm=imported["outline_mm"], allowed_rotations=[0])
    part["import_metadata"] = {key: imported[key] for key in (
        "source_units", "resolved_units", "mm_per_source_unit", "source_origin_mm", "translation_mm", "warnings"
    )}
    stock = registered_stock()
    job = saved_job(**draft, stock_id=stock["id"])
    base = f"/api/jobs/{job['id']}"
    run = create_run(job)
    assert not run["stale"]
    assert run["snapshot"]["schema_version"] == 1
    assert run["snapshot"]["inputs"]["sheet"] == {"width_mm": 210, "height_mm": 130}
    assert run["snapshot"]["inputs"]["parts"][0]["outline_mm"] == job["parts"][0]["outline_mm"]
    assert run["snapshot"]["stock"]["revision"] == 1
    assert run["result"]["shelf"]["metrics"]["placed_area_mm2"] == 24000
    assert run["result"]["shelf"]["validation_status"] == "validated"

    with TestClient(app) as fresh_client:
        assert fresh_client.get(base).json()["current_run_id"] == run["id"]
        assert fresh_client.get(base + "/runs/" + run["id"]).json() == run

    updated = {**draft, "revision": job["revision"], "stock_id": stock["id"], "part_spacing_mm": 1}
    assert client.put(base, json=updated).status_code == 200
    historical = client.get(base + "/runs/" + run["id"]).json()
    assert historical["stale"] and not historical["stale_at_creation"]
    assert historical["snapshot"] == run["snapshot"] and historical["result"] == run["result"]
    assert client.get(base).json()["current_run_id"] is None

    assert client.post(f"/api/stock/{stock['id']}/archive", json={"revision": 1}).status_code == 200
    assert client.post(base + "/runs", json={"revision": 2}).json()["code"] == "stock_archived"
    assert client.get(base + "/runs/" + run["id"]).json() == historical
    assert client.get(base + "/runs", params={"limit": 1}).json()[0]["id"] == run["id"]
    with pytest.raises(DBAPIError), transaction() as connection:
        connection.execute(text("UPDATE saved_runs SET mode='baseline' WHERE id=:id"), {"id": run["id"]})


def test_fingerprint_canonicalizes_winding_order_and_negative_zero(migrated_database):
    draft = job_data(edge_margin_mm=0)
    other = {**draft["parts"][0], "part_id": "other", "quantity": 1}
    draft["parts"].append(other)
    job = saved_job(**draft)
    first = create_run(job, "baseline")
    draft["parts"].reverse()
    shape = draft["parts"][0]["outline_mm"][:-1]
    draft["parts"][0]["outline_mm"] = (shape[2:] + shape[:2])[::-1]
    draft["edge_margin_mm"] = -0.0
    endpoint = "/api/jobs/" + job["id"]
    edit = client.put(endpoint, json={**draft, "revision": 1}).json()
    assert create_run(edit, "baseline")["fingerprint"] == first["fingerprint"]
    draft["part_spacing_mm"] = 1
    edit = client.put(endpoint, json={**draft, "revision": 2}).json()
    assert create_run(edit, "baseline")["fingerprint"] != first["fingerprint"]


@pytest.mark.parametrize("changed", ["job", "stock"])
def test_edit_during_native_solve_retains_stale_run(migrated_database, monkeypatch, changed):
    stock_payload = stock_data()
    stock = registered_stock(**stock_payload)
    draft = job_data(stock_id=stock["id"])
    job = saved_job(**draft)
    real_compare = runs.compare

    def concurrent_edit(request):
        # A separate client request can commit while native work is in flight.
        if changed == "job":
            response = client.put(f"/api/jobs/{job['id']}", json={**draft, "revision": 1, "part_spacing_mm": 1})
        else:
            response = client.put(f"/api/stock/{stock['id']}", json={**stock_payload, "revision": 1, "width_mm": 300})
        assert response.status_code == 200
        return real_compare(request)

    monkeypatch.setattr(runs, "compare", concurrent_edit)
    run = create_run(job)
    assert run["stale"] and run["stale_at_creation"]
    assert run["snapshot"]["inputs"]["sheet"]["width_mm"] == 210
    assert run["snapshot"]["inputs"]["part_spacing_mm"] == 0
    assert client.get(f"/api/jobs/{job['id']}").json()["current_run_id"] is None
