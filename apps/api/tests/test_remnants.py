from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from offcut_api import remnants
from offcut_api.main import app
from test_jobs import job_data
from test_runs import create_run, registered_stock, saved_job
from test_stock import stock_data

client = TestClient(app)


def layout_with_stock(*, centered=True):
    stock = registered_stock(**stock_data(width_mm=100, height_mm=100))
    draft = job_data(stock_id=stock["id"], edge_margin_mm=40 if centered else 0)
    draft["parts"][0].update(
        quantity=1, allowed_rotations=[0],
        outline_mm=[[0, 0], [20, 0], [20, 20], [0, 20]] if centered else [[0, 0], [40, 0], [40, 100], [0, 100]],
    )
    job = saved_job(**draft)
    run = create_run(job, "baseline")
    path = f"/api/jobs/{job['id']}/runs/{run['id']}/remnant-proposals"
    return stock, job, run, path


def proposal_for_layout(*, centered=True):
    stock, job, run, path = layout_with_stock(centered=centered)
    response = client.post(path, json={})
    assert response.status_code == 200, response.text
    return stock, job, run, response.json()


def test_nominal_preview_is_deterministic_and_read_only(migrated_database):
    stock, job, run, path = layout_with_stock()
    first = client.post(path, json={})
    assert first.status_code == 200, first.text
    proposal = first.json()
    assert proposal["nominal"]["remainder_area_mm2"] == 9600
    assert proposal["nominal"]["components"][0]["hole_count"] == 1
    assert proposal["input_fingerprint"] == run["fingerprint"]
    assert client.post(path, json={}).json() == proposal
    assert client.get(f"/api/remnants/proposals/{proposal['id']}").json() == proposal
    assert client.get(f"/api/stock/{stock['id']}").json() == stock


def test_invalid_saved_layout_cannot_generate_proposal(migrated_database, monkeypatch):
    _, _, _, path = layout_with_stock()
    original = remnants.read_run

    def corrupt(*args):
        run = dict(original(*args))
        run["result"]["placements"][0]["x_mm"] += 1
        return run

    monkeypatch.setattr(remnants, "read_run", corrupt)
    failed = client.post(path, json={})
    assert failed.status_code == 422
    assert failed.json()["code"] == "invalid_saved_layout"
