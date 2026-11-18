import logging
from typing import Annotated, Literal

import offcut_engine
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from .errors import ValidationError, ValidationIssue
from .inspection import PolygonVertices

MAX_REQUEST_BYTES = 512 * 1024
PositiveDimension = Annotated[
    float, Field(strict=True, gt=0, le=offcut_engine.MAX_COORDINATE_MM, allow_inf_nan=False)
]
Gap = Annotated[
    float, Field(strict=True, ge=0, le=offcut_engine.MAX_COORDINATE_MM, allow_inf_nan=False)
]
logger = logging.getLogger(__name__)


def invalid_request(status: int, message: str, field: str | None = None) -> JSONResponse:
    location = ["body"] if field is None else ["body", field]
    error = ValidationError(
        code="invalid_request",
        issues=[ValidationIssue(location=location, message=message)],
    )
    return JSONResponse(status_code=status, content=error.model_dump())


class BoundedNestingRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > MAX_REQUEST_BYTES:
                    raise HTTPException(413, "Nesting request exceeds 512 KiB.")
                return message

            length = request.headers.get("content-length")
            if length is not None:
                if not length.isascii() or not length.isdecimal() or len(length) > 20:
                    return invalid_request(400, "Invalid Content-Length header.")
                if int(length) > MAX_REQUEST_BYTES:
                    return invalid_request(413, "Nesting request exceeds 512 KiB.")
            try:
                return await handler(Request(request.scope, receive))
            except HTTPException as error:
                if error.status_code in (400, 413):
                    return invalid_request(error.status_code, str(error.detail))
                raise

        return bounded


class Sheet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width_mm: PositiveDimension
    height_mm: PositiveDimension


class NestingPart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    part_id: str = Field(min_length=1, max_length=offcut_engine.MAX_PART_ID_LENGTH)
    outline_mm: PolygonVertices
    quantity: Annotated[int, Field(strict=True, gt=0, le=offcut_engine.MAX_INSTANCES)]
    allowed_rotations: list[StrictInt] = Field(
        min_length=1, max_length=2, description="Allowed values: [0] or [0, 90]."
    )

    @field_validator("part_id")
    @classmethod
    def part_id_is_nonblank(cls, value: str) -> str:
        if not value.strip() or len(value.encode("utf-8")) > offcut_engine.MAX_PART_ID_LENGTH:
            raise ValueError("Part ID must be nonblank and at most 64 UTF-8 bytes.")
        return value

    @field_validator("allowed_rotations")
    @classmethod
    def rotations_are_supported(cls, value: list[int]) -> list[int]:
        if value not in ([0], [0, 90]):
            raise ValueError("Allowed rotations must be [0] or [0, 90].")
        return value


class NestingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sheet: Sheet
    edge_margin_mm: Gap
    part_spacing_mm: Gap
    parts: list[NestingPart] = Field(min_length=1, max_length=offcut_engine.MAX_PART_TYPES)

    @model_validator(mode="after")
    def check_job_limits(self):
        if (
            2 * self.edge_margin_mm >= min(self.sheet.width_mm, self.sheet.height_mm)
            or self.sheet.width_mm * self.sheet.height_mm == 0
        ):
            raise ValueError("Use a positive representable sheet area and leave a positive interior after margin.")
        if len({part.part_id for part in self.parts}) != len(self.parts):
            raise ValueError("Part IDs must be unique.")
        if sum(part.quantity for part in self.parts) > offcut_engine.MAX_INSTANCES:
            raise ValueError("Request exceeds the limit of 256 total instances.")
        if (
            sum(len(part.outline_mm) for part in self.parts) > offcut_engine.MAX_INPUT_VERTICES
            or sum(len(part.outline_mm) * part.quantity for part in self.parts) > offcut_engine.MAX_EXPANDED_VERTICES
        ):
            raise ValueError("Request exceeds the total geometry vertex limit.")
        return self


class Instance(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    part_id: str
    instance_id: str


class Placement(Instance):
    rotation_deg: Literal[0, 90]
    x_mm: float
    y_mm: float
    outline_mm: list[tuple[float, float]]


class Unplaced(Instance):
    reason: Literal["exceeds_sheet_bounds", "not_placed_by_baseline"]


class Metrics(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    requested_count: int
    placed_count: int
    unplaced_count: int
    placed_area_mm2: float
    sheet_area_mm2: float
    utilization_percent: float
    unoccupied_area_mm2: float


class Violation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    instance_ids: list[str]


class ValidationFailure(BaseModel):
    code: Literal["layout_validation_failed"] = "layout_validation_failed"
    violations: list[Violation]


class SolveResponse(BaseModel):
    sheet: Sheet
    status: Literal["complete", "partial", "empty"]
    algorithm: Literal["shelf_baseline_v1"] = "shelf_baseline_v1"
    validation_status: Literal["validated"] = "validated"
    placements: list[Placement]
    unplaced: list[Unplaced]
    metrics: Metrics
    solve_duration_ms: float
    validation_duration_ms: float


router = APIRouter(prefix="/api/nesting", tags=["nesting"], route_class=BoundedNestingRoute)


@router.post(
    "/solve",
    response_model=SolveResponse,
    responses={
        400: {"model": ValidationError, "description": "Malformed request"},
        413: {"model": ValidationError, "description": "Nesting request is too large"},
        422: {"model": ValidationError, "description": "Invalid nesting input"},
        500: {"model": ValidationFailure, "description": "Native layout failed independent validation"},
    },
)
def solve(job: NestingRequest) -> SolveResponse | JSONResponse:
    try:
        native = offcut_engine.NestingRequest(
            job.sheet.width_mm, job.sheet.height_mm, job.edge_margin_mm, job.part_spacing_mm,
            [
                offcut_engine.NestingPart(part.part_id, part.outline_mm, part.quantity, 90 in part.allowed_rotations)
                for part in job.parts
            ],
        )
        layout = offcut_engine.solve_shelves(native)
        validation = offcut_engine.validate_layout(native, layout)
    except ValueError as error:
        return invalid_request(422, str(error), "parts")

    if validation.violations:
        failure = ValidationFailure(violations=[
            Violation.model_validate(issue) for issue in validation.violations
        ])
        logger.error("Independent native layout validation failed: %s", failure.violations)
        return JSONResponse(status_code=500, content=failure.model_dump())

    metrics = Metrics.model_validate(validation.metrics)
    status = "empty" if metrics.placed_count == 0 else "partial" if metrics.unplaced_count else "complete"
    return SolveResponse(
        sheet=job.sheet,
        status=status,
        placements=[
            Placement(
                part_id=placement.part_id,
                instance_id=placement.instance_id,
                rotation_deg=placement.rotation_deg,
                x_mm=placement.x_mm,
                y_mm=placement.y_mm,
                outline_mm=[(point.x, point.y) for point in placement.outline_mm],
            )
            for placement in layout.placements
        ],
        unplaced=[Unplaced.model_validate(item) for item in layout.unplaced],
        metrics=metrics,
        solve_duration_ms=layout.solve_duration_ms,
        validation_duration_ms=validation.validation_duration_ms,
    )
