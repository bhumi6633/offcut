import offcut_engine
from pydantic import BaseModel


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
