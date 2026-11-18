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


def imported_piece(**changes):
    return {
        "kind": "imported", "code": str(uuid4()), "location": "Remnant bay",
        "filename": "leftover.dxf", "outline_mm": [[0, 0], [40, 0], [40, 100], [0, 100]],
        "rotation_deg": 0, "x_mm": 0, "y_mm": 0, **changes,
    }


def test_review_preserves_holes_and_detects_edge_crossing(migrated_database):
    stock, _, _, proposal = proposal_for_layout()
    url = f"/api/remnants/proposals/{proposal['id']}/validate"
    hole = client.post(url, json={"pieces": [{"kind": "component", "code": "BAD", "component_id": "region-1"}]})
    assert hole.status_code == 422
    assert hole.json()["code"] == "unsupported_retained_geometry"
    left = imported_piece()
    valid = client.post(url, json={"pieces": [left]})
    assert valid.status_code == 200, valid.text
    assert valid.json()["retained_area_mm2"] == 4000
    crossing = imported_piece(outline_mm=[[0, 0], [100, 0], [100, 20], [0, 20]], y_mm=40)
    assert client.post(url, json={"pieces": [crossing]}).json()["code"] == "retained_outside_remainder"
    assert client.post(url, json={"pieces": [left, imported_piece()]}).json()["code"] == "overlapping_retained_pieces"
    assert client.get(f"/api/stock/{stock['id']}").json() == stock


def confirm_payload(*pieces):
    return {
        "idempotency_key": str(uuid4()),
        "attestation": {
            "layout_matches_cut": True, "parent_was_used": True, "pieces_are_separate": True,
            "outlines_are_usable": True, "zero_retained": not pieces,
        },
        "pieces": list(pieces),
        "notes": "Measured after cutting",
    }


def confirmation_url(proposal):
    return f"/api/remnants/proposals/{proposal['id']}/confirm"


def test_confirmation_idempotency_inherited_material_and_lineage(migrated_database):
    stock, job, run, proposal = proposal_for_layout()
    url = confirmation_url(proposal)
    payload = confirm_payload(imported_piece())
    response = client.post(url, json=payload)
    assert response.status_code == 200, response.text
    completed = response.json()
    child_id = completed["retained"][0]["stock_id"]
    assert completed["verification_method"] == "user_confirmed"
    assert completed["retained_area_mm2"] == 4000
    assert client.post(url, json=payload).json() == completed
    assert client.post(url, json={**payload, "notes": "Changed"}).json()["code"] == "idempotency_conflict"
    assert client.post(url, json=confirm_payload()).json()["code"] == "parent_unavailable"
    parent = client.get(f"/api/stock/{stock['id']}").json()
    assert parent["status"] == "consumed"
    assert parent["consumed_completion_id"] == completed["id"]
    assert client.post(f"/api/stock/{stock['id']}/archive", json={"revision": 2}).json()["code"] == "stock_consumed"
    with TestClient(app) as fresh:
        child = fresh.get(f"/api/stock/{child_id}").json()
        assert child["geometry_kind"] == "polygon"
        assert child["material_id"] == stock["material_id"]
        assert child["thickness_mm"] == stock["thickness_mm"]
        assert child["net_area_mm2"] == 4000
        assert child["parent_stock_id"] == stock["id"]
        assert child["originating_run_id"] == run["id"]
        assert child["originating_job_id"] == job["id"]
        assert child["originating_algorithm"] == "shelf_baseline_v1"
        assert child["geometry"]["outer"] == completed["retained"][0]["outline_mm"]
        assert child["geometry"]["outer"] == [[0, 0], [0, 100], [40, 100], [40, 0]]
        assert fresh.get(f"/api/remnants/completions/{child['completion_id']}").json() == completed
        selected = fresh.post("/api/jobs", json=job_data(stock_id=child_id))
        assert selected.status_code == 201
        assert child["parent_origin_mm"] == {"x": 0, "y": 0}


def test_confirm_historical_job_with_zero_retained(migrated_database):
    stock, job, _, proposal = proposal_for_layout(centered=False)
    draft = job_data(stock_id=stock["id"], name="Edited later")
    assert client.put(f"/api/jobs/{job['id']}", json={**draft, "revision": 1}).status_code == 200
    assert client.get(f"/api/remnants/proposals/{proposal['id']}").json()["historical_run"]
    url = confirmation_url(proposal)
    payload = confirm_payload()
    assert client.post(url, json={**payload, "attestation": {**payload["attestation"], "zero_retained": False}}).json()["code"] == "attestation_required"
    result = client.post(url, json=payload)
    assert result.status_code == 200, result.text
    assert result.json()["retained"] == []
    assert client.get(f"/api/stock/{stock['id']}").json()["status"] == "consumed"


@pytest.mark.parametrize("action", ["archive", "edit"])
def test_confirm_rejects_changed_parent(migrated_database, action):
    stock, _, _, proposal = proposal_for_layout()
    url = f"/api/stock/{stock['id']}"
    if action == "archive":
        assert client.post(url + "/archive", json={"revision": 1}).status_code == 200
    else:
        assert client.put(url, json=stock_data(revision=1)).status_code == 200
    assert not client.get(f"/api/remnants/proposals/{proposal['id']}").json()["parent_is_current"]
    error = client.post(confirmation_url(proposal), json=confirm_payload())
    assert error.status_code == 409
    assert error.json()["code"] == ("parent_unavailable" if action == "archive" else "revision_conflict")


@pytest.mark.parametrize("same_key", [False, True])
def test_concurrent_confirmations_consume_parent_once(migrated_database, same_key, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from offcut_api import completions

    stock, _, _, proposal = proposal_for_layout()
    url = confirmation_url(proposal)
    original = completions.validate_pieces
    barrier = Barrier(2)

    def simultaneous(*args):
        checked = original(*args)
        barrier.wait(timeout=5)
        return checked

    monkeypatch.setattr(completions, "validate_pieces", simultaneous)
    first = confirm_payload(imported_piece())
    second = first if same_key else confirm_payload(imported_piece())
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda payload: client.post(url, json=payload), (first, second)))
    assert sorted(result.status_code for result in responses) == ([200, 200] if same_key else [200, 409])
    if same_key:
        assert responses[0].json() == responses[1].json()
    assert client.get(f"/api/stock/{stock['id']}").json()["revision"] == 2


def test_confirmation_rolls_back_inserted_children_and_parent(migrated_database, monkeypatch):
    from sqlalchemy import text
    from offcut_api import completions
    from offcut_api.database import transaction

    stock, _, _, proposal = proposal_for_layout()
    original = completions.insert_children

    def fail(connection, *args):
        original(connection, *args)
        connection.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(completions, "insert_children", fail)
    payload = confirm_payload(imported_piece())
    with TestClient(app, raise_server_exceptions=False) as failing:
        assert failing.post(confirmation_url(proposal), json=payload).status_code == 500
    assert client.get(f"/api/stock/{stock['id']}").json()["status"] == "available"
    with transaction() as connection:
        assert connection.execute(text("SELECT count(*) FROM stock WHERE parent_stock_id=:id"), {"id": stock["id"]}).scalar_one() == 0
        assert connection.execute(text("SELECT count(*) FROM stock_completions WHERE parent_stock_id=:id"), {"id": stock["id"]}).scalar_one() == 0
    monkeypatch.setattr(completions, "insert_children", original)
    assert client.post(confirmation_url(proposal), json=payload).status_code == 200
