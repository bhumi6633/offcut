import json
from pathlib import Path
from types import SimpleNamespace

import offcut_engine
import pytest
from fastapi.testclient import TestClient

from offcut_api.main import app

client = TestClient(app)
fixtures = Path(__file__).resolve().parents[3] / "fixtures"


def job(name):
    return json.loads((fixtures / "nesting" / f"{name}.json").read_text())


def test_interlocking_import_and_comparison():
    body = job("interlocking")
    for part, name in zip(body["parts"], ("interlocking_a", "interlocking_b"), strict=True):
        path = fixtures / "dxf" / f"{name}.dxf"
        imported = client.post("/api/parts/import-dxf", files={"file": (path.name, path.read_bytes())})
        assert imported.status_code == 200
        assert imported.json()["outline_mm"] == part["outline_mm"]
        part["outline_mm"] = imported.json()["outline_mm"]
    response = client.post("/api/nesting/compare", json=body)
    assert response.status_code == 200
    result = response.json()
    assert result["shelf"]["validation_status"] == result["contour"]["validation_status"] == "validated"
    assert result["shelf"]["metrics"]["placed_area_mm2"] == 6400
    assert result["contour"]["metrics"]["placed_area_mm2"] == 10000
    assert result["contour"]["metrics"]["utilization_percent"] == 100
    assert result["contour"]["metrics"]["occupied_height_mm"] == 100
    assert result["contour"]["placements"][1]["outline_mm"] == [[40, 40], [100, 40], [100, 100], [40, 100]]
    assert result["contour_minus_shelf"] == {
        "utilization_percentage_points": 36, "placed_area_mm2": 3600, "placed_count": 1,
    }
    assert result["recommended_algorithm"] == "contour_candidate_v1"


@pytest.mark.parametrize(("fixture", "reason"), [
    ("exact_tie", "completed"),
    ("spacing_partial", "completed"),
    ("geometry_limit", "geometry_limit"),
    ("rotation_only", "completed"),
])
def test_ties_and_limits_recommend_the_valid_shelf(fixture, reason):
    request = job(fixture)
    response = client.post("/api/nesting/compare", json=request)
    assert response.status_code == 200
    payload = response.json()
    assert payload["recommended_algorithm"] == "shelf_baseline_v1"
    assert payload["contour"]["stop_reason"] == reason
    assert payload["contour"]["search_complete"] == (reason == "completed")
    baseline = client.post("/api/nesting/solve", json=request).json()
    assert baseline["algorithm"] == "shelf_baseline_v1"
    assert "stop_reason" not in baseline
    assert "occupied_height_mm" not in baseline["metrics"]
    assert baseline["placements"] == payload["shelf"]["placements"]


@pytest.mark.parametrize("route", ["solve", "compare"])
def test_quantization_collapse_returns_actionable_input_error(route):
    request = job("exact_tie")
    request["parts"][0]["outline_mm"] = [[0, 0], [1, 0], [1, 2e-7], [0, 2e-7]]
    response = client.post(f"/api/nesting/{route}", json=request)
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert "contour precision" in response.json()["issues"][0]["message"]


def test_comparison_never_returns_corrupted_strategy_as_valid(monkeypatch):
    empty = SimpleNamespace(validation=SimpleNamespace(violations=[]))
    issue = SimpleNamespace(code="overlap", instance_ids=["A:1", "B:1"], required_mm=None, measured_mm=None)
    corrupted = SimpleNamespace(validation=SimpleNamespace(violations=[issue], diagnostic_placements=[],
                                                           violations_truncated=False, preview_truncated=False))
    monkeypatch.setattr(offcut_engine, "compare_layouts", lambda _: SimpleNamespace(shelf=empty, contour=corrupted))
    response = client.post("/api/nesting/compare", json=job("interlocking"))
    assert response.status_code == 500
    assert response.json()["violations"] == [{"code": "overlap", "instance_ids": ["A:1", "B:1"],
                                               "required_mm": None, "measured_mm": None}]
