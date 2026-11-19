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
