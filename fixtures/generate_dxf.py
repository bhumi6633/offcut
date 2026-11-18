"""Regenerate the milestone 2 DXF fixtures with the locked API environment."""

from math import cos, sin, tau
from pathlib import Path

import ezdxf
import offcut_engine

OUTPUT = Path(__file__).resolve().parent / "dxf"
RECTANGLE = [(0, 0), (100, 0), (100, 60), (0, 60)]


def save(name, points=RECTANGLE, *, units=4, closed=True, format="xy", attributes=None, extra=None, binary=False):
    drawing = ezdxf.new("R2000", units=0 if units is None else units)
    if units is None:
        del drawing.header["$INSUNITS"]
    modelspace = drawing.modelspace()
    modelspace.add_lwpolyline(points, format=format, close=closed, dxfattribs=attributes)
    if extra is not None:
        extra(modelspace)
    drawing.saveas(OUTPUT / f"{name}.dxf", fmt="bin" if binary else "asc")


def main():
    OUTPUT.mkdir(exist_ok=True)
    ezdxf.options.write_fixed_meta_data_for_testing = True
    save("rectangle")
    save("remnant_arm", [(0, 0), (100, 0), (100, 40), (0, 40)])
    save("interlocking_a", [(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)])
    save("interlocking_b", [(0, 0), (60, 0), (60, 60), (0, 60)])
    save("translated", [(x - 17, y + 215) for x, y in RECTANGLE])
    save("concave", [(0, 0), (40, 0), (40, 10), (10, 10), (10, 30), (0, 30)])
    save("reversed", RECTANGLE[::-1])
    save("repeated_close", [*RECTANGLE, RECTANGLE[0]])
    save("inches", [(0, 0), (4, 0), (4, 2), (0, 2)], units=1)
    save("unitless", units=0)
    save("missing_units", units=None)
    save("open", closed=False)
    save("self_intersecting", [(0, 0), (100, 60), (0, 60), (100, 0)])
    save("degenerate", [(0, 0), (50, 0), (100, 0)])
    save("disjoint", extra=lambda space: space.add_lwpolyline(
        [(x + 200, y) for x, y in RECTANGLE], close=True,
    ))
    save("nested", extra=lambda space: space.add_lwpolyline(
        [(10, 10), (20, 10), (20, 20), (10, 20)], close=True,
    ))
    save("bulged", [(x, y, 0.25 if index == 0 else 0) for index, (x, y) in enumerate(RECTANGLE)], format="xyb")
    save("unsupported_entity", extra=lambda space: space.add_circle((20, 20), radius=5))
    save("unsupported_units", units=6)
    save("extrusion", attributes={"extrusion": (0, 0, -1)})
    save("elevation", attributes={"elevation": 2})
    save("width", attributes={"const_width": 1})
    save("vertex_width", [(x, y, 1) for x, y in RECTANGLE], format="xys", attributes={"const_width": 0})
    save("binary", binary=True)
    count = offcut_engine.MAX_VERTICES + 1
    save("too_many_vertices", [(cos(tau * i / count), sin(tau * i / count)) for i in range(count)])
    save("coordinate_limit", [(-900000, 0), (900000, 0), (900000, 10), (-900000, 10)])
    (OUTPUT / "malformed.dxf").write_bytes(b"This is not a DXF drawing.\n")


if __name__ == "__main__":
    main()
