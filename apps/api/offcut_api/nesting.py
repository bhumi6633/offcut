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
                    raise HTTPException(413, "Request exceeds 512 KiB.")
                return message

            length = request.headers.get("content-length")
            if length is not None:
                if not length.isascii() or not length.isdecimal() or len(length) > 20:
                    return invalid_request(400, "Invalid Content-Length header.")
                if int(length) > MAX_REQUEST_BYTES:
                    return invalid_request(413, "Request exceeds 512 KiB.")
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
    reason: Literal["exceeds_sheet_bounds", "not_placed_by_baseline", "not_placed_by_contour", "not_placed_by_search"]


class Metrics(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    requested_count: int
    placed_count: int
    unplaced_count: int
    placed_area_mm2: float
    sheet_area_mm2: float
    utilization_percent: float
    unoccupied_area_mm2: float


DiagnosticId = Annotated[str, Field(max_length=256, pattern=r"^[^\x00]*$")]
DiagnosticPoint = tuple[
    Annotated[float, Field(ge=-3e6, le=3e6, allow_inf_nan=False)],
    Annotated[float, Field(ge=-3e6, le=3e6, allow_inf_nan=False)],
]


class Violation(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: Annotated[str, Field(max_length=64)]
    instance_ids: Annotated[list[DiagnosticId], Field(max_length=256)]
    required_mm: Annotated[float, Field(ge=0, le=1e6, allow_inf_nan=False)] | None = None
    measured_mm: Annotated[float, Field(ge=-3e6, le=3e6, allow_inf_nan=False)] | None = None


class DiagnosticPlacement(BaseModel):
    instance_id: DiagnosticId
    outline_mm: Annotated[list[DiagnosticPoint], Field(min_length=3, max_length=1024)]


class PlacementDiagnostics(BaseModel):
    algorithm: Literal["shelf_baseline_v1", "contour_candidate_v1", "contour_stock_v2"]
    sheet: Sheet
    stock_outline_mm: Annotated[list[DiagnosticPoint], Field(max_length=1024)]
    placements: Annotated[list[DiagnosticPlacement], Field(max_length=32)]
    violations: Annotated[list[Violation], Field(min_length=1, max_length=64)]
    violations_truncated: bool
    preview_truncated: bool

    @model_validator(mode="after")
    def bound_preview(self):
        if sum(len(item.outline_mm) for item in self.placements) > 2048:
            raise ValueError("Placement preview exceeds its vertex limit.")
        return self


class ValidationFailure(BaseModel):
    code: Literal["layout_validation_failed"] = "layout_validation_failed"
    violations: Annotated[list[Violation], Field(min_length=1, max_length=64)]
    violations_truncated: bool = False
    diagnostics: Annotated[list[PlacementDiagnostics], Field(max_length=2)] = Field(default_factory=list)


class ResultData(BaseModel):
    sheet: Sheet
    status: Literal["complete", "partial", "empty"]
    validation_status: Literal["validated"] = "validated"
    placements: list[Placement]
    unplaced: list[Unplaced]
    metrics: Metrics
    solve_duration_ms: float
    validation_duration_ms: float


class SolveResponse(ResultData):
    algorithm: Literal["shelf_baseline_v1"] = "shelf_baseline_v1"


Algorithm = Literal["shelf_baseline_v1", "contour_candidate_v1"]


class ComparisonMetrics(Metrics):
    occupied_height_mm: float


class StrategyResponse(ResultData):
    algorithm: Algorithm
    metrics: ComparisonMetrics
    candidate_evaluations: int
    search_complete: bool
    stop_reason: Literal["completed", "geometry_limit", "evaluation_budget", "construction_budget", "deadline"]


class ComparisonChanges(BaseModel):
    utilization_percentage_points: float
    placed_area_mm2: float
    placed_count: int


class ComparisonResponse(BaseModel):
    shelf: StrategyResponse
    contour: StrategyResponse
    recommended_algorithm: Algorithm
    contour_minus_shelf: ComparisonChanges


router = APIRouter(prefix="/api/nesting", tags=["nesting"], route_class=BoundedNestingRoute)


def native_request(job: NestingRequest, stock_outline_mm=()) -> offcut_engine.NestingRequest:
    return offcut_engine.NestingRequest(
        job.sheet.width_mm, job.sheet.height_mm, job.edge_margin_mm, job.part_spacing_mm,
        [
            offcut_engine.NestingPart(part.part_id, part.outline_mm, part.quantity, 90 in part.allowed_rotations)
            for part in job.parts
        ],
        stock_outline_mm,
    )


def diagnostic_failure(sheet, stock_outline, *checks) -> ValidationFailure | None:
    groups = []
    for algorithm, validation in checks:
        if not validation.violations:
            continue
        issues = [Violation(
            code=issue.code, instance_ids=[identifier[:256].replace("\x00", "\ufffd") for identifier in issue.instance_ids],
            required_mm=issue.required_mm, measured_mm=issue.measured_mm,
        ) for issue in validation.violations]
        groups.append(PlacementDiagnostics(
            algorithm=algorithm, sheet=sheet, stock_outline_mm=list(stock_outline),
            placements=[DiagnosticPlacement(
                instance_id=item.instance_id.replace("\x00", "\ufffd"), outline_mm=[(point.x, point.y) for point in item.outline_mm],
            ) for item in validation.diagnostic_placements],
            violations=issues, violations_truncated=validation.violations_truncated,
            preview_truncated=validation.preview_truncated,
        ))
    if not groups:
        return None
    violations = [issue for group in groups for issue in group.violations]
    return ValidationFailure(
        violations=violations[:64], diagnostics=groups,
        violations_truncated=len(violations) > 64 or any(group.violations_truncated for group in groups),
    )


def validation_failure(sheet, stock_outline, *checks) -> JSONResponse | None:
    failure = diagnostic_failure(sheet, stock_outline, *checks)
    if failure is None:
        return None
    logger.error("Independent native layout validation failed: %s", sorted({issue.code for issue in failure.violations}))
    return JSONResponse(status_code=500, content=failure.model_dump())


def result_data(sheet: Sheet, layout: offcut_engine.Layout, validation: offcut_engine.LayoutValidation) -> ResultData:
    metrics = Metrics.model_validate(validation.metrics)
    status = "empty" if metrics.placed_count == 0 else "partial" if metrics.unplaced_count else "complete"
    return ResultData(
        sheet=sheet,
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


error_responses = {
    400: {"model": ValidationError, "description": "Malformed request"},
    413: {"model": ValidationError, "description": "Nesting request is too large"},
    422: {"model": ValidationError, "description": "Invalid nesting input"},
    500: {"model": ValidationFailure, "description": "Native layout failed independent validation"},
}


@router.post("/solve", response_model=SolveResponse, responses=error_responses)
def solve(job: NestingRequest) -> SolveResponse | JSONResponse:
    return compute_baseline(job)


def compute_baseline(job: NestingRequest, control=None) -> SolveResponse | JSONResponse:
    try:
        native = native_request(job)
        layout = offcut_engine.solve_shelves(native, control)
        validation = offcut_engine.validate_layout(native, layout)
    except ValueError as error:
        return invalid_request(422, str(error), "parts")
    failure = validation_failure(job.sheet, (), ("shelf_baseline_v1", validation))
    if failure is not None:
        return failure
    return SolveResponse(**result_data(job.sheet, layout, validation).model_dump())


def strategy(sheet: Sheet, result: offcut_engine.StrategyResult, algorithm: Algorithm) -> StrategyResponse:
    data = result_data(sheet, result.layout, result.validation)
    return StrategyResponse(
        **data.model_dump(exclude={"metrics"}),
        algorithm=algorithm,
        metrics=ComparisonMetrics.model_validate(result.validation.metrics),
        candidate_evaluations=result.candidate_evaluations,
        search_complete=result.search_complete,
        stop_reason=result.stop_reason,
    )


@router.post("/compare", response_model=ComparisonResponse, responses=error_responses)
def compare(job: NestingRequest) -> ComparisonResponse | JSONResponse:
    return compute_comparison(job)


def compute_comparison(job: NestingRequest, control=None) -> ComparisonResponse | JSONResponse:
    try:
        result = offcut_engine.compare_layouts(native_request(job), control) if control is not None else offcut_engine.compare_layouts(native_request(job))
    except ValueError as error:
        return invalid_request(422, str(error), "parts")
    failure = validation_failure(
        job.sheet, (), ("shelf_baseline_v1", result.shelf.validation), ("contour_candidate_v1", result.contour.validation),
    )
    if failure is not None:
        return failure

    shelf = strategy(job.sheet, result.shelf, "shelf_baseline_v1")
    contour = strategy(job.sheet, result.contour, "contour_candidate_v1")
    return comparison_result(shelf, contour, result.recommended_algorithm)


def comparison_result(shelf, contour, recommended_algorithm):
    return ComparisonResponse(
        shelf=shelf,
        contour=contour,
        recommended_algorithm=recommended_algorithm,
        contour_minus_shelf=ComparisonChanges(
            utilization_percentage_points=contour.metrics.utilization_percent - shelf.metrics.utilization_percent,
            placed_area_mm2=contour.metrics.placed_area_mm2 - shelf.metrics.placed_area_mm2,
            placed_count=contour.metrics.placed_count - shelf.metrics.placed_count,
        ),
    )
