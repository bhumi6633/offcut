import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from offcut_api import operations, solve_queue
from offcut_api.database import transaction
from offcut_api.main import app
from offcut_api.nesting import NestingRequest, compute_baseline
from offcut_api.runs import bounded_run_payload
from offcut_api.solve_queue import claim, finish, heartbeat, recover
from offcut_api.worker import run_attempt
from test_irregular_stock import l_shaped_stock, second_job
from test_jobs import job_data
from test_operations import client, submit_job
from test_remnants import confirm_payload, confirmation_url, proposal_for_layout
from test_runs import saved_job


def owned(operation, seconds=3):
    result = claim(uuid4(), seconds, operation["id"])
    assert result is not None
    return result


def read(operation):
    return client.get(operation["status_url"]).json()


def expire(lease):
    with transaction() as connection:
        connection.execute(text("""
            UPDATE solve_operations SET lease_expires_at=clock_timestamp()-interval '1 second'
            WHERE id=:id
        """), {"id": lease["id"]})


def eligible(operation):
    with transaction() as connection:
        connection.execute(text("UPDATE solve_operations SET available_at=clock_timestamp() WHERE id=:id"),
                           {"id": operation["id"]})


def result_count(operation):
    with transaction() as connection:
        return connection.execute(text("SELECT count(*) FROM saved_runs WHERE solve_operation_id=:id"),
                                  {"id": operation["id"]}).scalar_one()


def baseline_payload(lease):
    request = NestingRequest.model_validate(lease["snapshot"]["inputs"])
    result = compute_baseline(request)
    return bounded_run_payload(lease["snapshot"], result)


def scripted(script, launched=None, observed=None):
    def spawn(directory, _remaining):
        child = subprocess.Popen([sys.executable, "-c", script, str(directory)], close_fds=True)
        if observed is not None:
            observed.append((child, directory))
        if launched is not None:
            launched.set()
        return child
    return spawn


def test_claim_race_then_expired_lease_is_fenced(migrated_database):
    _, _, operation = submit_job()
    barrier = Barrier(2)
    def attempt(_):
        barrier.wait(timeout=5)
        return claim(uuid4(), operation_id=operation["id"])
    with ThreadPoolExecutor(2) as executor:
        claims = list(executor.map(attempt, range(2)))
    assert sum(lease is not None for lease in claims) == 1
    original = next(lease for lease in claims if lease)
    expire(original)
    assert recover(operation["id"]) == 1
    assert read(operation)["status"] == "queued"
    eligible(operation)
    replacement = owned(operation)
    assert replacement["execution_deadline"] == original["execution_deadline"]
    assert replacement["lease_token"] != original["lease_token"]
    assert replacement["attempt_count"] == 2
    assert heartbeat(original, {"phase": "solving", "candidate_evaluations": 9}) is None
    assert not finish(original, payload=baseline_payload(original))
    assert finish(replacement, payload=baseline_payload(replacement))
    assert read(operation)["status"] == "succeeded"
    assert result_count(operation) == 1


def test_worker_crash_retries_and_stops_at_attempt_limit(migrated_database, monkeypatch):
    monkeypatch.setattr(operations, "MAX_ATTEMPTS", 2)
    _, _, operation = submit_job()
    crashing = scripted("raise SystemExit(3)")
    run_attempt(owned(operation), Event(), spawn=crashing)
    assert read(operation)["status"] == "queued"
    eligible(operation)
    run_attempt(owned(operation), Event(), spawn=crashing)
    assert read(operation)["failure_code"] == "worker_crashed"
    assert read(operation)["status"] == "failed"
    assert result_count(operation) == 0


def test_recovery_honors_cancel_and_queue_deadline(migrated_database, monkeypatch):
    _, _, running = submit_job()
    lease = owned(running)
    assert client.post(running["status_url"] + "/cancel").json()["status"] == "running"
    expire(lease)
    recover(running["id"])
    assert read(running)["status"] == "cancelled"
    monkeypatch.setattr(operations, "QUEUE_SECONDS", -1)
    _, _, queued = submit_job()
    assert claim(uuid4(), operation_id=queued["id"]) is None
    recover(queued["id"])
    assert read(queued)["status"] == "timed_out"
    assert read(queued)["failure_code"] == "queue_deadline"


def test_running_cancellation_reaps_child(migrated_database):
    _, _, operation = submit_job()
    lease = owned(operation)
    started = Event()
    children = []
    script = """import sys, time
from pathlib import Path
while not (Path(sys.argv[1]) / 'cancel').exists():
    time.sleep(0.02)
"""
    with ThreadPoolExecutor(1) as executor:
        attempt = executor.submit(run_attempt, lease, Event(), spawn=scripted(script, started, children))
        assert started.wait(5)
        pending = client.post(operation["status_url"] + "/cancel").json()
        assert pending["status"] == "running" and pending["cancel_requested"]
        attempt.result(timeout=5)
    final = read(operation)
    assert final["status"] == "cancelled"
    assert client.post(operation["status_url"] + "/cancel").json() == final
    child, directory = children[0]
    assert child.poll() is not None and not directory.exists()
    assert result_count(operation) == 0


def test_execution_deadline_kills_and_reaps_uncooperative_child(migrated_database, monkeypatch):
    monkeypatch.setattr(operations, "EXECUTION_MS", 500)
    _, _, operation = submit_job()
    children = []
    script = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"
    run_attempt(owned(operation), Event(), spawn=scripted(script, observed=children))
    final = read(operation)
    assert final["status"] == "timed_out" and final["failure_code"] == "execution_deadline"
    child, directory = children[0]
    assert child.poll() is not None and not directory.exists()
    assert result_count(operation) == 0


@pytest.mark.parametrize("cancel_first", [True, False])
def test_cancellation_and_finalization_are_serialized(migrated_database, cancel_first):
    _, _, operation = submit_job()
    lease = owned(operation)
    payload = baseline_payload(lease)
    if cancel_first:
        client.post(operation["status_url"] + "/cancel")
    assert finish(lease, payload=payload)
    final = client.post(operation["status_url"] + "/cancel").json()
    assert final["status"] == ("cancelled" if cancel_first else "succeeded")
    assert result_count(operation) == (0 if cancel_first else 1)
    assert not finish(lease, payload=payload)


def test_failed_finalization_rolls_back_run_and_attachment(migrated_database, monkeypatch):
    job, _, operation = submit_job()
    lease = owned(operation)
    payload = baseline_payload(lease)
    actual = solve_queue.persist_run

    def fail_after_insert(*args, **kwargs):
        actual(*args, **kwargs)
        raise RuntimeError("Injected transaction failure")

    monkeypatch.setattr(solve_queue, "persist_run", fail_after_insert)
    with pytest.raises(RuntimeError):
        finish(lease, payload=payload)
    assert result_count(operation) == 0
    assert read(operation)["status"] == "running"
    assert client.get(f"/api/jobs/{job['id']}").json()["current_run_id"] is None
    monkeypatch.setattr(solve_queue, "persist_run", actual)
    assert finish(lease, payload=payload)
    assert result_count(operation) == 1


def test_corrupted_subprocess_output_cannot_be_saved(migrated_database):
    _, _, operation = submit_job()
    lease = owned(operation)
    _, serialized = baseline_payload(lease)
    broken = json.loads(serialized)
    broken["placements"][0]["x_mm"] += 1
    envelope = json.dumps({"result": broken})
    script = "from pathlib import Path; import sys; (Path(sys.argv[1])/'result.json').write_text(" + repr(envelope) + ")"
    run_attempt(lease, Event(), spawn=scripted(script))
    failed = read(operation)
    assert failed["failure_code"] == "invalid_result"
    assert failed["result_run_id"] is None
    assert failed["has_diagnostics"]
    route = operation["status_url"] + "/diagnostics"
    first = client.get(route).json()
    group = first["diagnostics"][0]
    assert group["violations"][0]["code"] == "outline_mismatch"
    assert group["violations"][0]["instance_ids"] == [broken["placements"][0]["instance_id"]]
    outline = group["placements"][0]["outline_mm"]
    assert outline == [[x + 1, y] for x, y in broken["placements"][0]["outline_mm"]]
    with TestClient(app) as fresh:
        assert fresh.get(route).json() == first
    assert result_count(operation) == 0


def test_real_subprocess_saves_budget_limited_partial_comparison(migrated_database):
    draft = job_data(sheet={"width_mm": 160, "height_mm": 160}, edge_margin_mm=1, part_spacing_mm=2)
    draft["parts"][0].update(quantity=24, allowed_rotations=[0], outline_mm=[
        [1, 0], [4, 0], [5, 1], [5, 4], [4, 5], [1, 5], [0, 4], [0, 1],
    ])
    job, _, operation = submit_job(saved_job(**draft), mode="comparison")
    run_attempt(owned(operation), Event())
    final = read(operation)
    assert final["status"] == "succeeded", final
    assert not final["has_diagnostics"]
    assert client.get(operation["status_url"] + "/diagnostics").status_code == 404
    assert final["progress"]["candidate_evaluations"] > 0
    saved = client.get(f"/api/jobs/{job['id']}/runs/{final['result_run_id']}").json()
    contour = saved["result"]["contour"]
    assert contour["status"] == "partial"
    assert not contour["search_complete"]
    assert contour["stop_reason"] in ("construction_budget", "evaluation_budget", "deadline")
    assert result_count(operation) == 1


def test_real_subprocess_runs_on_remnant_and_leaves_inventory_available(migrated_database):
    _, _, _, stock = l_shaped_stock()
    job, _, operation = submit_job(second_job(stock), mode="comparison")
    run_attempt(owned(operation), Event())
    final = read(operation)
    assert final["status"] == "succeeded", final
    saved = client.get(f"/api/jobs/{job['id']}/runs/{final['result_run_id']}").json()
    assert saved["result"]["metrics"]["utilization_percent"] == 62.5
    assert client.get(f"/api/stock/{stock['id']}").json()["status"] == "available"


@pytest.mark.parametrize("changed", ["consumed_stock", "edited_job"])
def test_real_subprocess_keeps_running_operation_historical(migrated_database, changed):
    if changed == "consumed_stock":
        stock, job, _, proposal = proposal_for_layout()
    else:
        draft = job_data()
        job = saved_job(**draft)
    _, _, operation = submit_job(job)
    lease = owned(operation)
    assert read(operation)["status"] == "running"
    if changed == "consumed_stock":
        assert client.post(confirmation_url(proposal), json=confirm_payload()).status_code == 200
        assert client.get(f"/api/stock/{stock['id']}").json()["status"] == "consumed"
    else:
        edited = client.put(f"/api/jobs/{job['id']}", json={**draft, "revision": 1, "part_spacing_mm": 1})
        assert edited.status_code == 200, edited.text

    run_attempt(lease, Event())
    final = read(operation)
    assert final["status"] == "succeeded", final
    assert final["result_stale"]
    endpoint = f"/api/jobs/{job['id']}"
    assert client.get(endpoint).json()["current_run_id"] is None
    saved = client.get(f"{endpoint}/runs/{final['result_run_id']}").json()
    assert saved["stale_at_creation"]
    assert saved["snapshot"]["inputs"]["part_spacing_mm"] == 0
    assert result_count(operation) == 1


def test_supervisor_reaps_child_after_lease_loss(migrated_database):
    _, _, operation = submit_job()
    lease = owned(operation)
    started, children = Event(), []
    script = "import time; time.sleep(60)"
    with ThreadPoolExecutor(1) as executor:
        attempt = executor.submit(run_attempt, lease, Event(), spawn=scripted(script, started, children))
        assert started.wait(5)
        expire(lease)
        attempt.result(timeout=5)
    child, directory = children[0]
    assert child.poll() is not None and not directory.exists()
    assert result_count(operation) == 0
    assert recover(operation["id"]) == 1
    assert read(operation)["status"] == "queued"


def test_expired_final_attempt_fails_instead_of_requeueing(migrated_database, monkeypatch):
    monkeypatch.setattr(operations, "MAX_ATTEMPTS", 1)
    _, _, operation = submit_job()
    expire(owned(operation))
    assert recover(operation["id"]) == 1
    assert read(operation)["status"] == "failed"
    assert read(operation)["failure_code"] == "worker_interrupted"
