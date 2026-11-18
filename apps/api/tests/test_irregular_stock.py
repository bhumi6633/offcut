from uuid import uuid4

import offcut_engine
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from offcut_api import runs
from offcut_api.database import transaction
from offcut_api.jobs import nesting_input, read_job
from offcut_api.main import app
from offcut_api.nesting import SolveResponse, native_request, result_data
from offcut_api.runs import build_snapshot, canonical_json
from offcut_api.stock import read_stock
from test_jobs import job_data
from test_remnants import confirm_payload, confirmation_url
from test_runs import create_run, registered_stock, saved_job

client = TestClient(app)


def geometry_part(width, height):
    return {
        "part_id": "panel", "filename": "fixture.dxf", "quantity": 1,
        "outline_mm": [[0, 0], [width, 0], [width, height], [0, height]],
        "allowed_rotations": [0],
    }


def proposal(job, run):
    path = f"/api/jobs/{job['id']}/runs/{run['id']}/remnant-proposals"
    response = client.post(path, json={})
    assert response.status_code == 200, response.text
    return response.json()


def retain_component(proposed):
    piece = {"kind": "component", "component_id": "region-1", "code": str(uuid4()), "location": "Reuse rack"}
    payload = confirm_payload(piece)
    response = client.post(confirmation_url(proposed), json=payload)
    assert response.status_code == 200, response.text
    return response.json(), payload


def l_shaped_stock():
    stock = registered_stock(width_mm=100, height_mm=100)
    job = saved_job(stock_id=stock["id"], edge_margin_mm=0, parts=[geometry_part(60, 60)])
    # This test-only placement constructs the known mathematical fixture.
    run_id = uuid4()
    with transaction() as connection:
        draft = read_job(connection, job["id"], lock=True)
        parent = read_stock(connection, stock["id"], lock=True)
        request = nesting_input(draft, parent)
        layout = offcut_engine.Layout([
            offcut_engine.Placement("panel", "panel:1", 0, 40, 40,
                                     [[40, 40], [40, 100], [100, 100], [100, 40]])
        ], [])
        checked = offcut_engine.validate_layout(native_request(request), layout)
        assert not checked.violations
        result = SolveResponse(**result_data(request.sheet, layout, checked).model_dump())
        snapshot, fingerprint = build_snapshot(draft, request, parent, "baseline")
        # Exercise schema version 1 compatibility on the originating run.
        snapshot["schema_version"] = 1
        del snapshot["stock"]["region"]
        connection.execute(text("""
            INSERT INTO saved_runs (id, job_id, job_revision, stock_id, stock_revision,
                fingerprint, mode, snapshot, result, stale_at_creation)
            VALUES (:id, :job, :rev, :stock, :stock_rev, :digest, 'baseline',
                CAST(:snapshot AS jsonb), CAST(:result AS jsonb), false)
        """), {"id": run_id, "job": draft.id, "rev": draft.revision, "stock": parent["id"],
               "stock_rev": parent["revision"], "digest": fingerprint, "snapshot": canonical_json(snapshot),
               "result": canonical_json(result.model_dump(mode="json"))})
    run = client.get(f"/api/jobs/{job['id']}/runs/{run_id}").json()
    assert run["snapshot"]["schema_version"] == 1
    original = proposal(job, run)
    assert original["nominal"]["remainder_area_mm2"] == 6400
    completion, _ = retain_component(original)
    child = client.get(f"/api/stock/{completion['retained'][0]['stock_id']}").json()
    return stock, job, run, child


def second_job(stock):
    return saved_job(
        stock_id=stock["id"], edge_margin_mm=0, parts=[geometry_part(100, 40)],
        sheet={"width_mm": 1, "height_mm": 1},
    )


def test_remnant_saved_solve_uses_actual_stock_and_reopens(migrated_database):
    root, _, _, child = l_shaped_stock()
    job = second_job(child)
    base = f"/api/jobs/{job['id']}/runs"
    assert client.post(base, json={"revision": 1, "mode": "baseline"}).json()["code"] == "baseline_not_applicable"
    assert client.post(base, json={"revision": 1, "stock_outline_mm": [[0, 0], [100, 0], [100, 100]]}).status_code == 422
    result = create_run(job)
    layout = result["result"]
    assert layout["algorithm"] == "contour_stock_v2"
    assert layout["baseline_applicable"] is False
    assert layout["metrics"]["sheet_area_mm2"] == 6400
    assert layout["metrics"]["placed_area_mm2"] == 4000
    assert layout["metrics"]["utilization_percent"] == 62.5
    assert layout["sheet"] == {"width_mm": 100, "height_mm": 100}
    assert layout["stock_region"]["outline_mm"] == child["geometry"]["outer"]
    assert layout["stock_region"]["parent_origin_mm"] == {"x": 0, "y": 0}
    assert result["snapshot"]["stock"]["region"] == layout["stock_region"]
    assert child["parent_stock_id"] == root["id"]
    assert client.get(f"/api/stock/{child['id']}").json()["status"] == "available"
    with TestClient(app) as fresh:
        assert fresh.get(base + "/" + result["id"]).json() == result


def test_remnant_material_and_revision_are_authoritative(migrated_database, monkeypatch):
    _, _, _, child = l_shaped_stock()
    for overrides in ({"grade": "WRONG"}, {"thickness_mm": "1.251"}):
        response = client.post("/api/jobs", json=job_data(stock_id=child["id"], **overrides))
        assert response.json()["code"] == "incompatible_stock"
    job = second_job(child)
    solve = runs.solve_on_remnant

    def archive_mid_solve(*args):
        response = client.post(f"/api/stock/{child['id']}/archive", json={"revision": 1})
        assert response.status_code == 200
        return solve(*args)

    monkeypatch.setattr(runs, "solve_on_remnant", archive_mid_solve)
    historical = create_run(job)
    assert historical["stale_at_creation"]
    assert historical["result"]["metrics"]["utilization_percent"] == 62.5
    assert client.get(f"/api/jobs/{job['id']}").json()["current_run_id"] is None
    assert client.post(f"/api/jobs/{job['id']}/runs", json={"revision": 1}).json()["code"] == "stock_archived"


def test_fingerprint_includes_stock_outline(migrated_database):
    _, _, _, child = l_shaped_stock()
    job = second_job(child)
    with transaction() as connection:
        draft = read_job(connection, job["id"])
        stock = read_stock(connection, child["id"])
        request = nesting_input(draft, stock)
        _, original = build_snapshot(draft, request, stock, "comparison")
        changed = {**stock, "geometry": {"schema_version": 1,
                    "outer": [[0, 0], [100, 0], [100, 100], [60, 100], [60, 40], [0, 40]]}}
        _, alternate = build_snapshot(draft, request, changed, "comparison")
        assert alternate != original


def test_second_completion_preserves_three_generations_and_cannot_be_repeated(migrated_database):
    from sqlalchemy.exc import DBAPIError

    root, _, _, parent = l_shaped_stock()
    job = second_job(parent)
    competing = second_job(parent)
    actual = create_run(job)
    competitor = create_run(competing)
    proposed = proposal(job, actual)
    other = proposal(competing, competitor)
    assert proposed["nominal"]["stock_outline_mm"] == parent["geometry"]["outer"]
    assert proposed["nominal"]["stock_area_mm2"] == 6400
    assert proposed["nominal"]["occupied_area_mm2"] == 4000
    assert proposed["nominal"]["remainder_area_mm2"] == 2400
    completion, payload = retain_component(proposed)
    assert client.post(confirmation_url(proposed), json=payload).json() == completion
    assert client.post(confirmation_url(other), json=confirm_payload()).json()["code"] == "parent_unavailable"
    assert client.post(f"/api/jobs/{competing['id']}/runs", json={"revision": 1}).json()["code"] == "stock_consumed"

    child = client.get(f"/api/stock/{completion['retained'][0]['stock_id']}").json()
    assert child["parent_stock_id"] == parent["id"]
    assert child["originating_algorithm"] == "contour_stock_v2"
    assert child["parent_origin_mm"] == {"x": 0, "y": 40}
    assert child["geometry"]["outer"] == [[0, 0], [0, 60], [40, 60], [40, 0]]
    assert child["material_id"] == root["material_id"]
    assert client.get(f"/api/stock/{parent['id']}").json()["status"] == "consumed"
    lineage = client.get(f"/api/stock/{child['id']}/lineage").json()
    assert [entry["id"] for entry in lineage["stocks"]] == [root["id"], parent["id"], child["id"]]
    assert not lineage["truncated"]
    with pytest.raises(DBAPIError), transaction() as connection:
        connection.execute(text("UPDATE stock SET parent_stock_id=:child WHERE id=:parent"),
                           {"child": child["id"], "parent": parent["id"]})
