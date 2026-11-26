from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from uuid import UUID, uuid4

from offcut_api.solve_queue import claim, finish
from test_irregular_stock import l_shaped_stock, second_job
from test_jobs import job_data
from test_remnants import confirm_payload, confirmation_url, proposal_for_layout
from test_runs import registered_stock, saved_job
from test_worker import client, run_attempt


def route(job):
    return f"/api/jobs/{job['id']}/stock-comparisons"


def submit(job, stocks, key=None):
    response = client.post(route(job), json={
        "revision": job["revision"], "idempotency_key": key or str(uuid4()),
        "stock_ids": [stock["id"] for stock in stocks],
    })
    assert response.status_code == 202, response.text
    return response.json()


def refresh(job, group):
    return client.get(f"{route(job)}/{group['id']}").json()


def candidate_order(group):
    return sorted(group["candidates"], key=lambda candidate: candidate["stock"]["id"])


def lease(candidate):
    return claim(uuid4(), operation_id=UUID(candidate["operation_id"]))


def evaluate(group):
    for candidate in candidate_order(group):
        work = lease(candidate)
        assert work is not None
        run_attempt(work, Event())


def choose(job, candidate):
    return client.post(f"{route(job)}/selection/{candidate['operation_id']}", json={"revision": job["revision"]})


def test_ranking_selection_and_stock_revision_are_authoritative(migrated_database):
    draft = job_data(edge_margin_mm=0)
    draft["parts"][0]["quantity"] = 2
    draft["parts"][0]["allowed_rotations"] = [0]
    job = saved_job(**draft)
    small = registered_stock(code="A-" + uuid4().hex, width_mm=110, height_mm=65)
    small_tie = registered_stock(code="B-" + uuid4().hex, width_mm=115, height_mm=70)
    best = registered_stock(width_mm=210, height_mm=65)
    large = registered_stock(width_mm=270, height_mm=100)
    empty = registered_stock(width_mm=30, height_mm=30)
    foreign = registered_stock(grade="Other")
    thin = registered_stock(thickness_mm="1.000")
    eligible = {row["id"] for row in client.get(route(job) + "/eligible").json()["items"]}
    assert {best["id"], small["id"]} <= eligible
    assert foreign["id"] not in eligible and thin["id"] not in eligible
    key = str(uuid4())
    stocks = [small_tie, large, empty, small, best]
    barrier = Barrier(2)

    def concurrent_submit(items):
        barrier.wait(timeout=5)
        return submit(job, items, key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        group, replay = list(pool.map(concurrent_submit, [stocks, list(reversed(stocks))]))
    assert replay["id"] == group["id"]
    assert replay["candidates"] == group["candidates"]
    assert all(row["outcome"] == "not_evaluated" for row in group["candidates"])
    for stock_ids in ([item["id"] for item in [*stocks, foreign]], [best["id"]] * 2):
        assert client.post(route(job), json={"revision": 1, "idempotency_key": str(uuid4()),
                                           "stock_ids": stock_ids}).status_code == 422
    ordered = candidate_order(group)
    assert lease(ordered[1]) is None
    evaluate(group)
    final = refresh(job, group)
    assert not final["active"]
    candidates = final["candidates"]
    assert [(row["stock"]["id"], row["outcome"], row["placed_count"]) for row in candidates] == [
        (best["id"], "complete", 2), (large["id"], "complete", 2),
        (small["id"], "partial", 1), (small_tie["id"], "partial", 1), (empty["id"], "no_placement", 0),
    ]
    assert final["recommended_operation_id"] == candidates[0]["operation_id"]
    assert client.get(f"/api/jobs/{job['id']}").json()["current_run_id"] is None
    assert choose(job, candidates[0]).json()["id"] == best["id"]
    assert choose(job, candidates[-1]).status_code == 409
    patch = {**draft, "revision": 1, "stock_id": best["id"],
             "stock_comparison_operation_id": candidates[0]["operation_id"]}
    updated_stock = client.put(f"/api/stock/{best['id']}", json={
        "revision": 1, "code": best["code"], "grade": best["grade"], "thickness_mm": best["thickness_mm"],
        "width_mm": 211, "height_mm": 65, "location": best["location"],
    })
    assert updated_stock.status_code == 200, updated_stock.text
    assert client.put(f"/api/jobs/{job['id']}", json=patch).json()["code"] == "stale_comparison"
    assert choose(job, candidates[0]).json()["code"] == "stale_comparison"
    other = candidates[1]
    saved = client.put(f"/api/jobs/{job['id']}", json={
        **patch, "stock_id": large["id"], "stock_comparison_operation_id": other["operation_id"],
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["stock_id"] == large["id"]
    assert all(client.get(f"/api/stock/{stock['id']}").json()["status"] == "available" for stock in stocks)


def test_real_polygon_result_uses_stock_area_and_excludes_consumed_parent(migrated_database):
    parent, _, _, piece = l_shaped_stock()
    job = second_job(piece)
    rectangle = registered_stock(width_mm=100, height_mm=80)
    eligible = {row["id"] for row in client.get(route(job) + "/eligible").json()["items"]}
    assert piece["id"] in eligible and parent["id"] not in eligible
    group = submit(job, [rectangle, piece])
    evaluate(group)
    result = refresh(job, group)["candidates"]
    assert result[0]["stock"]["id"] == piece["id"]
    assert result[0]["stock"]["region"]["area_mm2"] == 6400
    assert result[0]["stock"]["region"]["outline_mm"] == piece["geometry"]["outer"]
    assert result[0]["algorithm"] == "contour_stock_v2"
    assert result[0]["placed_count"] == 1 and result[0]["utilization_percent"] == 62.5


def test_failure_is_individual_and_group_cancel_drains_remaining_operations(migrated_database):
    job = saved_job()
    stocks = [registered_stock() for _ in range(3)]
    group = submit(job, stocks)
    first, second, third = candidate_order(group)
    assert finish(lease(first), failure="worker_crashed")
    run_attempt(lease(second), Event())
    third_lease = lease(third)
    assert third_lease is not None
    active_response = client.post(route(job), json={"revision": 1, "idempotency_key": str(uuid4()),
                                                    "stock_ids": [stocks[0]["id"]]})
    assert active_response.json()["code"] == "active_comparison"
    client.post(f"{route(job)}/{group['id']}/cancel")
    assert finish(third_lease, failure="worker_crashed")
    final = refresh(job, group)
    assert {row["status"] for row in final["candidates"]} == {"failed", "succeeded", "cancelled"}
    second_group = submit(job, stocks)
    cancelled = client.post(f"{route(job)}/{second_group['id']}/cancel").json()
    assert not cancelled["active"]
    assert all(row["status"] == "cancelled" and lease(row) is None for row in cancelled["candidates"])


def test_job_edit_and_stock_consumption_while_running_preserve_historical_results(migrated_database):
    stock, _, _, proposal = proposal_for_layout(centered=False)
    draft = job_data(edge_margin_mm=0)
    job = saved_job(**draft)
    group = submit(job, [stock])
    operation = group["candidates"][0]
    work = lease(operation)
    assert work is not None
    assert client.post(confirmation_url(proposal), json=confirm_payload()).status_code == 200
    assert client.put(f"/api/jobs/{job['id']}", json={**draft, "revision": 1, "name": "Edited"}).status_code == 200
    run_attempt(work, Event())
    final = refresh(job, group)
    result = final["candidates"][0]
    assert result["status"] == "succeeded" and result["stale"]
    assert final["recommended_operation_id"] is None
    assert choose(job, result).status_code == 409
    assert choose({**job, "revision": 2}, result).status_code == 409
    assert client.get(f"/api/jobs/{job['id']}/runs/{result['result_run_id']}").json()["stale"]


def test_partial_rank_prefers_area_then_instance_count():
    from types import SimpleNamespace

    from offcut_api.stock_comparisons import rank

    def partial(code, area, count):
        return SimpleNamespace(outcome="partial", stock=SimpleNamespace(code=code, id=uuid4()),
                               placed_area_mm2=area, placed_count=count)

    assert [item.stock.code for item in sorted(
        [partial("C", 100, 3), partial("B", 100, 3), partial("A", 100, 1), partial("D", 110, 1)],
        key=rank,
    )] == ["D", "B", "C", "A"]
