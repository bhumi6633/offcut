from typing import Literal

import offcut_engine
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from .database import PersistenceError, persistence_error, transaction, unavailable
from .jobs import router as jobs_router
from . import completions
from .remnants import router as remnants_router
from .runs import router as runs_router
from .stock import router as stock_router
from .stock_comparisons import router as stock_comparisons_router
from .exports import router as exports_router
from .errors import ValidationError, ValidationIssue
from .inspection import Inspection, PolygonVertices
from .nesting import router as nesting_router
from .operations import router as operations_router
from .parts import router as parts_router


class PolygonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vertices_mm: PolygonVertices


class Health(BaseModel):
    status: Literal["ready"] = "ready"


app = FastAPI(title="Offcut API", version="0.1.0")
app.include_router(parts_router)
app.include_router(nesting_router)
app.include_router(stock_router)
app.include_router(stock_comparisons_router)
app.include_router(jobs_router)
app.include_router(runs_router)
app.include_router(remnants_router)
app.include_router(operations_router)
app.include_router(exports_router)
app.add_exception_handler(PersistenceError, persistence_error)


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


@app.get("/ready")
def ready() -> Health:
    with transaction() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        if revision != "0010_stock_comparisons":
            raise unavailable()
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
