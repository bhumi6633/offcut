from typing import Annotated, Literal

import offcut_engine
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .inspection import Inspection
from .parts import router as parts_router

Coordinate = Annotated[
    float,
    Field(
        strict=True,
        allow_inf_nan=False,
        ge=-offcut_engine.MAX_COORDINATE_MM,
        le=offcut_engine.MAX_COORDINATE_MM,
    ),
]


class PolygonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vertices_mm: list[tuple[Coordinate, Coordinate]] = Field(
        min_length=3,
        max_length=offcut_engine.MAX_VERTICES,
        description="Straight-edged outer ring, optionally closed by repeating the first pair.",
    )


class Health(BaseModel):
    status: Literal["ready"] = "ready"


class ValidationIssue(BaseModel):
    location: list[str | int]
    message: str


class ValidationError(BaseModel):
    code: Literal["invalid_request", "invalid_geometry"]
    issues: list[ValidationIssue]


app = FastAPI(title="Offcut API", version="0.1.0")
app.include_router(parts_router)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
    payload = ValidationError(
        code="invalid_request",
        issues=[
            ValidationIssue(location=issue["loc"], message=issue["msg"])
            for issue in error.errors()
        ],
    )
    return JSONResponse(status_code=422, content=payload.model_dump())


@app.get("/health")
def health() -> Health:
    return Health()


@app.post(
    "/api/geometry/inspect",
    response_model=Inspection,
    responses={422: {"model": ValidationError, "description": "Invalid request or polygon geometry"}},
)
def inspect_geometry(polygon: PolygonRequest) -> Inspection | JSONResponse:
    try:
        result = offcut_engine.inspect_polygon(polygon.vertices_mm)
    except ValueError as error:
        payload = ValidationError(
            code="invalid_geometry",
            issues=[ValidationIssue(location=["body", "vertices_mm"], message=str(error))],
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    return Inspection.from_native(result)
