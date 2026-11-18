from typing import Literal

from pydantic import BaseModel, ValidationError

from .database import PersistenceError
from .inspection import Bounds, Point, PolygonVertices


class StockRegion(BaseModel):
    schema_version: Literal[1] = 1
    coordinate_frame: Literal["stock_local_xy_mm_y_up"] = "stock_local_xy_mm_y_up"
    kind: Literal["rectangle", "polygon"]
    outline_mm: PolygonVertices | None = None
    bounds_mm: Bounds
    area_mm2: float
    parent_origin_mm: Point | None = None


def stock_region(stock) -> StockRegion:
    kind = stock["geometry_kind"]
    try:
        if kind == "polygon":
            geometry = stock["geometry"]
            origin = stock["parent_origin_mm"]
            if geometry["schema_version"] != 1 or not geometry["outer"] or origin is None:
                raise ValueError("No supported local geometry or parent alignment.")
            return StockRegion(
                kind=kind, outline_mm=geometry["outer"], bounds_mm=stock["bounds_mm"],
                area_mm2=stock["net_area_mm2"], parent_origin_mm=origin,
            )
        return StockRegion(kind=kind, bounds_mm=stock["bounds_mm"], area_mm2=stock["net_area_mm2"])
    except (ValueError, KeyError, TypeError, ValidationError) as error:
        raise PersistenceError(409, "unsupported_stock", "The saved stock has unsupported outline or alignment data.") from error
