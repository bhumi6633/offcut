"""An export payload derived only from an immutable, independently checked run."""

import hashlib
from math import isfinite
from typing import Literal
from uuid import UUID

import offcut_engine
from pydantic import BaseModel, ConfigDict, Field

from .database import PersistenceError
from .inspection import Bounds
from .jobs import ImportMetadata
from .nesting import ComparisonMetrics, NestingPart, NestingRequest, Placement, Unplaced
from .runs import canonical_json
from .stock_region import StockRegion
from .worker_validation import validate_result

ExportAlgorithm = Literal["shelf_baseline_v1", "contour_candidate_v1", "contour_stock_v2"]
LIMITATIONS = (
    "Planning geometry only. No toolpaths, kerf compensation, or machine instructions.",
    "Stock availability is current metadata and does not modify the recorded run.",
    "Printed SVG dimensions depend on print scaling.",
)


class ExactFields(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExportMaterial(ExactFields):
    id: UUID
    grade: str
    thickness_mm: str


class ExportSettings(ExactFields):
    mode: Literal["baseline", "comparison"]
    algorithms: list[ExportAlgorithm]
    precision: dict[Literal[
        "clipper2_version", "contour_ticks_per_mm", "polygon_distance_mm", "polygon_min_area_mm2",
        "layout_distance_mm", "intersection_area_mm2",
    ], float | str]
    contour_budget: dict[Literal[
        "candidate_evaluations", "candidate_constructions", "deadline_ms", "instances",
        "vertices_per_outline", "stock_vertex_limit", "sampled_stock_vertices", "fallback_grid_steps",
    ], int] | None


class PartMetadata(ExactFields):
    part_id: str
    filename: str
    import_metadata: ImportMetadata


class ExportPart(NestingPart):
    filename: str
    import_metadata: ImportMetadata
    area_mm2: float


class StockExport(StockRegion):
    id: UUID | None
    code: str | None
    revision: int | None
    outline_mm: list[tuple[float, float]]
    material: ExportMaterial


class ExportPlacement(Placement):
    area_mm2: float


class UnplacedQuantity(BaseModel):
    part_id: str
    reason: str
    quantity: int


class Timings(BaseModel):
    recorded_solve_ms: float
    recorded_validation_ms: float
    export_validation_ms: float


class ExportValidation(BaseModel):
    status: Literal["validated"] = "validated"
    method: Literal["offcut_native_polygon_layout_v2"] = "offcut_native_polygon_layout_v2"
    coordinate_tolerance_mm: float = 1e-9
    contour_ticks_per_mm: int = 1_000_000
    intersection_tolerance_mm2: float = 1e-12


class StockAvailability(BaseModel):
    status: Literal["available", "archived", "consumed"]
    revision: int


class ExportContext(BaseModel):
    historical: bool
    current_stock: StockAvailability | None


class LayoutExport(BaseModel):
    schema_version: Literal[1] = 1
    snapshot_schema_version: Literal[1, 2]
    units: Literal["mm"] = "mm"
    coordinate_frame: Literal["stock_local_xy_mm_y_up"] = "stock_local_xy_mm_y_up"
    job_id: UUID
    job_name: str
    job_revision: int
    run_id: UUID
    input_fingerprint: str
    algorithm: ExportAlgorithm
    settings: ExportSettings
    stock: StockExport
    edge_margin_mm: float
    part_spacing_mm: float
    parts: list[ExportPart]
    placements: list[ExportPlacement]
    unplaced: list[Unplaced]
    unplaced_quantities: list[UnplacedQuantity]
    metrics: ComparisonMetrics
    layout_status: Literal["complete", "partial", "empty"]
    timings: Timings
    stop_reason: str
    search_complete: bool
    candidate_evaluations: int
    validation: ExportValidation = Field(default_factory=ExportValidation)
    context: ExportContext
    limitations: tuple[str, ...] = LIMITATIONS


def rectangle_region(request):
    width = request.sheet.width_mm
    height = request.sheet.height_mm
    return StockRegion(
        kind="rectangle", bounds_mm=Bounds(
            min={"x": 0, "y": 0}, max={"x": width, "y": height},
        ), area_mm2=width * height,
    )


def export_stock(recorded, request, material, version):
    region = rectangle_region(request)
    if recorded is not None:
        if (recorded["width_mm"], recorded["height_mm"]) != (request.sheet.width_mm, request.sheet.height_mm):
            raise ValueError("Recorded dimensions disagree with the solve input.")
        if version == 2:
            region = StockRegion.model_validate(recorded["region"])
        elif "region" in recorded:
            raise ValueError("Version 1 stock must be rectangular.")
    min_point, max_point = region.bounds_mm.min, region.bounds_mm.max
    if ((min_point.x, min_point.y) != (0, 0) or
            (max_point.x, max_point.y) != (request.sheet.width_mm, request.sheet.height_mm)):
        raise ValueError("Stock bounds disagree with the saved stock-local frame.")
    if region.kind == "polygon" and (not region.outline_mm or region.parent_origin_mm is None):
        raise ValueError("Polygon stock requires a recorded outline and parent origin.")
    if region.kind == "rectangle" and (region.outline_mm is not None or region.parent_origin_mm is not None
                                        or region.area_mm2 != request.sheet.width_mm * request.sheet.height_mm):
        raise ValueError("Recorded rectangle has inconsistent shape or area.")
    outline = region.outline_mm or [(0, 0), (max_point.x, 0), (max_point.x, max_point.y), (0, max_point.y)]
    return StockExport(
        **region.model_dump(exclude={"outline_mm"}), outline_mm=outline, material=material,
        id=recorded["id"] if recorded else None, code=recorded["code"] if recorded else None,
        revision=recorded["revision"] if recorded else None,
    )


def build_export(run, current_stock, algorithm=None) -> LayoutExport:
    snapshot = run["snapshot"]
    if not isinstance(snapshot, dict):
        raise PersistenceError(422, "invalid_saved_layout", "The saved snapshot is not an object.")
    version = snapshot.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise PersistenceError(422, "unsupported_export_version", "This saved snapshot version cannot be exported.")
    recorded_stock = snapshot.get("stock")
    region = recorded_stock.get("region") if isinstance(recorded_stock, dict) else None
    if version == 2 and isinstance(region, dict) and region.get("schema_version") != 1:
        raise PersistenceError(422, "unsupported_export_version", "This saved stock geometry version cannot be exported.")
    try:
        return checked_export(run, current_stock, algorithm, snapshot, version)
    except (ValueError, KeyError, TypeError, AttributeError, RuntimeError) as error:
        raise PersistenceError(422, "invalid_saved_layout", "The saved geometry, settings, or metrics did not pass export validation.") from error


def checked_export(run, current_stock, algorithm, snapshot, version):
    request = NestingRequest.model_validate(snapshot["inputs"])
    settings = ExportSettings.model_validate(snapshot["settings"])
    job = snapshot["job"]
    recorded_stock = snapshot["stock"]
    if (UUID(job["id"]) != run["job_id"] or job["revision"] != run["job_revision"] or
            settings.mode != run["mode"] or
            (UUID(recorded_stock["id"]) if recorded_stock else None) != run["stock_id"] or
            (recorded_stock["revision"] if recorded_stock else None) != run["stock_revision"]):
        raise ValueError("Saved run references disagree with the snapshot.")
    fingerprint_stock = None if recorded_stock is None else {
        field: recorded_stock[field] for field in ("id", "revision", "region") if field in recorded_stock
    }
    fingerprint = hashlib.sha256(canonical_json({
        "schema_version": version, "inputs": snapshot["inputs"], "material": snapshot["material"],
        "stock": fingerprint_stock, "settings": snapshot["settings"],
    }).encode("ascii")).hexdigest()
    if fingerprint != run["fingerprint"]:
        raise ValueError("Fingerprint mismatch.")
    stock = export_stock(recorded_stock, request, ExportMaterial.model_validate(snapshot["material"]), version)
    recorded = run["result"]
    if "shelf" in recorded:
        alternatives = {recorded[key]["algorithm"]: recorded[key] for key in ("shelf", "contour")}
        choice = algorithm or recorded["recommended_algorithm"]
    else:
        alternatives = {recorded["algorithm"]: recorded}
        choice = algorithm or recorded["algorithm"]
    if set(settings.algorithms) != set(alternatives):
        raise ValueError("Recorded strategies disagree with expected strategies.")
    if choice not in alternatives:
        raise PersistenceError(422, "export_algorithm_unavailable", "This saved run does not contain the selected strategy.")
    if any(item["validation_status"] != "validated" for item in alternatives.values()):
        raise ValueError("Missing recorded validation.")
    verified = validate_result(snapshot, recorded)
    validated = verified if len(alternatives) == 1 else (
        verified.shelf if choice == "shelf_baseline_v1" else verified.contour
    )
    selected = alternatives[choice]

    metadata = [PartMetadata.model_validate(item) for item in snapshot["part_metadata"]]
    by_id = {part.part_id: part for part in metadata}
    if len(by_id) != len(metadata) or set(by_id) != {part.part_id for part in request.parts}:
        raise ValueError("Part metadata disagrees with source outlines.")
    parts, geometry = [], {}
    for part in sorted(request.parts, key=lambda item: item.part_id):
        measured = offcut_engine.inspect_polygon(part.outline_mm)
        geometry[part.part_id] = measured
        parts.append(ExportPart(**part.model_dump(), filename=by_id[part.part_id].filename,
                                import_metadata=by_id[part.part_id].import_metadata, area_mm2=measured.area_mm2))
    sources = {part.part_id: part for part in parts}
    placements = []
    for item in sorted(validated.placements, key=lambda row: (row.part_id, row.instance_id)):
        measured = geometry[item.part_id]
        low, high = measured.bounds_mm.min, measured.bounds_mm.max
        points = sources[item.part_id].outline_mm[:measured.vertex_count]
        if item.rotation_deg == 90:
            local = [(high.y - y, x - low.x) for x, y in points]
        else:
            local = [(x - low.x, y - low.y) for x, y in points]
        rebuilt = [(x + item.x_mm, y + item.y_mm) for x, y in local]
        placements.append(ExportPlacement(
            **item.model_dump(exclude={"outline_mm"}), outline_mm=rebuilt, area_mm2=measured.area_mm2,
        ))
    unplaced = sorted(validated.unplaced, key=lambda row: (row.part_id, row.instance_id))
    counts = {}
    for item in unplaced:
        key = item.part_id, item.reason
        counts[key] = counts.get(key, 0) + 1
    recorded_validation = selected["validation_duration_ms"]
    if not isfinite(recorded_validation) or recorded_validation < 0:
        raise ValueError("Invalid recorded validation time.")
    return LayoutExport(
        snapshot_schema_version=version, job_id=run["job_id"], job_name=job["name"],
        job_revision=run["job_revision"], run_id=run["id"], input_fingerprint=fingerprint, algorithm=choice,
        settings=settings, stock=stock, parts=parts, placements=placements, unplaced=unplaced,
        unplaced_quantities=[UnplacedQuantity(part_id=part, reason=reason, quantity=count)
                             for (part, reason), count in sorted(counts.items())],
        edge_margin_mm=request.edge_margin_mm, part_spacing_mm=request.part_spacing_mm,
        metrics=ComparisonMetrics(
            **validated.metrics.model_dump(exclude={"occupied_height_mm"}),
            occupied_height_mm=max((y for item in placements for _, y in item.outline_mm), default=0),
        ), layout_status=validated.status,
        timings=Timings(recorded_solve_ms=selected["solve_duration_ms"], recorded_validation_ms=recorded_validation,
                        export_validation_ms=validated.validation_duration_ms),
        stop_reason=selected.get("stop_reason", "completed"), search_complete=selected.get("search_complete", True),
        candidate_evaluations=selected.get("candidate_evaluations", 0),
        context=ExportContext(
            historical=bool(run["stale"]) or (current_stock is not None and (
                current_stock["status"] != "available" or current_stock["revision"] != run["stock_revision"]
            )),
            current_stock=StockAvailability(status=current_stock["status"], revision=current_stock["revision"])
            if current_stock else None,
        ),
    )
