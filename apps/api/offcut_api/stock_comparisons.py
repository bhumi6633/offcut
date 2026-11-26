"""Advisory comparisons over at most five explicitly selected stock revisions."""

import hashlib
from typing import Annotated, Literal
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import text

from .database import PersistenceError, require_revision, require_row, transaction
from .jobs import compatible_stock, nesting_input, read_job, read_job_row, require_comparison_stock
from .nesting import BoundedNestingRoute
from .operations import Status, cancel_pending, enqueue_solve, failure_messages
from .runs import build_snapshot, canonical_json
from .stock import Offset, RevisionInput, Stock, stock_select
from .stock_region import StockRegion, stock_region

router = APIRouter(prefix="/api/jobs/{job_id}/stock-comparisons", tags=["stock comparisons"],
                   route_class=BoundedNestingRoute)
PAGE_SIZE = 50
MAX_STOCK_VERTICES = 128


class ComparisonInput(RevisionInput):
    model_config = ConfigDict(extra="forbid")
    stock_ids: Annotated[list[UUID], Field(min_length=1, max_length=5)]
    idempotency_key: UUID

    @field_validator("stock_ids")
    @classmethod
    def distinct_stock(cls, ids):
        if len(set(ids)) != len(ids):
            raise ValueError("Choose distinct stock items.")
        return ids


class StockChoice(BaseModel):
    id: UUID
    revision: int
    code: str
    width_mm: float
    height_mm: float
    region: StockRegion


class StockPage(BaseModel):
    items: list[StockChoice]
    next_offset: int | None


class Candidate(BaseModel):
    operation_id: UUID
    stock: StockChoice
    status: Status
    outcome: Literal["complete", "partial", "no_placement", "not_evaluated", "failed", "cancelled"]
    stale: bool
    result_run_id: UUID | None
    algorithm: str | None
    placed_count: int | None
    requested_count: int | None
    placed_area_mm2: float | None
    utilization_percent: float | None
    search_stop_reason: str | None
    failure_message: str | None


class Comparison(BaseModel):
    id: UUID
    job_id: UUID
    job_revision: int
    active: bool
    recommended_operation_id: UUID | None
    candidates: list[Candidate]


def supported_stock(row, margin):
    try:
        region = stock_region(row)
    except PersistenceError:
        return None
    if region.kind == "polygon" and len(region.outline_mm) > MAX_STOCK_VERTICES:
        return None
    if 2 * margin >= min(row["width_mm"], row["height_mm"]):
        return None
    return region


@router.get("/eligible", response_model=StockPage)
def eligible(job_id: UUID, offset: Offset = 0):
    with transaction() as connection:
        job = read_job_row(connection, job_id)
        rows = connection.execute(text(stock_select + """
            WHERE stock.material_id=:material AND stock.status='available'
              AND stock.width_mm>2*CAST(:margin AS double precision) AND stock.height_mm>2*CAST(:margin AS double precision)
              AND (stock.geometry_kind='rectangle' OR jsonb_array_length(stock.geometry->'outer')<=:vertices)
            ORDER BY stock.code COLLATE "C", stock.id LIMIT :limit OFFSET :offset
        """), {"material": job["material_id"], "margin": job["edge_margin_mm"], "vertices": MAX_STOCK_VERTICES,
                "limit": PAGE_SIZE + 1, "offset": offset}).mappings().all()
        items = []
        for row in rows[:PAGE_SIZE]:
            region = supported_stock(row, job["edge_margin_mm"])
            if region is not None:
                items.append(StockChoice(**row, region=region))
        return StockPage(items=items, next_offset=offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None)


def rank(candidate):
    tie = (candidate.stock.code, candidate.stock.id)
    if candidate.outcome == "complete":
        return 0, candidate.stock.region.area_mm2, *tie
    if candidate.outcome == "partial":
        return 1, -candidate.placed_area_mm2, -candidate.placed_count, *tie
    return {"no_placement": 2, "not_evaluated": 3, "failed": 4, "cancelled": 4}[candidate.outcome], *tie


def read_comparison(connection, job_id, comparison_id):
    group = require_row(connection.execute(text("""
        SELECT id, job_id, job_revision FROM stock_comparisons WHERE id=:id AND job_id=:job
    """), {"id": comparison_id, "job": job_id}).mappings().one_or_none(), "Stock comparison")
    rows = connection.execute(text("""
        SELECT o.id, o.status, o.failure_code, o.result_run_id, o.snapshot->'stock' AS stock,
            (j.revision<>o.job_revision OR s.revision<>o.stock_revision OR s.status<>'available'
                OR COALESCE(r.stale_at_creation, false)) AS stale,
            selected.layout->>'algorithm' AS algorithm,
            selected.layout->>'stop_reason' AS stop_reason,
            selected.layout->'metrics' AS metrics
        FROM solve_operations o JOIN jobs j ON j.id=o.job_id JOIN stock s ON s.id=o.stock_id
        LEFT JOIN saved_runs r ON r.id=o.result_run_id
        LEFT JOIN LATERAL (SELECT CASE r.result->>'recommended_algorithm'
            WHEN 'shelf_baseline_v1' THEN r.result->'shelf'
            WHEN 'contour_candidate_v1' THEN r.result->'contour'
            ELSE r.result END AS layout) selected ON true
        WHERE o.stock_comparison_id=:id
    """), {"id": comparison_id}).mappings().all()
    candidates = []
    for row in rows:
        metrics = row["metrics"] or {}
        placed = metrics.get("placed_count")
        requested = metrics.get("requested_count")
        status = row["status"]
        if status == "succeeded":
            outcome = "complete" if placed == requested else "partial" if placed else "no_placement"
        else:
            outcome = {"failed": "failed", "timed_out": "failed", "cancelled": "cancelled"}.get(status, "not_evaluated")
        candidates.append(Candidate(
            operation_id=row["id"], stock=StockChoice.model_validate(row["stock"]), status=status,
            outcome=outcome, stale=row["stale"], result_run_id=row["result_run_id"], algorithm=row["algorithm"],
            placed_count=placed, requested_count=requested, placed_area_mm2=metrics.get("placed_area_mm2"),
            utilization_percent=metrics.get("utilization_percent"), search_stop_reason=row["stop_reason"],
            failure_message=failure_messages.get(row["failure_code"]),
        ))
    candidates.sort(key=rank)
    active = any(candidate.status in ("queued", "running") for candidate in candidates)
    leader = next((candidate.operation_id for candidate in candidates
                   if not candidate.stale and candidate.outcome in ("complete", "partial")), None)
    return Comparison(**group, active=active, candidates=candidates, recommended_operation_id=None if active else leader)


@router.post("", response_model=Comparison, status_code=202)
def submit_comparison(job_id: UUID, data: ComparisonInput):
    stock_ids = sorted(data.stock_ids)
    semantic = canonical_json([str(job_id), data.revision, [str(item) for item in stock_ids]])
    digest = hashlib.sha256(semantic.encode("ascii")).hexdigest()
    with transaction() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                           {"key": f"stock-comparison:{data.idempotency_key}"})
        prior = connection.execute(text("""
            SELECT id, request_fingerprint FROM stock_comparisons WHERE idempotency_key=:key
        """), {"key": data.idempotency_key}).mappings().one_or_none()
        if prior is not None:
            if prior["request_fingerprint"] != digest:
                raise PersistenceError(409, "idempotency_conflict", "This comparison key was used for different inputs.")
            return read_comparison(connection, job_id, prior["id"])

        job = read_job(connection, job_id, lock=True)
        require_revision({"revision": job.revision}, data.revision)
        if connection.execute(text("""
            SELECT 1 FROM solve_operations WHERE job_id=:job AND stock_comparison_id IS NOT NULL
            AND status IN ('queued','running') LIMIT 1
        """), {"job": job_id}).first():
            raise PersistenceError(409, "active_comparison", "Wait for or cancel the active stock comparison.")
        group = uuid4()
        connection.execute(text("""
            INSERT INTO stock_comparisons (id, job_id, job_revision, idempotency_key, request_fingerprint)
            VALUES (:id, :job, :rev, :key, :digest)
        """), {"id": group, "job": job_id, "rev": job.revision, "key": data.idempotency_key, "digest": digest})
        for stock_id in stock_ids:
            stock = compatible_stock(connection, stock_id, job, lock=True)
            if stock["material_id"] != job.material_id or supported_stock(stock, job.edge_margin_mm) is None:
                raise PersistenceError(409, "unsupported_stock", "Choose stock compatible with the saved job and its margin.")
            try:
                request = nesting_input(job, stock)
            except ValidationError as error:
                raise PersistenceError(422, "invalid_request", error.errors()[0]["msg"]) from error
            snapshot, fingerprint = build_snapshot(job, request, stock, "comparison")
            enqueue_solve(connection, snapshot, fingerprint, "comparison", uuid5(group, str(stock_id)), digest,
                          comparison_id=group)
        return read_comparison(connection, job_id, group)


@router.get("/latest", response_model=Comparison | None)
def latest(job_id: UUID):
    with transaction() as connection:
        read_job_row(connection, job_id)
        group = connection.execute(text("""
            SELECT id FROM stock_comparisons WHERE job_id=:job ORDER BY created_at DESC, id DESC LIMIT 1
        """), {"job": job_id}).scalar_one_or_none()
        return read_comparison(connection, job_id, group) if group else None


@router.get("/{comparison_id}", response_model=Comparison)
def get_comparison(job_id: UUID, comparison_id: UUID):
    with transaction() as connection:
        return read_comparison(connection, job_id, comparison_id)


@router.post("/{comparison_id}/cancel", response_model=Comparison)
def cancel_comparison(job_id: UUID, comparison_id: UUID):
    with transaction() as connection:
        cancel_pending(connection, comparison_id, job_id=job_id)
        return read_comparison(connection, job_id, comparison_id)


@router.post("/selection/{operation_id}", response_model=Stock)
def select_stock(job_id: UUID, operation_id: UUID, data: RevisionInput):
    with transaction() as connection:
        job = read_job(connection, job_id, lock=True)
        require_revision({"revision": job.revision}, data.revision)
        return require_comparison_stock(connection, job.id, job.revision, job, operation_id)
