from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from offcut_api.database import transaction
from offcut_api.main import app
from test_jobs import job_data
from test_runs import saved_job

client = TestClient(app)


def submit_job(job=None, **overrides):
    job = job or saved_job()
    data = {"revision": job["revision"], "mode": "baseline", "idempotency_key": str(uuid4()), **overrides}
    response = client.post(f"/api/jobs/{job['id']}/solve-operations", json=data)
    assert response.status_code == 202, response.text
    return job, data, response.json()


def test_submission_returns_queued_and_retry_uses_original_snapshot(migrated_database):
    draft = job_data()
    job, data, queued = submit_job(saved_job(**draft))
    assert queued["status"] == "queued"
    assert queued["attempt_count"] == 0 and queued["result_run_id"] is None
    assert "snapshot" not in queued and "lease_token" not in queued
    assert client.put(f"/api/jobs/{job['id']}", json={**draft, "revision": 1, "part_spacing_mm": 1}).status_code == 200
    with TestClient(app) as fresh:
        assert fresh.get(queued["status_url"]).json() == queued
        endpoint = f"/api/jobs/{job['id']}/solve-operations"
        assert fresh.post(endpoint, json=data).json() == queued
        assert fresh.post(endpoint, json={**data, "mode": "comparison"}).json()["code"] == "idempotency_conflict"
        assert fresh.get(endpoint, params={"limit": 1}).json() == [queued]
    with transaction() as connection:
        snapshot = connection.execute(text("SELECT snapshot FROM solve_operations WHERE id=:id"),
                                      {"id": queued["id"]}).scalar_one()
        assert snapshot["inputs"]["part_spacing_mm"] == 0


def test_concurrent_same_key_creates_one_operation(migrated_database):
    job = saved_job()
    key = str(uuid4())
    barrier = Barrier(2)
    def send(_):
        barrier.wait(timeout=5)
        return submit_job(job, idempotency_key=key)[2]["id"]
    with ThreadPoolExecutor(2) as executor:
        ids = list(executor.map(send, range(2)))
    assert ids[0] == ids[1]


def test_queued_cancellation_is_terminal_and_idempotent(migrated_database):
    _, _, queued = submit_job()
    endpoint = queued["status_url"] + "/cancel"
    first = client.post(endpoint).json()
    assert first["status"] == "cancelled"
    assert first["cancel_requested"]
    assert client.post(endpoint).json() == first


def test_oversized_submission_is_rejected_before_database_access():
    from offcut_api.nesting import MAX_REQUEST_BYTES

    response = client.post(f"/api/jobs/{uuid4()}/solve-operations", content=b"x" * (MAX_REQUEST_BYTES + 1))
    assert response.status_code == 413
    assert response.json()["code"] == "invalid_request"
