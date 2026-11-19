"""Bounded in-memory formats for validated planning geometry."""

import csv
from io import StringIO
from xml.etree import ElementTree as ET

import ezdxf

from .layout_export import LayoutExport
from .runs import canonical_json

STOCK_LAYER = "OFFCUT_STOCK"
PART_LAYER = "OFFCUT_PARTS"
ANNOTATION_LAYER = "OFFCUT_ANNOTATION"
MAX_EXPORT_BYTES = 8 * 1024 * 1024
SVG_NS = "http://www.w3.org/2000/svg"


def current_text(model: LayoutExport) -> str:
    stock = model.context.current_stock
    return "Current stock " + (stock.status if stock else "not recorded")


def dxf_bytes(model: LayoutExport) -> bytes:
    document = ezdxf.new("R2013", units=ezdxf.units.MM)
    document.layers.new(STOCK_LAYER, dxfattribs={"color": 8})
    document.layers.new(PART_LAYER, dxfattribs={"color": 4})
    document.layers.new(ANNOTATION_LAYER, dxfattribs={"color": 7})
    bed = document.modelspace()
    bed.add_lwpolyline(model.stock.outline_mm, format="xy", close=True, dxfattribs={"layer": STOCK_LAYER})
    for placement in model.placements:
        bed.add_lwpolyline(placement.outline_mm, format="xy", close=True, dxfattribs={"layer": PART_LAYER})
    width, height = model.stock.bounds_mm.max.x, model.stock.bounds_mm.max.y
    text_size = max(1e-6, min(width, height) * 0.025)
    label = "Historical run" if model.context.historical else "Saved run"
    bed.add_text(
        f"Offcut planning geometry | {label} {model.run_id} | {current_text(model)}",
        height=text_size, dxfattribs={"layer": ANNOTATION_LAYER, "insert": (0, -2 * text_size)},
    )
    output = StringIO()
    document.write(output, fmt="asc")
    return output.getvalue().encode("utf-8")


def xml_text(text: str) -> str:
    return "".join(char for char in text if char in "\t\r\n" or
                   0x20 <= ord(char) <= 0xD7FF or 0xE000 <= ord(char) <= 0xFFFD or ord(char) >= 0x10000)


def polygon(parent, outline, **fields):
    return ET.SubElement(parent, "polygon", {
        "points": " ".join(f"{x!r},{y!r}" for x, y in outline),
        "vector-effect": "non-scaling-stroke", **fields,
    })


def svg_bytes(model: LayoutExport) -> bytes:
    width, height = model.stock.bounds_mm.max.x, model.stock.bounds_mm.max.y
    root = ET.Element("svg", {"xmlns": SVG_NS, "viewBox": "0 0 900 640", "role": "img"})
    ET.SubElement(root, "title").text = xml_text(model.job_name)
    ET.SubElement(root, "desc").text = "Validated planning layout. Printed dimensions depend on print scaling."
    ET.SubElement(root, "rect", {"width": "900", "height": "640", "fill": "#101719"})
    stock_view = ET.SubElement(root, "svg", {
        "x": "30", "y": "58", "width": "840", "height": "506",
        "viewBox": f"0 0 {width!r} {height!r}", "preserveAspectRatio": "xMidYMid meet",
    })
    cad = ET.SubElement(stock_view, "g", {"transform": f"translate(0 {height!r}) scale(1 -1)"})
    polygon(cad, model.stock.outline_mm, fill="#24484b", stroke="#99c5c9",
            **{"stroke-width": "2", "data-role": "stock"})
    names = {part.part_id: part.filename for part in model.parts}
    for placement in model.placements:
        item = polygon(cad, placement.outline_mm, fill="#346970", stroke="#74eeff",
                       **{"stroke-width": "1.5", "data-instance-id": xml_text(placement.instance_id)})
        ET.SubElement(item, "title").text = xml_text(placement.instance_id + " · " + names[placement.part_id])
    labels = [
        (34, f"Offcut planning geometry · {'Historical run' if model.context.historical else 'Saved run'}"),
        (592, f"Bounds {width:.8g} × {height:.8g} mm · Actual stock area {model.stock.area_mm2:.8g} mm² · "
              f"{model.metrics.utilization_percent:.6g}% utilization"),
        (617, f"{current_text(model)} · Printed dimensions depend on print scaling"),
    ]
    for y, label in labels:
        ET.SubElement(root, "text", {"x": "30", "y": str(y), "fill": "#e2edef",
                                     "font-family": "sans-serif", "font-size": "16"}).text = label
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def json_bytes(model: LayoutExport) -> bytes:
    return (canonical_json(model.model_dump(mode="json")) + "\n").encode("ascii")


def spreadsheet_text(value: str) -> str:
    formula_prefixes = "=+-@＝＋－＠"
    visible = value.lstrip(" \t\r\n\ufeff").lstrip()
    if value.startswith(("\t", "\r", "\n")) or (visible and visible[0] in formula_prefixes):
        return "'" + value
    return value


def csv_bytes(model: LayoutExport) -> bytes:
    output = StringIO(newline="")
    rows = csv.writer(output, lineterminator="\r\n")
    rows.writerow(("run_id", "stock_id", "part_id", "instance_id", "rotation_deg", "x_mm", "y_mm", "area_mm2"))
    for placement in model.placements:
        rows.writerow((
            model.run_id, model.stock.id or "", spreadsheet_text(placement.part_id),
            spreadsheet_text(placement.instance_id), placement.rotation_deg,
            placement.x_mm, placement.y_mm, placement.area_mm2,
        ))
    return output.getvalue().encode("utf-8")


FORMATS = {
    "dxf": ("application/dxf", dxf_bytes),
    "svg": ("image/svg+xml", svg_bytes),
    "json": ("application/json", json_bytes),
    "csv": ("text/csv", csv_bytes),
}
