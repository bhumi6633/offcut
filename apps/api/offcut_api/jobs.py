import json
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

import offcut_engine
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import text

from .database import PersistenceError, require_revision, require_row, transaction
from .inspection import Coordinate
from .nesting import BoundedNestingRoute, Gap, NestingPart, NestingRequest, Sheet
from .stock_region import stock_region
from .stock import MaterialInput, Offset, PageSize, Revision, material_id, read_stock

router = APIRouter(prefix="/api/jobs", tags=["jobs"], route_class=BoundedNestingRoute)


class Origin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: Coordinate
    y: Coordinate


class ImportMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_units: Literal["unitless", "mm", "in"] | None = None
    resolved_units: Literal["mm", "in"] | None = None
    mm_per_source_unit: Literal[1, 25.4] | None = None
    source_origin_mm: Origin | None = None
    translation_mm: Origin | None = None
    warnings: list[Annotated[str, StringConstraints(max_length=160, pattern=r"^[^\x00]*$")]] = Field(default_factory=list, max_length=8)


class DraftPart(NestingPart):
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    import_metadata: ImportMetadata = Field(default_factory=ImportMetadata)

    @field_validator("filename", "part_id")
    @classmethod
    def reject_null_characters(cls, value):
        if "\x00" in value:
            raise ValueError("Text fields cannot contain a null character.")
        return value


class JobDraft(MaterialInput):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    sheet: Sheet
    edge_margin_mm: Gap
    part_spacing_mm: Gap
    stock_id: UUID | None = None
    parts: list[DraftPart] = Field(max_length=offcut_engine.MAX_PART_TYPES)


class JobUpdate(JobDraft):
    revision: Revision
    stock_comparison_operation_id: UUID | None = None


class JobSummary(BaseModel):
    id: UUID
    name: str
    material_id: UUID
    grade: str
    thickness_mm: str
    stock_id: UUID | None
    revision: int
    created_at: datetime
    updated_at: datetime


class Job(JobDraft):
    id: UUID
    material_id: UUID
    revision: int
    selected_stock_revision: int | None
    current_run_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


def canonical_outline(outline):
    geometry = offcut_engine.inspect_polygon(outline)
    minimum = geometry.bounds_mm.min
    points = [(float(x - minimum.x) or 0.0, float(y - minimum.y) or 0.0)
              for x, y in outline[:geometry.vertex_count]]
    start = points.index(min(points))
    forward = points[start:] + points[:start]
    canonical = min(forward, forward[:1] + forward[:0:-1])
    offcut_engine.inspect_polygon(canonical)
    return canonical


def nesting_input(data: JobDraft, stock=None) -> NestingRequest:
    sheet = data.sheet if stock is None else Sheet(width_mm=stock["width_mm"], height_mm=stock["height_mm"])
    return NestingRequest(
        sheet=sheet, edge_margin_mm=data.edge_margin_mm, part_spacing_mm=data.part_spacing_mm,
        parts=[NestingPart.model_validate(part.model_dump(exclude={"filename", "import_metadata"})) for part in data.parts],
    )


def compatible_stock(connection, stock_id, material, *, lock=False):
    if stock_id is None:
        return None
    stock = read_stock(connection, stock_id, lock=lock)
    if stock["status"] == "consumed":
        raise PersistenceError(409, "stock_consumed", "Choose an available stock sheet.")
    if stock["status"] != "available":
        raise PersistenceError(409, "stock_archived", "Choose an available stock sheet.")
    if stock["grade"] != material.grade or stock["thickness_mm"] != material.thickness_mm:
        raise PersistenceError(409, "incompatible_stock", "Choose a sheet with the same material grade and thickness.")
    stock_region(stock)
    return stock


job_select = "SELECT jobs.*, materials.grade, materials.thickness_mm FROM jobs JOIN materials ON jobs.material_id=materials.id"


def require_comparison_stock(connection, job_id, revision, material, operation_id):
    operation = require_row(connection.execute(text("""
        SELECT o.job_revision, o.stock_id, o.stock_revision, r.stale_at_creation,
            COALESCE(r.result->'metrics'->>'placed_count',
                     r.result->'shelf'->'metrics'->>'placed_count',
                     '0')::integer AS shelf_or_placed,
            COALESCE(r.result->'contour'->'metrics'->>'placed_count', '0')::integer AS contour_placed
        FROM solve_operations o JOIN saved_runs r ON r.id=o.result_run_id
        WHERE o.id=:id AND o.job_id=:job AND o.stock_comparison_id IS NOT NULL
          AND o.status='succeeded'
    """), {"id": operation_id, "job": job_id}).mappings().one_or_none(), "Evaluated stock result")
    stock = compatible_stock(connection, operation["stock_id"], material, lock=True)
    if (operation["job_revision"] != revision or operation["stale_at_creation"] or
            operation["stock_revision"] != stock["revision"]):
        raise PersistenceError(409, "stale_comparison", "The job or stock changed. Run a new comparison.")
    if not (operation["shelf_or_placed"] or operation["contour_placed"]):
        raise PersistenceError(409, "no_placement", "This candidate has no placed instances.")
    return stock


def read_job_row(connection, job_id: UUID, *, lock=False):
    sql = job_select + " WHERE jobs.id=:id" + (" FOR UPDATE OF jobs" if lock else "")
    return require_row(connection.execute(text(sql), {"id": job_id}).mappings().one_or_none(), "Job")


def read_job(connection, job_id: UUID, *, lock=False) -> Job:
    row = read_job_row(connection, job_id, lock=lock)
    parts = connection.execute(text("""
        SELECT part_id, filename, quantity, allow_rotation, outline_mm, import_metadata
        FROM job_parts WHERE job_id=:id ORDER BY part_id COLLATE "C"
    """), {"id": job_id}).mappings().all()
    current_run_id = row["current_run_id"]
    if current_run_id is not None and row["stock_id"] is not None:
        current_run_id = connection.execute(text("""
            SELECT saved_runs.id FROM saved_runs JOIN stock ON stock.id=saved_runs.stock_id
            WHERE saved_runs.id=:id AND saved_runs.stock_revision=stock.revision
              AND stock.status='available'
        """), {"id": current_run_id}).scalar_one_or_none()
    return Job.model_validate({
        **{key: value for key, value in row.items() if key in Job.model_fields},
        "current_run_id": current_run_id,
        "sheet": {"width_mm": row["width_mm"], "height_mm": row["height_mm"]},
        "parts": [
            {**{key: value for key, value in part.items() if key != "allow_rotation"},
             "allowed_rotations": [0, 90] if part["allow_rotation"] else [0]}
            for part in parts
        ],
    })


def write_job(data: JobDraft, job_id=None, revision=None, comparison_operation=None):
    if data.parts:
        # Validate aggregate limits before the quadratic per-polygon checks.
        try:
            validation_sheet = data if data.stock_id is None else data.model_copy(
                update={"sheet": Sheet(width_mm=1_000_000, height_mm=1_000_000), "edge_margin_mm": 0}
            )
            nesting_input(validation_sheet)
        except ValidationError as error:
            raise PersistenceError(422, "invalid_request", error.errors()[0]["msg"]) from error
    canonical = []
    for part in data.parts:
        try:
            canonical.append(part.model_copy(update={"outline_mm": canonical_outline(part.outline_mm)}))
        except ValueError as error:
            raise PersistenceError(422, "invalid_geometry", f"Part {part.part_id}: {error}") from error

    with transaction() as connection:
        if job_id is not None:
            require_revision(read_job_row(connection, job_id, lock=True), revision)
        if comparison_operation is not None:
            stock = require_comparison_stock(connection, job_id, revision, data, comparison_operation)
            if stock["id"] != data.stock_id:
                raise PersistenceError(409, "stale_comparison", "The selected stock differs from the evaluated stock.")
        else:
            stock = compatible_stock(connection, data.stock_id, data, lock=True)
        effective = data.sheet if stock is None else Sheet(width_mm=stock["width_mm"], height_mm=stock["height_mm"])
        if (2 * data.edge_margin_mm >= min(effective.width_mm, effective.height_mm)
                or effective.width_mm * effective.height_mm == 0):
            raise PersistenceError(422, "invalid_request", "Leave a positive usable sheet interior.")
        params = {
            "name": data.name, "material": material_id(connection, data), "stock": data.stock_id,
            "stock_revision": stock["revision"] if stock else None,
            "width": data.sheet.width_mm, "height": data.sheet.height_mm,
            "margin": data.edge_margin_mm, "spacing": data.part_spacing_mm,
        }
        if job_id is None:
            job_id = uuid4()
            statement = """
                INSERT INTO jobs (id, name, material_id, stock_id, selected_stock_revision, width_mm,
                    height_mm, edge_margin_mm, part_spacing_mm)
                VALUES (:id, :name, :material, :stock, :stock_revision, :width, :height, :margin, :spacing)
            """
        else:
            statement = """
                UPDATE jobs SET name=:name, material_id=:material, stock_id=:stock,
                    selected_stock_revision=:stock_revision, width_mm=:width, height_mm=:height,
                    edge_margin_mm=:margin, part_spacing_mm=:spacing,
                    revision=revision+1, current_run_id=NULL, updated_at=now()
                WHERE id=:id
            """
        connection.execute(text(statement), {"id": job_id, **params})
        connection.execute(text("DELETE FROM job_parts WHERE job_id=:id"), {"id": job_id})
        if canonical:
            connection.execute(text("""
                INSERT INTO job_parts (job_id, part_id, filename, quantity, allow_rotation, outline_mm, import_metadata)
                VALUES (:id, :part_id, :filename, :quantity, :rotate,
                    CAST(:outline AS jsonb), CAST(:metadata AS jsonb))
            """), [{
                "id": job_id, "part_id": part.part_id, "filename": part.filename,
                "quantity": part.quantity, "rotate": 90 in part.allowed_rotations,
                "outline": json.dumps(part.outline_mm), "metadata": part.import_metadata.model_dump_json(),
            } for part in canonical])
        return read_job(connection, job_id)


@router.post("", status_code=201, response_model=Job)
def create_job(data: JobDraft):
    return write_job(data)


@router.get("", response_model=list[JobSummary])
def list_jobs(limit: PageSize = 50, offset: Offset = 0):
    with transaction() as connection:
        rows = connection.execute(text(
            job_select + " ORDER BY jobs.created_at DESC, jobs.id DESC LIMIT :limit OFFSET :offset"
        ), {"limit": limit, "offset": offset}).mappings().all()
        return [{**row, "thickness_mm": str(row["thickness_mm"])} for row in rows]


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: UUID):
    with transaction() as connection:
        # Serialize reads of the draft and its related part rows against saves.
        return read_job(connection, job_id, lock=True)


@router.put("/{job_id}", response_model=Job)
def update_job(job_id: UUID, data: JobUpdate):
    return write_job(data, job_id, data.revision, data.stock_comparison_operation_id)
