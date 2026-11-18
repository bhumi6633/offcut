from datetime import datetime
from math import isclose
from uuid import UUID, uuid4
from typing import Literal

import offcut_engine
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import text

from .database import PersistenceError, require_row, transaction
from .inspection import Bounds, PolygonVertices
from .nesting import Algorithm, BoundedNestingRoute, NestingRequest, native_request
from .runs import canonical_json, read_run
from .stock import StockStatus, read_stock
from .stock_region import StockRegion, stock_region

router = APIRouter(prefix="/api", tags=["remnants"], route_class=BoundedNestingRoute)
RemnantAlgorithm = Algorithm | Literal["contour_stock_v2"]
ENGINE_VERSION = "remnant_boolean_v1+clipper2_2.0.1"
MAX_PROPOSAL_BYTES = 4 * 1024 * 1024


class ProposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    algorithm: RemnantAlgorithm | None = None


class Component(BaseModel):
    component_id: str
    outer: list[tuple[float, float]]
    holes: list[list[tuple[float, float]]]
    hole_count: int
    area_mm2: float
    bounds_mm: Bounds


class Nominal(BaseModel):
    schema_version: int
    engine_version: str
    width_mm: float
    height_mm: float
    stock_outline_mm: PolygonVertices | None = None
    stock_area_mm2: float
    occupied_area_mm2: float
    remainder_area_mm2: float
    area_tolerance_mm2: float
    components: list[Component]
    placed_outlines_mm: list[list[tuple[float, float]]]


class Proposal(BaseModel):
    id: UUID
    job_id: UUID
    run_id: UUID
    parent_stock_id: UUID
    parent_revision: int
    parent_code: str
    parent_status: StockStatus
    parent_is_current: bool
    historical_run: bool
    input_fingerprint: str
    algorithm: RemnantAlgorithm
    calculation_version: int
    nominal: Nominal
    created_at: datetime


proposal_select = """
    SELECT p.*, r.job_id, COALESCE(r.snapshot->'stock'->>'code', stock.code) AS parent_code, stock.status AS parent_status,
        (p.parent_revision=stock.revision AND stock.status='available') AS parent_is_current,
        (r.stale_at_creation OR r.job_revision<>jobs.revision OR p.parent_revision<>stock.revision) AS historical_run
    FROM remnant_proposals p
    JOIN saved_runs r ON r.id=p.run_id
    JOIN jobs ON jobs.id=r.job_id
    JOIN stock ON stock.id=p.parent_stock_id
"""


def read_proposal(connection, proposal_id):
    return require_row(connection.execute(text(proposal_select + " WHERE p.id=:id"),
        {"id": proposal_id}).mappings().one_or_none(), "Remnant proposal")


def calculation_version(algorithm):
    return 2 if algorithm == "contour_stock_v2" else 1


def find_proposal(connection, run_id, algorithm):
    return connection.execute(text(proposal_select + """
        WHERE p.run_id=:run AND p.algorithm=:algorithm AND p.calculation_version=:version
    """), {"run": run_id, "algorithm": algorithm, "version": calculation_version(algorithm)}).mappings().one_or_none()


def require_current_parent(parent, expected_revision):
    if parent["status"] != "available":
        raise PersistenceError(409, "parent_unavailable", "The parent sheet is archived or consumed.")
    if parent["revision"] != expected_revision:
        raise PersistenceError(409, "revision_conflict", "The parent stock revision no longer matches the saved layout.")
    stock_region(parent)


def saved_layout(run, algorithm):
    result = run["result"]
    if run["mode"] == "comparison" and "contour" in result:
        choice = algorithm or result["recommended_algorithm"]
        layout = result["shelf" if choice == "shelf_baseline_v1" else "contour"]
    else:
        choice = result["algorithm"]
        layout = result
        if algorithm is not None and algorithm != choice:
            raise PersistenceError(422, "invalid_request", "The saved run does not contain that strategy.")
    if layout.get("algorithm") != choice or layout.get("validation_status") != "validated":
        raise PersistenceError(422, "invalid_saved_layout", "The recorded layout does not have a valid strategy result.")
    return choice, layout


def points(values):
    return [(p.x, p.y) for p in values]


def bounds(values):
    return {"min": {"x": values.min.x, "y": values.min.y}, "max": {"x": values.max.x, "y": values.max.y}}


def calculate_nominal(run, result, parent):
    try:
        request = NestingRequest.model_validate(run["snapshot"]["inputs"])
        if ((request.sheet.width_mm, request.sheet.height_mm) != (parent["width_mm"], parent["height_mm"])
                or result["sheet"] != request.sheet.model_dump()):
            raise ValueError("Recorded sheet dimensions disagree with the parent revision.")
        placed = result["placements"]
        unplaced = result["unplaced"]
        layout = offcut_engine.Layout(
            [offcut_engine.Placement(p["part_id"], p["instance_id"], p["rotation_deg"],
                                     p["x_mm"], p["y_mm"], p["outline_mm"]) for p in placed],
            [offcut_engine.Unplaced(p["part_id"], p["instance_id"], p["reason"]) for p in unplaced],
        )
        region = stock_region(parent)
        recorded_region = run["snapshot"]["stock"].get("region")
        if recorded_region is not None:
            if StockRegion.model_validate(recorded_region) != region:
                raise ValueError("Recorded stock geometry disagrees with the parent revision.")
        elif region.kind != "rectangle":
            raise ValueError("The saved run is missing its irregular-stock outline.")
        native = native_request(request, region.outline_mm or ())
        nominal = offcut_engine.nominal_remainder(native, layout)
        reported = result["metrics"]
        expected_counts = (sum(part.quantity for part in request.parts), len(placed), len(unplaced))
        counts = tuple(reported[name] for name in ("requested_count", "placed_count", "unplaced_count"))
        if (expected_counts != counts or
                not isclose(reported["sheet_area_mm2"], nominal.stock_area_mm2, rel_tol=1e-12) or
                abs(reported["placed_area_mm2"] - nominal.occupied_area_mm2) > nominal.area_tolerance_mm2):
            raise ValueError("Recorded metrics disagree with reconstructed material geometry.")
    except (ValueError, TypeError, KeyError, ValidationError, RuntimeError) as error:
        raise PersistenceError(422, "invalid_saved_layout", str(error)) from error
    return Nominal(
        schema_version=1,
        engine_version=ENGINE_VERSION if region.kind == "rectangle" else "remnant_boolean_v2+clipper2_2.0.1",
        stock_outline_mm=region.outline_mm,
        width_mm=request.sheet.width_mm, height_mm=request.sheet.height_mm,
        stock_area_mm2=nominal.stock_area_mm2, occupied_area_mm2=nominal.occupied_area_mm2,
        remainder_area_mm2=nominal.remainder_area_mm2, area_tolerance_mm2=nominal.area_tolerance_mm2,
        placed_outlines_mm=[p["outline_mm"] for p in placed],
        components=[Component(
            component_id=f"region-{i}", outer=points(component.outer),
            holes=[points(hole) for hole in component.holes], hole_count=len(component.holes),
            area_mm2=component.area_mm2, bounds_mm=bounds(component.bounds_mm),
        ) for i, component in enumerate(nominal.components, 1)],
    )


@router.post("/jobs/{job_id}/runs/{run_id}/remnant-proposals", response_model=Proposal)
def create_proposal(job_id: UUID, run_id: UUID, data: ProposalInput):
    with transaction() as connection:
        run = read_run(connection, job_id, run_id)
        if run["stock_id"] is None:
            raise PersistenceError(409, "missing_parent_stock", "The saved run needs a physical stock sheet.")
        algorithm, layout = saved_layout(run, data.algorithm)
        existing = find_proposal(connection, run_id, algorithm)
        if existing is not None:
            return existing
        parent = read_stock(connection, run["stock_id"])
        require_current_parent(parent, run["stock_revision"])

    nominal = calculate_nominal(run, layout, parent)
    payload = canonical_json(nominal.model_dump(mode="json"))
    if len(payload) > MAX_PROPOSAL_BYTES:
        raise PersistenceError(413, "proposal_too_large", "The nominal remainder exceeds the storage size limit.")

    with transaction() as connection:
        connection.execute(text("""
            INSERT INTO remnant_proposals
                (id, run_id, parent_stock_id, parent_revision, input_fingerprint, algorithm, calculation_version, nominal)
            VALUES (:id, :run, :parent, :revision, :fingerprint, :algorithm, :version, CAST(:nominal AS jsonb))
            ON CONFLICT (run_id, algorithm, calculation_version) DO NOTHING
        """), {
            "id": uuid4(), "run": run_id, "parent": parent["id"], "revision": parent["revision"],
            "fingerprint": run["fingerprint"], "algorithm": algorithm, "version": calculation_version(algorithm),
            "nominal": payload,
        })
        return find_proposal(connection, run_id, algorithm)


@router.get("/remnants/proposals/{proposal_id}", response_model=Proposal)
def get_proposal(proposal_id: UUID):
    with transaction() as connection:
        return read_proposal(connection, proposal_id)
