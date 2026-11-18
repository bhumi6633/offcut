from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .database import PersistenceError, require_revision, require_row, transaction
from .nesting import PositiveDimension
from .inspection import Bounds, Point

router = APIRouter(prefix="/api/stock", tags=["stock"])
Thickness = Annotated[Decimal, Field(gt=0, le=1000, decimal_places=3, allow_inf_nan=False)]
Grade = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=80)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100000)]
Revision = Annotated[int, Field(strict=True, ge=1)]
StockStatus = Literal["available", "archived", "consumed"]
StockKind = Literal["rectangle", "polygon"]


class MaterialInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grade: Grade
    thickness_mm: Thickness

    @model_validator(mode="after")
    def reject_null_characters(self):
        if any(isinstance(value, str) and "\x00" in value for value in self.__dict__.values()):
            raise ValueError("Text fields cannot contain a null character.")
        return self


class StockInput(MaterialInput):
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=64)]
    width_mm: PositiveDimension
    height_mm: PositiveDimension
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class StockUpdate(StockInput):
    revision: Revision


class RevisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: Revision


class Stock(StockInput):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    material_id: UUID
    geometry_kind: StockKind
    geometry: dict | None
    net_area_mm2: float
    bounds_mm: Bounds
    parent_stock_id: UUID | None
    parent_origin_mm: Point | None
    originating_run_id: UUID | None
    originating_job_id: UUID | None
    originating_algorithm: str | None
    completion_id: UUID | None
    consumed_completion_id: UUID | None
    status: StockStatus
    revision: int
    created_at: datetime
    updated_at: datetime


def material_id(connection, material: MaterialInput) -> UUID:
    return connection.execute(text("""
        INSERT INTO materials (id, grade, thickness_mm)
        VALUES (:id, :grade, :thickness)
        ON CONFLICT (grade, thickness_mm) DO UPDATE SET grade = EXCLUDED.grade
        RETURNING id
    """), {"id": uuid4(), "grade": material.grade, "thickness": material.thickness_mm}).scalar_one()


stock_select = """
    SELECT stock.*, materials.grade, materials.thickness_mm,
           COALESCE(stock.polygon_area_mm2, stock.width_mm * stock.height_mm) AS net_area_mm2,
           jsonb_build_object('min', jsonb_build_object('x', 0, 'y', 0),
               'max', jsonb_build_object('x', stock.width_mm, 'y', stock.height_mm)) AS bounds_mm,
           saved_runs.job_id AS originating_job_id, parent_completion.id AS consumed_completion_id,
           child_proposal.algorithm AS originating_algorithm, child_alignment.parent_origin_mm
    FROM stock JOIN materials ON stock.material_id = materials.id
    LEFT JOIN saved_runs ON saved_runs.id = stock.originating_run_id
    LEFT JOIN stock_completions AS parent_completion ON parent_completion.parent_stock_id = stock.id
    LEFT JOIN stock_completions AS child_completion ON child_completion.id = stock.completion_id
    LEFT JOIN remnant_proposals AS child_proposal ON child_proposal.id = child_completion.proposal_id
    LEFT JOIN LATERAL (
        SELECT CASE WHEN count(*) > 0 THEN jsonb_build_object(
            'x', min((vertex->>0)::double precision), 'y', min((vertex->>1)::double precision)
        ) END AS parent_origin_mm
        FROM jsonb_array_elements(child_completion.retained) piece
        CROSS JOIN LATERAL jsonb_array_elements(piece->'placed_outline_mm') vertex
        WHERE piece->>'stock_id'=stock.id::text
    ) AS child_alignment ON stock.geometry_kind='polygon'
"""


def read_stock(connection, stock_id: UUID, *, lock=False):
    suffix = " FOR UPDATE OF stock" if lock else ""
    statement = text(stock_select + " WHERE stock.id = :id" + suffix)
    return require_row(connection.execute(statement, {"id": stock_id}).mappings().one_or_none(), "Stock sheet")


def write_stock(data: StockInput, stock_id: UUID | None = None, revision: int | None = None):
    try:
        with transaction() as connection:
            if stock_id is not None:
                row = read_stock(connection, stock_id, lock=True)
                require_revision(row, revision)
                if row["status"] == "consumed":
                    raise PersistenceError(409, "stock_consumed", "Consumed stock cannot be edited.")
                if row["geometry_kind"] == "polygon":
                    raise PersistenceError(409, "confirmed_geometry_immutable", "Confirmed remnant geometry cannot be edited.")
            material = material_id(connection, data)
            fields = data.model_dump(exclude={"grade", "thickness_mm", "revision"})
            if stock_id is None:
                stock_id = uuid4()
                statement = """
                    INSERT INTO stock (id, code, material_id, width_mm, height_mm, location, notes)
                    VALUES (:id, :code, :material, :width_mm, :height_mm, :location, :notes)
                """
            else:
                statement = """
                    UPDATE stock SET code=:code, material_id=:material, width_mm=:width_mm,
                        height_mm=:height_mm, location=:location, notes=:notes,
                        revision=revision+1, updated_at=now()
                    WHERE id=:id
                """
            connection.execute(text(statement), {"id": stock_id, "material": material, **fields})
            return read_stock(connection, stock_id)
    except IntegrityError as error:
        if getattr(error.orig.diag, "constraint_name", None) == "stock_code_key":
            raise PersistenceError(409, "duplicate_stock_code", "Use a unique stock code.") from error
        raise


@router.post("", response_model=Stock, status_code=201)
def create_stock(data: StockInput):
    return write_stock(data)


@router.get("", response_model=list[Stock])
def list_stock(
    grade: Annotated[Grade | None, Query()] = None,
    thickness_mm: Annotated[Thickness | None, Query()] = None,
    location: Annotated[str | None, Query(max_length=120)] = None,
    status: StockStatus | None = None,
    geometry_kind: StockKind | None = None,
    limit: PageSize = 50,
    offset: Offset = 0,
):
    filters = []
    params = {"limit": limit, "offset": offset}
    for value, name, filter_sql in (
        (grade, "grade", "materials.grade = :grade"),
        (thickness_mm, "thickness", "materials.thickness_mm = :thickness"),
        (location, "location", "strpos(lower(coalesce(stock.location, '')), lower(:location)) > 0"),
        (status, "status", "stock.status = :status"),
        (geometry_kind, "kind", "stock.geometry_kind = :kind"),
    ):
        if value is not None:
            filters.append(filter_sql)
            params[name] = value
    where = " WHERE " + " AND ".join(filters) if filters else ""
    with transaction() as connection:
        return connection.execute(
            text(stock_select + where + " ORDER BY stock.code, stock.id LIMIT :limit OFFSET :offset"), params
        ).mappings().all()


@router.get("/{stock_id}", response_model=Stock)
def get_stock(stock_id: UUID):
    with transaction() as connection:
        return read_stock(connection, stock_id)


@router.put("/{stock_id}", response_model=Stock)
def update_stock(stock_id: UUID, data: StockUpdate):
    return write_stock(data, stock_id, data.revision)


@router.post("/{stock_id}/archive", response_model=Stock)
def archive_stock(stock_id: UUID, data: RevisionInput):
    with transaction() as connection:
        row = read_stock(connection, stock_id, lock=True)
        require_revision(row, data.revision)
        if row["status"] == "consumed":
            raise PersistenceError(409, "stock_consumed", "Consumed stock cannot be archived.")
        if row["status"] == "archived":
            return row
        connection.execute(text("""
            UPDATE stock SET status='archived', revision=revision+1, updated_at=now() WHERE id=:id
        """), {"id": stock_id})
        return read_stock(connection, stock_id)


class LineageItem(BaseModel):
    id: UUID
    code: str
    status: StockStatus
    geometry_kind: StockKind
    parent_stock_id: UUID | None
    parent_origin_mm: Point | None
    completion_id: UUID | None
    originating_job_id: UUID | None
    originating_run_id: UUID | None
    originating_algorithm: str | None


class StockLineage(BaseModel):
    stocks: list[LineageItem]
    truncated: bool


@router.get("/{stock_id}/lineage", response_model=StockLineage)
def get_lineage(stock_id: UUID):
    with transaction() as connection:
        chain = connection.execute(text("""
            WITH RECURSIVE ancestry(id, parent_stock_id, depth, path) AS (
                SELECT id, parent_stock_id, 0, ARRAY[id] FROM stock WHERE id=:id
                UNION ALL
                SELECT parent.id, parent.parent_stock_id, child.depth+1, child.path || parent.id
                FROM stock parent JOIN ancestry child ON child.parent_stock_id=parent.id
                WHERE child.depth < 63 AND NOT parent.id=ANY(child.path)
            )
            SELECT id, parent_stock_id FROM ancestry ORDER BY depth DESC
        """), {"id": stock_id}).mappings().all()
        if not chain:
            raise PersistenceError(404, "not_found", "Stock sheet was not found.")
        ids = [item["id"] for item in chain]
        rows = connection.execute(text(stock_select + " WHERE stock.id=ANY(:ids)"), {"ids": ids}).mappings().all()
        by_id = {row["id"]: LineageItem.model_validate(row) for row in rows}
        return StockLineage(stocks=[by_id[item] for item in ids], truncated=chain[0]["parent_stock_id"] is not None)
