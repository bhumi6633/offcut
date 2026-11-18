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
    data = stock_data()
    response = client.post("/api/stock", json=data)
    assert response.status_code == 201
    stock = response.json()
    assert stock["grade"] == "S235"
    assert stock["thickness_mm"] == "1.250"
    assert stock["revision"] == 1
    endpoint = "/api/stock/" + stock["id"]
    assert client.get(endpoint).json() == stock
    filtered = client.get("/api/stock", params={
        "grade": "s235", "thickness_mm": "1.25", "location": "rack a", "status": "available",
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
