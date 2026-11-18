from collections.abc import Iterator
from io import StringIO
from math import isfinite
from typing import Literal

import ezdxf
import offcut_engine
from ezdxf.document import Drawing
from ezdxf.entities import LWPolyline
from ezdxf.filemanagement import dxf_stream_info
from ezdxf.lldxf.const import DXFError
from ezdxf.lldxf.tagger import ascii_tags_loader
from ezdxf.lldxf.types import DXFTag

from .inspection import Inspection, Point

Units = Literal["mm", "in"]
ImportErrorCode = Literal[
    "invalid_dxf",
    "unsupported_entity",
    "unsupported_geometry",
    "multiple_outlines",
    "missing_units",
    "unsupported_units",
    "invalid_polygon",
    "file_too_large",
    "geometry_limit_exceeded",
]
MAX_DXF_BYTES = 5 * 1024 * 1024
MAX_DXF_RECORDS = 10_000
MAX_DXF_TAGS = 150_000
UNIT_CODES: dict[int, Units] = {ezdxf.units.MM: "mm", ezdxf.units.IN: "in"}
MM_PER_UNIT: dict[Units, float] = {"mm": 1.0, "in": 25.4}


class DxfImportError(ValueError):
    def __init__(self, code: ImportErrorCode, message: str, **details: str | int | list[str]):
        super().__init__(message)
        self.code = code
        self.details = details


class ImportedOutline(Inspection):
    source_units: Literal["mm", "in", "unitless"]
    resolved_units: Units
    mm_per_source_unit: float
    outline_mm: list[tuple[float, float]]
    source_origin_mm: Point
    translation_mm: Point
    width_mm: float
    height_mm: float
    warnings: list[str]


def _bounded_tags(stream: StringIO) -> Iterator[DXFTag]:
    records = 0
    record_type = ""
    handle = ""
    sections: set[str] = set()
    section_name_pending = False
    for count, tag in enumerate(ascii_tags_loader(stream), start=1):
        if section_name_pending:
            if tag.code != 2 or tag.value in sections:
                raise DxfImportError("invalid_dxf", "The drawing contains a missing or duplicate DXF section name.")
            sections.add(tag.value)
            section_name_pending = False
        if tag.code == 0:
            records += 1
            record_type = tag.value
            handle = ""
            section_name_pending = record_type == "SECTION"
        if record_type == "EOF" and stream.read().strip():
            raise DxfImportError("invalid_dxf", "The drawing has unexpected content after its EOF marker.")
        if record_type == "LWPOLYLINE":
            if tag.code == 5:
                handle = tag.value
            # ezdxf drops per-vertex Z values when loading an LWPOLYLINE.
            if tag.code == 30:
                raise DxfImportError(
                    "unsupported_geometry",
                    "LWPOLYLINE vertices must contain XY coordinates only.",
                    entity_handle=handle,
                )
        if count > MAX_DXF_TAGS or records > MAX_DXF_RECORDS:
            raise DxfImportError(
                "geometry_limit_exceeded",
                "The drawing exceeds the DXF record or tag limit. Export just the part outline.",
                max_records=MAX_DXF_RECORDS,
                max_tags=MAX_DXF_TAGS,
            )
        yield tag


def _read_drawing(data: bytes) -> Drawing:
    if len(data) > MAX_DXF_BYTES:
        raise DxfImportError("file_too_large", "The DXF file exceeds 5 MiB.")
    if data.startswith(b"AutoCAD Binary DXF\r\n\x1a\x00"):
        raise DxfImportError("invalid_dxf", "Binary DXF is unsupported. Export an ASCII DXF.")
    if b"\x00" in data:
        raise DxfImportError("invalid_dxf", "The file is not a valid ASCII DXF drawing.")
    try:
        # Header keys and code-page names are ASCII even in legacy DXF files.
        data = data.removeprefix(b"\xef\xbb\xbf")
        with StringIO(data.decode("latin-1"), newline=None) as header:
            encoding = dxf_stream_info(header).encoding
        with StringIO(data.decode(encoding), newline=None) as stream:
            return Drawing.load(_bounded_tags(stream))
    except DxfImportError:
        raise
    except (DXFError, ValueError, TypeError, LookupError, OverflowError, AttributeError) as error:
        raise DxfImportError("invalid_dxf", "The file is not a valid ASCII DXF drawing.") from error


def _select_outline(drawing: Drawing) -> LWPolyline:
    outlines = []
    unsupported: dict[str, str] = {}
    for entity in drawing.modelspace():
        entity_type = entity.dxftype()
        if entity_type == "LWPOLYLINE":
            outlines.append(entity)
        else:
            unsupported.setdefault(entity_type, entity.dxf.get("handle") or "")
    if unsupported:
        raise DxfImportError(
            "unsupported_entity",
            "Modelspace must contain only the part outline. Remove the unsupported entities.",
            entity_types=sorted(unsupported),
            entity_handles=[handle for handle in unsupported.values() if handle][:10],
        )
    if len(outlines) > 1:
        raise DxfImportError(
            "multiple_outlines",
            "Modelspace contains multiple outlines. Export one part without holes.",
            outline_count=len(outlines),
        )
    if not outlines:
        raise DxfImportError("unsupported_geometry", "Modelspace must contain a closed LWPOLYLINE.")
    return outlines[0]


def _resolve_units(drawing: Drawing, unit_choice: Units | None) -> tuple[str, Units]:
    code = drawing.header.get("$INSUNITS", 0)
    if code == 0:
        if unit_choice is None:
            raise DxfImportError(
                "missing_units",
                "The drawing has no insertion units. Choose millimetres or inches and retry.",
                allowed_units=["mm", "in"],
            )
        return "unitless", unit_choice
    if code not in UNIT_CODES:
        raise DxfImportError(
            "unsupported_units",
            "Only declared millimetres or inches are supported. Re-export the drawing in those units.",
            insunits=code,
        )
    declared = UNIT_CODES[code]
    if unit_choice is not None and unit_choice != declared:
        raise DxfImportError(
            "unsupported_units",
            "The units selection conflicts with the DXF. Omit the selection to use its declared units.",
            declared_units=declared,
        )
    return declared, declared


def import_outline(data: bytes, unit_choice: Units | None = None) -> ImportedOutline:
    drawing = _read_drawing(data)
    polyline = _select_outline(drawing)
    handle = polyline.dxf.handle
    if not polyline.closed:
        raise DxfImportError("unsupported_geometry", "Close the LWPOLYLINE before exporting.", entity_handle=handle)
    if tuple(polyline.dxf.extrusion) != (0, 0, 1) or polyline.dxf.elevation != 0 or polyline.dxf.thickness != 0:
        raise DxfImportError(
            "unsupported_geometry",
            "Use the XY plane with standard extrusion, zero elevation and zero thickness.",
            entity_handle=handle,
        )
    if len(polyline) > offcut_engine.MAX_VERTICES:
        raise DxfImportError(
            "geometry_limit_exceeded",
            f"Use at most {offcut_engine.MAX_VERTICES} vertices, including any repeated closing vertex.",
            entity_handle=handle,
            max_vertices=offcut_engine.MAX_VERTICES,
        )
    if polyline.dxf.const_width != 0 or any(
        start_width or end_width or bulge
        for _, _, start_width, end_width, bulge in polyline
    ):
        raise DxfImportError(
            "unsupported_geometry",
            "Use straight segments with zero bulge and zero polyline widths.",
            entity_handle=handle,
        )
    source_units, resolved_units = _resolve_units(drawing, unit_choice)
    factor = MM_PER_UNIT[resolved_units]
    points = [(float(x), float(y)) for x, y in polyline.get_points("xy")]
    if len(points) < 3:
        raise DxfImportError("invalid_polygon", "The outline requires at least three vertices.", entity_handle=handle)

    limit = offcut_engine.MAX_COORDINATE_MM
    if any(not isfinite(value) for point in points for value in point):
        raise DxfImportError("invalid_polygon", "Outline coordinates must be finite.", entity_handle=handle)
    origin_x, origin_y = (min(axis) for axis in zip(*points))
    origin_mm = Point(x=origin_x * factor, y=origin_y * factor)
    outline = [((x - origin_x) * factor, (y - origin_y) * factor) for x, y in points]
    if (
        any(abs(value * factor) > limit for point in points for value in point)
        or any(value > limit for point in outline for value in point)
    ):
        raise DxfImportError(
            "geometry_limit_exceeded",
            f"Source and local coordinates must fit within ±{limit:g} mm.",
            entity_handle=handle,
            max_coordinate_mm=int(limit),
        )
    if points[0] != points[-1] and outline[0] == outline[-1]:
        raise DxfImportError(
            "invalid_polygon",
            "Distinct closing coordinates collapse at millimetre precision.",
            entity_handle=handle,
        )
    try:
        inspection = Inspection.from_native(offcut_engine.inspect_polygon(outline))
    except ValueError as error:
        raise DxfImportError("invalid_polygon", str(error), entity_handle=handle) from error

    bounds = inspection.bounds_mm
    return ImportedOutline(
        **inspection.model_dump(),
        source_units=source_units,
        resolved_units=resolved_units,
        mm_per_source_unit=factor,
        outline_mm=outline[:inspection.vertex_count],
        source_origin_mm=origin_mm,
        translation_mm=Point(x=-origin_mm.x, y=-origin_mm.y),
        width_mm=bounds.max.x - bounds.min.x,
        height_mm=bounds.max.y - bounds.min.y,
        warnings=[],
    )
