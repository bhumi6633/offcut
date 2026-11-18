from typing import Annotated

import offcut_engine
from pydantic import BaseModel, Field

Coordinate = Annotated[
    float,
    Field(
        strict=True,
        allow_inf_nan=False,
        ge=-offcut_engine.MAX_COORDINATE_MM,
        le=offcut_engine.MAX_COORDINATE_MM,
    ),
]
PolygonVertices = Annotated[
    list[tuple[Coordinate, Coordinate]],
    Field(
        min_length=3, max_length=offcut_engine.MAX_VERTICES,
        description="Straight-edged outer ring, optionally closed by repeating the first pair.",
    ),
]


class Point(BaseModel):
    x: float
    y: float


class Bounds(BaseModel):
    min: Point
    max: Point


class Inspection(BaseModel):
    area_mm2: float
    bounds_mm: Bounds
    vertex_count: int

    @classmethod
    def from_native(cls, result: offcut_engine.Inspection) -> "Inspection":
        return cls(
            area_mm2=result.area_mm2,
            bounds_mm=Bounds(
                min=Point(x=result.bounds_mm.min.x, y=result.bounds_mm.min.y),
                max=Point(x=result.bounds_mm.max.x, y=result.bounds_mm.max.y),
            ),
            vertex_count=result.vertex_count,
        )
