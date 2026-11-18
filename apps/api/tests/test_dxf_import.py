from importlib.machinery import ExtensionFileLoader
from pathlib import Path

import offcut_engine
import pytest

from offcut_api.dxf_import import DxfImportError, import_outline

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "dxf"
ABS_TOL = 1e-8


def fixture(name):
    return (FIXTURES / f"{name}.dxf").read_bytes()


@pytest.mark.parametrize(
    ("name", "width", "height", "area", "vertices"),
    [
        ("rectangle", 100, 60, 6000, 4),
        ("translated", 100, 60, 6000, 4),
        ("reversed", 100, 60, 6000, 4),
        ("repeated_close", 100, 60, 6000, 4),
        ("concave", 40, 30, 600, 6),
        ("inches", 101.6, 50.8, 5161.28, 4),
    ],
)
def test_measurements(name, width, height, area, vertices):
    assert isinstance(offcut_engine.__spec__.loader, ExtensionFileLoader)
    part = import_outline(fixture(name))
    assert part.width_mm == pytest.approx(width, abs=ABS_TOL, rel=0)
    assert part.height_mm == pytest.approx(height, abs=ABS_TOL, rel=0)
    assert part.area_mm2 == pytest.approx(area, abs=ABS_TOL, rel=0)
    assert part.vertex_count == len(part.outline_mm) == vertices
    assert (part.bounds_mm.min.x, part.bounds_mm.min.y) == pytest.approx((0, 0), abs=ABS_TOL, rel=0)
    assert part.source_units == part.resolved_units == ("in" if name == "inches" else "mm")
    assert part.mm_per_source_unit == (25.4 if name == "inches" else 1)
    assert part.warnings == []


def test_normalization_preserves_coordinates_order_and_records_translation():
    rectangle = import_outline(fixture("rectangle"))
    translated = import_outline(fixture("translated"))
    reversed_outline = import_outline(fixture("reversed"))

    assert translated.outline_mm == rectangle.outline_mm
    assert reversed_outline.outline_mm == rectangle.outline_mm[::-1]
    assert translated.source_origin_mm.model_dump() == {"x": -17, "y": 215}
    assert translated.translation_mm.model_dump() == {"x": 17, "y": -215}


@pytest.mark.parametrize("name", ["unitless", "missing_units"])
def test_unitless_requires_an_explicit_choice(name):
    data = fixture(name)
    with pytest.raises(DxfImportError) as error:
        import_outline(data)
    assert error.value.code == "missing_units"

    for choice, width in [("mm", 100), ("in", 2540)]:
        part = import_outline(data, choice)
        assert part.source_units == "unitless"
        assert part.resolved_units == choice
        assert part.width_mm == pytest.approx(width, abs=ABS_TOL, rel=0)


def test_explicit_choice_cannot_override_declared_units():
    with pytest.raises(DxfImportError) as error:
        import_outline(fixture("inches"), "mm")
    assert error.value.code == "unsupported_units"
    assert error.value.details == {"declared_units": "in"}


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("malformed", "invalid_dxf"),
        ("binary", "invalid_dxf"),
        ("open", "unsupported_geometry"),
        ("self_intersecting", "invalid_polygon"),
        ("degenerate", "invalid_polygon"),
        ("disjoint", "multiple_outlines"),
        ("nested", "multiple_outlines"),
        ("bulged", "unsupported_geometry"),
        ("unsupported_entity", "unsupported_entity"),
        ("unsupported_units", "unsupported_units"),
        ("extrusion", "unsupported_geometry"),
        ("elevation", "unsupported_geometry"),
        ("width", "unsupported_geometry"),
        ("vertex_width", "unsupported_geometry"),
        ("too_many_vertices", "geometry_limit_exceeded"),
        ("coordinate_limit", "geometry_limit_exceeded"),
    ],
)
def test_rejected_drawings(name, code):
    with pytest.raises(DxfImportError) as error:
        import_outline(fixture(name))
    assert error.value.code == code
    assert str(error.value)
    if name == "unsupported_entity":
        assert error.value.details["entity_types"] == ["CIRCLE"]
        assert error.value.details["entity_handles"]
    if name == "self_intersecting":
        assert "intersect or touch" in str(error.value)
        assert error.value.details["entity_handle"]


def test_rejects_vertex_z_discarded_by_ezdxf():
    prefix, outline = fixture("rectangle").split(b"AcDbPolyline\n", 1)
    data = prefix + b"AcDbPolyline\n" + outline.replace(b" 20\n0.0\n", b" 20\n0.0\n 30\n1.0\n", 1)
    assert data != fixture("rectangle")
    with pytest.raises(DxfImportError) as error:
        import_outline(data)
    assert error.value.code == "unsupported_geometry"


def test_rejects_excessive_document_records():
    prefix, entities = fixture("rectangle").split(b"  2\nENTITIES\n", 1)
    data = prefix + b"  2\nENTITIES\n" + b"  0\nLINE\n" * 10_001 + entities

    with pytest.raises(DxfImportError) as error:
        import_outline(data)
    assert error.value.code == "geometry_limit_exceeded"
    assert error.value.details["max_records"] == 10_000


def test_rejects_duplicate_entities_section():
    prefix, entities = fixture("rectangle").split(b"  2\nENTITIES\n", 1)
    data = prefix + b"  2\nENTITIES\n  0\nENDSEC\n  0\nSECTION\n  2\nENTITIES\n" + entities

    with pytest.raises(DxfImportError) as error:
        import_outline(data)
    assert error.value.code == "invalid_dxf"
