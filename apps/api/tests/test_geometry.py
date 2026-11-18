import json
from importlib.machinery import ExtensionFileLoader
from pathlib import Path

import offcut_engine
import pytest
from fastapi.testclient import TestClient

from offcut_api.main import app

client = TestClient(app)
fixtures = Path(__file__).resolve().parents[3] / "fixtures"
endpoint = "/api/geometry/inspect"


def test_health():
    assert client.get("/health").json() == {"status": "ready"}


@pytest.mark.parametrize(
    ("fixture", "area", "width", "height", "count"),
    [("rectangle", 6000, 100, 60, 4), ("concave", 600, 40, 30, 6)],
)
def test_inspect_compiled_extension(fixture, area, width, height, count):
    assert isinstance(offcut_engine.__spec__.loader, ExtensionFileLoader)
    payload = json.loads((fixtures / f"{fixture}.json").read_text())
    response = client.post(endpoint, json=payload)

    assert response.status_code == 200
    assert response.json() == {
        "area_mm2": area,
        "bounds_mm": {"min": {"x": 0, "y": 0}, "max": {"x": width, "y": height}},
        "vertex_count": count,
    }


def test_self_intersection_returns_geometry_error():
    response = client.post(endpoint, json={"vertices_mm": [[0, 0], [5, 5], [0, 5], [5, 0]]})

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_geometry",
        "issues": [{
            "location": ["body", "vertices_mm"],
            "message": "Nonadjacent polygon edges intersect or touch.",
        }],
    }


@pytest.mark.parametrize(
    "body",
    [
        '{"vertices_mm": [[0, 0], [1, 0], [0, NaN]]}',
        '{"vertices_mm": [[0, 0], [1, 0], [0, 1e999]]}',
        '{"vertices_mm": [[0, 0], [true, 0], [0, 1]]}',
        '{"vertices_mm": [[0, 0], [1, 0], [0, "1"]]}',
        '{"vertices_mm": [[0, 0], [1, 0]], "holes": []}',
        json.dumps({"vertices_mm": [[0, 0]] * (offcut_engine.MAX_VERTICES + 1)}),
        '{"vertices_mm":',
    ],
)
def test_invalid_request_returns_documented_error(body):
    response = client.post(endpoint, content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "invalid_request"
    assert payload["issues"][0]["location"][0] == "body"
    assert payload["issues"][0]["message"]
