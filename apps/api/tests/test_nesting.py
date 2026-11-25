import asyncio
from importlib.machinery import ExtensionFileLoader
from pathlib import Path

import httpx
import offcut_engine
import pytest
from fastapi.testclient import TestClient

from offcut_api.main import app
from offcut_api.nesting import MAX_REQUEST_BYTES

client = TestClient(app)
endpoint = "/api/nesting/solve"
fixtures = Path(__file__).resolve().parents[3] / "fixtures" / "dxf"


def job(width=200, height=120, quantity=4, rotations=None):
    return {
        "sheet": {"width_mm": width, "height_mm": height},
        "edge_margin_mm": 0,
        "part_spacing_mm": 0,
        "parts": [{
            "part_id": "rect",
            "outline_mm": [[0, 0], [100, 0], [100, 60], [0, 60]],
            "quantity": quantity,
            "allowed_rotations": [0] if rotations is None else rotations,
        }],
    }


def test_dxf_to_native_layout():
    assert isinstance(offcut_engine.__spec__.loader, ExtensionFileLoader)
    imported = client.post(
        "/api/parts/import-dxf",
        files={"file": ("translated.dxf", (fixtures / "translated.dxf").read_bytes())},
    )
    assert imported.status_code == 200
    request = job(210, 130)
    request["edge_margin_mm"] = 5
    request["parts"][0]["outline_mm"] = imported.json()["outline_mm"]
    response = client.post(endpoint, json=request)
    assert response.status_code == 200
    result = response.json()
    assert result["algorithm"] == "shelf_baseline_v1"
    assert result["status"] == "complete"
    assert result["validation_status"] == "validated"
    assert result["unplaced"] == []
    assert result["solve_duration_ms"] >= 0
    assert result["validation_duration_ms"] >= 0
    assert result["placements"][0] == {
        "part_id": "rect", "instance_id": "rect:1", "rotation_deg": 0,
        "x_mm": 5, "y_mm": 5, "outline_mm": [[5, 5], [105, 5], [105, 65], [5, 65]],
    }
    assert result["metrics"] == pytest.approx({
        "requested_count": 4, "placed_count": 4, "unplaced_count": 0,
        "placed_area_mm2": 24000, "sheet_area_mm2": 27300,
        "utilization_percent": 100 * 24000 / 27300, "unoccupied_area_mm2": 3300,
    }, abs=1e-9, rel=0)


@pytest.mark.parametrize(("request_body", "status", "placed", "reason"), [
    (job(100, 60, 2), "partial", 1, "not_placed_by_baseline"),
    (job(60, 100, 1), "empty", 0, "exceeds_sheet_bounds"),
    (job(60, 100, 1, [0, 90]), "complete", 1, None),
])
def test_layout_status_and_reasons(request_body, status, placed, reason):
    response = client.post(endpoint, json=request_body)
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == status
    assert payload["validation_status"] == "validated"
    assert payload["metrics"]["placed_count"] == placed
    if reason:
        assert payload["unplaced"][0]["reason"] == reason
    else:
        assert payload["placements"][0]["rotation_deg"] == 90


@pytest.mark.parametrize("change", [
    "self_intersecting", "coordinate", "quantity", "total_quantity", "duplicate_id",
    "blank_id", "rotations", "sheet_interior", "nonfinite", "metadata", "expanded_vertices",
])
def test_structured_input_errors(change):
    request = job()
    part = request["parts"][0]
    if change == "self_intersecting":
        part["outline_mm"] = [[0, 0], [10, 10], [0, 10], [10, 0]]
    if change == "coordinate":
        part["outline_mm"][0][0] = 1_000_001
    if change == "quantity":
        part["quantity"] = True
    if change in {"total_quantity", "duplicate_id"}:
        request["parts"].append({**part, "part_id": "rect" if change == "duplicate_id" else "second", "quantity": 256})
    if change == "blank_id":
        part["part_id"] = " "
    if change == "rotations":
        part["allowed_rotations"] = [False, 90]
    if change == "sheet_interior":
        request["edge_margin_mm"] = 60
    if change == "metadata":
        part["area_mm2"] = 1000
    if change == "expanded_vertices":
        part["outline_mm"] = [[0, 0]] * 257
        part["quantity"] = 256
    if change == "nonfinite":
        response = client.post(endpoint, content='{"part_spacing_mm":1e999}', headers={"Content-Type": "application/json"})
    else:
        response = client.post(endpoint, json=request)
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "invalid_request"
    assert payload["issues"][0]["location"][0] == "body"
    if change == "self_intersecting":
        assert "Part rect: Nonadjacent polygon edges" in payload["issues"][0]["message"]


def test_request_size_limit_before_read_and_during_streaming():
    documented = client.post(endpoint, content=b"a" * (MAX_REQUEST_BYTES + 1))
    assert documented.status_code == 413
    assert documented.json()["code"] == "invalid_request"

    async def send():
        async def body():
            yield b" " * MAX_REQUEST_BYTES
            yield b" "
            pytest.fail("The endpoint continued reading a request beyond the limit.")

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as session:
            return await session.post(endpoint, content=body(), headers={"Content-Type": "application/json"})

    streamed = asyncio.run(send())
    assert streamed.status_code == 413
    assert streamed.json() == documented.json()


def test_invalid_solver_result_is_an_internal_error(monkeypatch):
    request = job(quantity=2)
    outline = request["parts"][0]["outline_mm"]
    layout = offcut_engine.Layout([
        offcut_engine.Placement("rect", f"rect:{index}", 0, 0, 0, outline)
        for index in (1, 2)
    ], [])
    monkeypatch.setattr(offcut_engine, "solve_shelves", lambda *_: layout)
    response = client.post(endpoint, json=request)
    assert response.status_code == 500
    failure = response.json()
    assert failure["code"] == "layout_validation_failed"
    assert {"code": "overlap", "instance_ids": ["rect:1", "rect:2"],
            "required_mm": None, "measured_mm": None} in failure["violations"]
    assert failure["diagnostics"][0]["placements"][0]["outline_mm"] == outline
    assert "metrics" not in failure
