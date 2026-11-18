import hashlib
import json
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import text

from .database import PersistenceError, require_revision, require_row, transaction
from .jobs import Job, compatible_stock, nesting_input, read_job, read_job_row
from .nesting import ComparisonResponse, NestingRequest, SolveResponse, compare, solve
from .stock import Offset, PageSize, Revision, read_stock

router = APIRouter(prefix="/api/jobs", tags=["saved runs"])
Mode = Literal["baseline", "comparison"]
MAX_SAVED_BYTES = 8 * 1024 * 1024
SCHEMA_VERSION = 1


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Revision
    mode: Mode = "comparison"


class RunSummary(BaseModel):
    id: UUID
    job_id: UUID
    job_revision: int
    stock_id: UUID | None
    stock_revision: int | None
    fingerprint: str
    mode: Mode
    stale_at_creation: bool
    stale: bool
    created_at: datetime


class SavedRun(RunSummary):
    snapshot: dict
    result: SolveResponse | ComparisonResponse


def settings(mode: Mode):
    return {
        "mode": mode,
        "algorithms": ["shelf_baseline_v1"] + (["contour_candidate_v1"] if mode == "comparison" else []),
        "precision": {
            "clipper2_version": "2.0.1", "contour_ticks_per_mm": 1000000,
            "polygon_distance_mm": 1e-9, "polygon_min_area_mm2": 1e-9,
            "layout_distance_mm": 1e-9, "intersection_area_mm2": 1e-12,
        },
        "contour_budget": {
            "candidate_evaluations": 2000, "candidate_constructions": 24000,
            "deadline_ms": 300, "instances": 24, "vertices_per_outline": 64,
        } if mode == "comparison" else None,
    }


def positive_zero(value):
    if isinstance(value, float) and value == 0:
        return 0.0
    if isinstance(value, dict):
        return {key: positive_zero(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [positive_zero(item) for item in value]
    return value


def canonical_json(value):
    return json.dumps(positive_zero(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def build_snapshot(job: Job, request: NestingRequest, stock, mode: Mode):
    inputs = request.model_dump(mode="json")
    inputs["parts"].sort(key=lambda part: part["part_id"])
    material = {"id": str(job.material_id), "grade": job.grade, "thickness_mm": format(job.thickness_mm, ".3f")}
    inventory = None if stock is None else {
        "id": str(stock["id"]), "revision": stock["revision"],
        "code": stock["code"], "width_mm": stock["width_mm"], "height_mm": stock["height_mm"],
    }
    config = settings(mode)
    fingerprint_data = {
        "schema_version": SCHEMA_VERSION, "inputs": inputs, "material": material,
        "stock": None if stock is None else {"id": str(stock["id"]), "revision": stock["revision"]},
        "settings": config,
    }
    snapshot = {
        **fingerprint_data, "stock": inventory,
        "job": {"id": str(job.id), "name": job.name, "revision": job.revision},
        "part_metadata": [
            {"part_id": part.part_id, "filename": part.filename, "import_metadata": part.import_metadata.model_dump(mode="json")}
            for part in sorted(job.parts, key=lambda part: part.part_id)
        ],
    }
    return snapshot, hashlib.sha256(canonical_json(fingerprint_data).encode("ascii")).hexdigest()


run_select = """
    SELECT saved_runs.id, saved_runs.job_id, saved_runs.job_revision, saved_runs.stock_id,
           saved_runs.stock_revision, saved_runs.fingerprint, saved_runs.mode,
           saved_runs.created_at, saved_runs.stale_at_creation,
           (saved_runs.stale_at_creation OR saved_runs.job_revision <> jobs.revision
             OR (saved_runs.stock_id IS NOT NULL AND (stock.revision <> saved_runs.stock_revision
                 OR stock.status <> 'available'))) AS stale
"""


def run_query(include_payload: bool):
    columns = run_select + (", saved_runs.snapshot, saved_runs.result" if include_payload else "")
    return columns + """
        FROM saved_runs JOIN jobs ON jobs.id=saved_runs.job_id
        LEFT JOIN stock ON stock.id=saved_runs.stock_id
        WHERE saved_runs.job_id=:job_id
    """


def read_run(connection, job_id, run_id):
    query = text(run_query(True) + " AND saved_runs.id=:run_id")
    return require_row(connection.execute(query, {"job_id": job_id, "run_id": run_id}).mappings().one_or_none(), "Saved run")


@router.get("/{job_id}/runs", response_model=list[RunSummary])
def list_runs(job_id: UUID, limit: PageSize = 50, offset: Offset = 0):
    with transaction() as connection:
        read_job_row(connection, job_id)
        return connection.execute(text(
            run_query(False) + " ORDER BY saved_runs.created_at DESC, saved_runs.id DESC LIMIT :limit OFFSET :offset"
        ), {"job_id": job_id, "limit": limit, "offset": offset}).mappings().all()


@router.get("/{job_id}/runs/{run_id}", response_model=SavedRun)
def get_run(job_id: UUID, run_id: UUID):
    with transaction() as connection:
        return read_run(connection, job_id, run_id)


@router.post("/{job_id}/runs", response_model=SavedRun, status_code=201)
def solve_job(job_id: UUID, data: RunRequest):
    with transaction() as connection:
        job = read_job(connection, job_id, lock=True)
        require_revision({"revision": job.revision}, data.revision)
        stock = compatible_stock(connection, job.stock_id, job, lock=True)
        try:
            request = nesting_input(job, stock)
        except ValidationError as error:
            raise PersistenceError(422, "invalid_request", error.errors()[0]["msg"]) from error
        snapshot, fingerprint = build_snapshot(job, request, stock, data.mode)

    outcome = compare(request) if data.mode == "comparison" else solve(request)
    if isinstance(outcome, JSONResponse):
        return outcome
    snapshot_text = canonical_json(snapshot)
    result_text = canonical_json(outcome.model_dump(mode="json"))
    if len(snapshot_text) + len(result_text) > MAX_SAVED_BYTES:
        raise PersistenceError(413, "snapshot_too_large", "The validated run exceeds the saved snapshot size limit.")

    with transaction() as connection:
        latest = read_job_row(connection, job_id, lock=True)
        current_stock = read_stock(connection, job.stock_id, lock=True) if job.stock_id else None
        stale = latest["revision"] != job.revision or (
            current_stock is not None and current_stock["revision"] != stock["revision"]
        )
        run_id = uuid4()
        connection.execute(text("""
            INSERT INTO saved_runs (id, job_id, job_revision, stock_id, stock_revision, fingerprint,
                mode, snapshot, result, stale_at_creation)
            VALUES (:id, :job, :job_revision, :stock, :stock_revision, :fingerprint,
                :mode, CAST(:snapshot AS jsonb), CAST(:result AS jsonb), :stale)
        """), {
            "id": run_id, "job": job_id, "job_revision": job.revision, "stock": job.stock_id,
            "stock_revision": stock["revision"] if stock else None, "fingerprint": fingerprint,
            "mode": data.mode, "snapshot": snapshot_text, "result": result_text, "stale": stale,
        })
        if not stale:
            connection.execute(text("UPDATE jobs SET current_run_id=:run WHERE id=:job"), {"run": run_id, "job": job_id})
        return read_run(connection, job_id, run_id)
