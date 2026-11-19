from copy import deepcopy
from uuid import UUID

import pytest

from offcut_api.database import PersistenceError, transaction
from offcut_api.layout_export import build_export
from offcut_api.runs import read_run
from offcut_api.stock import read_stock
from test_irregular_stock import geometry_part, l_shaped_stock, second_job
from test_runs import create_run, registered_stock, saved_job


def export_fixture(*, polygon=False, empty=False):
    if polygon:
        _, _, _, stock = l_shaped_stock()
        job = second_job(stock)
        run = create_run(job)
    else:
        stock = registered_stock(width_mm=60, height_mm=100)
        part = geometry_part(100, 60)
        part["quantity"] = 2
        part["allowed_rotations"] = [0] if empty else [0, 90]
        part["part_id"] = "=cut,<panel>"
        part["filename"] = 'outline "A" <&>.dxf'
        job = saved_job(stock_id=stock["id"], name='<script>alert("x")</script>',
                        edge_margin_mm=0, parts=[part])
        run = create_run(job, "baseline")
    return job, run, stock


def read_export_data(job, run, stock):
    with transaction() as connection:
        return (
            read_run(connection, UUID(job["id"]), UUID(run["id"])),
            read_stock(connection, UUID(stock["id"])),
        )


def test_layout_export_reconstructs_rotation_and_reported_precision(migrated_database):
    job, run, stock = export_fixture()
    model = build_export(*read_export_data(job, run, stock))
    assert model.schema_version == 1
    assert model.snapshot_schema_version == 2
    assert model.coordinate_frame == "stock_local_xy_mm_y_up"
    assert model.stock.material.thickness_mm == "1.250"
    assert model.input_fingerprint == run["fingerprint"]
    assert model.placements[0].rotation_deg == 90
    assert model.placements[0].outline_mm == [tuple(p) for p in run["result"]["placements"][0]["outline_mm"]]
    assert model.metrics.occupied_height_mm == 100
    assert model.unplaced_quantities[0].quantity == 1
    assert model.timings.recorded_validation_ms == run["result"]["validation_duration_ms"]
    assert model.timings.export_validation_ms >= 0


def test_layout_export_uses_actual_irregular_stock(migrated_database):
    model = build_export(*read_export_data(*export_fixture(polygon=True)))
    assert model.stock.kind == "polygon"
    assert len(model.stock.outline_mm) == 6
    assert model.stock.area_mm2 == 6400
    assert model.metrics.utilization_percent == 62.5


@pytest.mark.parametrize(("field", "code"), [
    ("snapshot_version", "unsupported_export_version"),
    ("stock_version", "unsupported_export_version"),
    ("outline", "invalid_saved_layout"),
    ("metrics", "invalid_saved_layout"),
    ("input", "invalid_saved_layout"),
])
def test_corrupt_saved_export_is_rejected(migrated_database, field, code):
    source, stock = read_export_data(*export_fixture())
    run = deepcopy(dict(source))
    if field == "snapshot_version":
        run["snapshot"]["schema_version"] = 99
    elif field == "stock_version":
        run["snapshot"]["stock"]["region"]["schema_version"] = 99
    elif field == "outline":
        run["result"]["placements"][0]["outline_mm"][0][0] += 1
    elif field == "metrics":
        run["result"]["metrics"]["placed_area_mm2"] += 1
    else:
        run["snapshot"]["inputs"]["part_spacing_mm"] = 10
    with pytest.raises(PersistenceError) as error:
        build_export(run, stock)
    assert error.value.code == code


def test_dxf_round_trip_preserves_units_layers_and_geometry(migrated_database):
    from io import StringIO
    import ezdxf
    from offcut_api.export_formats import ANNOTATION_LAYER, PART_LAYER, STOCK_LAYER, dxf_bytes

    model = build_export(*read_export_data(*export_fixture()))
    doc = ezdxf.read(StringIO(dxf_bytes(model).decode("utf-8")))
    assert doc.header["$INSUNITS"] == ezdxf.units.MM
    solids = list(doc.modelspace().query("LWPOLYLINE"))
    assert len(solids) == 2 and all(item.closed for item in solids)
    assert [item.dxf.layer for item in solids] == [STOCK_LAYER, PART_LAYER]
    assert list(solids[0].get_points("xy")) == model.stock.outline_mm
    assert list(solids[1].get_points("xy")) == model.placements[0].outline_mm
    assert doc.modelspace().query("TEXT").first.dxf.layer == ANNOTATION_LAYER
    assert len(doc.modelspace()) == 3


def test_svg_and_audit_formats_escape_labels_and_preserve_numbers(migrated_database):
    import csv
    import json
    from io import StringIO
    from xml.etree import ElementTree as ET
    from offcut_api.export_formats import SVG_NS, csv_bytes, json_bytes, svg_bytes

    model = build_export(*read_export_data(*export_fixture()))
    svg = svg_bytes(model)
    root = ET.fromstring(svg)
    tags = {"svg": SVG_NS}
    assert root.find("svg:title", tags).text == model.job_name
    assert b"<script>" not in svg
    assert root.find(".//svg:g", tags).attrib["transform"] == "translate(0 100.0) scale(1 -1)"
    item = root.findall(".//svg:polygon", tags)[1]
    assert item.attrib["data-instance-id"] == model.placements[0].instance_id
    assert item.attrib["points"] == " ".join(f"{x!r},{y!r}" for x, y in model.placements[0].outline_mm)
    rows = list(csv.DictReader(StringIO(csv_bytes(model).decode())))
    assert len(rows) == 1
    assert rows[0]["part_id"] == "'=cut,<panel>"
    assert rows[0]["instance_id"] == "'=cut,<panel>:1"
    assert rows[0]["rotation_deg"] == "90"
    assert float(rows[0]["area_mm2"]) == 6000
    audit = json.loads(json_bytes(model))
    assert audit["placements"][0]["part_id"] == "=cut,<panel>"
    assert audit["unplaced_quantities"] == [{"part_id": "=cut,<panel>", "reason": "not_placed_by_baseline", "quantity": 1}]
    assert "lease" not in audit


def test_empty_valid_export_keeps_stock_and_has_no_fake_placement_rows(migrated_database):
    import csv
    from io import StringIO
    from offcut_api.export_formats import csv_bytes

    model = build_export(*read_export_data(*export_fixture(empty=True)))
    assert model.layout_status == "empty"
    assert model.unplaced_quantities[0].quantity == 2
    assert model.stock.area_mm2 == 6000
    assert list(csv.DictReader(StringIO(csv_bytes(model).decode()))) == []


def url(job, run, format_name):
    return f"/api/jobs/{job['id']}/runs/{run['id']}/export/{format_name}"


def test_historical_download_geometry_and_http_contract(migrated_database):
    import re
    from uuid import uuid4
    from test_jobs import job_data
    from test_operations import client
    from test_stock import stock_data

    job, run, stock = export_fixture()
    original = client.get(url(job, run, "json")).json()
    stock_endpoint = f"/api/stock/{stock['id']}"
    assert client.put(stock_endpoint, json=stock_data(
        code=stock["code"], revision=1, width_mm=220, height_mm=180,
    )).status_code == 200
    assert client.post(stock_endpoint + "/archive", json={"revision": 2}).status_code == 200
    assert client.put(f"/api/jobs/{job['id']}", json=job_data(revision=1, stock_id=None)).status_code == 200
    archived = client.get(stock_endpoint).json()
    for extension, media in (("json", "application/json"), ("dxf", "application/dxf"),
                             ("svg", "image/svg+xml"), ("csv", "text/csv")):
        result = client.get(url(job, run, extension))
        assert result.status_code == 200, result.text
        assert result.headers["content-type"].startswith(media)
        assert re.fullmatch(r'attachment; filename="offcut-[a-f0-9-]+-shelf_baseline_v1-historical\.' + extension + '"',
                            result.headers["content-disposition"])
        assert result.headers["x-offcut-historical"] == "true"
        assert result.headers["x-offcut-current-stock"] == "archived"
        assert result.headers["x-content-type-options"] == "nosniff"
    current = client.get(url(job, run, "json")).json()
    assert current["context"] == {"historical": True, "current_stock": {"status": "archived", "revision": 3}}
    assert original["stock"] == current["stock"]
    assert original["placements"] == current["placements"]
    assert original["input_fingerprint"] == current["input_fingerprint"]
    assert client.get(stock_endpoint).json() == archived
    assert client.get(f"/api/jobs/{job['id']}/runs/{run['id']}").json()["snapshot"] == run["snapshot"]
    invalid = client.get(url(job, run, "gcode"))
    assert invalid.status_code == 422 and invalid.json()["code"] == "unsupported_export_format"
    absent = client.get(url(job, {"id": str(uuid4())}, "json"))
    assert absent.status_code == 404 and absent.json()["code"] == "not_found"


def test_comparison_export_uses_explicit_strategy_and_concave_layout(migrated_database):
    import json
    from io import StringIO
    from pathlib import Path
    import ezdxf
    from test_operations import client

    fixture = Path(__file__).resolve().parents[3] / "fixtures" / "nesting" / "interlocking.json"
    data = json.loads(fixture.read_text())
    data["parts"] = [{**part, "filename": part["part_id"] + ".dxf"} for part in data["parts"]]
    job = saved_job(**data)
    run = create_run(job)
    shelf = client.get(url(job, run, "json"), params={"algorithm": "shelf_baseline_v1"}).json()
    contour = client.get(url(job, run, "dxf"))
    assert shelf["metrics"]["placed_count"] == 1
    assert contour.status_code == 200
    shapes = list(ezdxf.read(StringIO(contour.text)).modelspace().query('LWPOLYLINE[layer=="OFFCUT_PARTS"]'))
    assert len(shapes) == 2
    assert len(shapes[0]) == 6
    assert set(shapes[1].get_points("xy")) == {(40, 40), (100, 40), (100, 100), (40, 100)}


def test_export_refuses_corrupt_data_as_structured_json(migrated_database, monkeypatch):
    from offcut_api import exports
    from test_operations import client

    job, run, _ = export_fixture()
    read = exports.read_run

    def corrupt(*args):
        saved = dict(read(*args))
        saved["result"]["placements"][0]["x_mm"] = 42
        return saved

    monkeypatch.setattr(exports, "read_run", corrupt)
    response = client.get(url(job, run, "dxf"))
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_saved_layout"
    assert "content-disposition" not in response.headers


def test_background_result_can_be_exported(migrated_database):
    from threading import Event
    from test_operations import client, submit_job
    from test_worker import owned, read
    from offcut_api.worker import run_attempt

    job, _, queued = submit_job()
    run_attempt(owned(queued), Event())
    operation = read(queued)
    response = client.get(url(job, {"id": operation["result_run_id"]}, "json"))
    assert response.status_code == 200
    assert response.json()["validation"]["status"] == "validated"
