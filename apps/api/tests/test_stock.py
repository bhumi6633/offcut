from uuid import uuid4

from fastapi.testclient import TestClient

from offcut_api.main import app

client = TestClient(app)


def stock_data(**overrides):
    return {
        "code": str(uuid4()),
        "grade": " s235 ",
        "thickness_mm": "1.250",
        "width_mm": 210,
        "height_mm": 130,
        "location": "Rack A",
        **overrides,
    }


def test_stock_lifecycle_and_revision(migrated_database):
    rack = f"Rack A {uuid4()}"
    data = stock_data(location=rack)
    response = client.post("/api/stock", json=data)
    assert response.status_code == 201
    stock = response.json()
    assert stock["grade"] == "S235"
    assert stock["thickness_mm"] == "1.250"
    assert stock["revision"] == 1
    endpoint = "/api/stock/" + stock["id"]
    assert client.get(endpoint).json() == stock
    filtered = client.get("/api/stock", params={
        "grade": "s235", "thickness_mm": "1.25", "location": rack.lower(), "status": "available",
    }).json()
    assert stock in filtered
    assert client.post("/api/stock", json=data).json()["code"] == "duplicate_stock_code"

    edit = client.put(endpoint, json={**data, "revision": 1, "width_mm": 200})
    assert edit.status_code == 200
    assert edit.json()["revision"] == 2 and edit.json()["width_mm"] == 200
    conflict = client.put(endpoint, json={**data, "revision": 1})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "revision_conflict"
    archived = client.post(endpoint + "/archive", json={"revision": 2})
    assert archived.json()["status"] == "archived"
    assert archived.json()["revision"] == 3


def test_stock_validation_and_unavailable_database(migrated_database, monkeypatch):
    for change in ({"thickness_mm": "1.2501"}, {"thickness_mm": "0"}, {"width_mm": 0}):
        assert client.post("/api/stock", json=stock_data(**change)).status_code == 422
    assert client.get("/api/stock/" + str(uuid4())).status_code == 404
    assert client.get("/ready").status_code == 200
    monkeypatch.delenv("OFFCUT_DATABASE_URL")
    assert client.get("/api/stock").status_code == 503
    assert client.get("/api/stock").json()["code"] == "database_unavailable"
    assert client.get("/health").status_code == 200
    assert client.get("/ready").json()["code"] == "database_unavailable"
    monkeypatch.setenv("OFFCUT_DATABASE_URL", "postgresql+psycopg://offcut@127.0.0.1:1/offcut_test_unreachable")
    assert client.get("/api/stock").status_code == 503


def test_rectangular_stock_has_geometry_and_no_lineage(migrated_database):
    response = client.post("/api/stock", json=stock_data(width_mm=100, height_mm=60))
    assert response.status_code == 201
    row = response.json()
    assert row["geometry_kind"] == "rectangle"
    assert row["net_area_mm2"] == 6000
    assert row["bounds_mm"] == {"min": {"x": 0, "y": 0}, "max": {"x": 100, "y": 60}}
    assert row["geometry"] is row["parent_stock_id"] is row["originating_run_id"] is row["completion_id"] is None
    assert row["id"] not in {item["id"] for item in client.get("/api/stock", params={"geometry_kind": "polygon"}).json()}
