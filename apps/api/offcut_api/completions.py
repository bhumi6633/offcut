import hashlib
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .database import PersistenceError, require_row, transaction
from .remnants import Nominal, read_proposal, require_current_parent, router
from .retained import RetainedPiece, ReviewInput, validate_pieces
from .runs import canonical_json
from .stock import read_stock


class Attestation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    layout_matches_cut: StrictBool
    parent_was_used: StrictBool
    pieces_are_separate: StrictBool
    outlines_are_usable: StrictBool
    zero_retained: StrictBool = False


class Confirmation(ReviewInput):
    idempotency_key: UUID
    attestation: Attestation
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000, pattern=r"^[^\x00]*$")] | None = None


class ConfirmedPiece(RetainedPiece):
    stock_id: UUID


class Completion(BaseModel):
    id: UUID
    proposal_id: UUID
    job_id: UUID
    run_id: UUID
    parent_stock_id: UUID
    parent_revision: int
    idempotency_key: UUID
    request_fingerprint: str
    algorithm: str
    retained: list[ConfirmedPiece]
    retained_area_mm2: float
    verification_method: Literal["user_confirmed"]
    attestation: Attestation
    notes: str | None
    confirmed_at: datetime


completion_select = """
    SELECT c.*, r.job_id, p.algorithm
    FROM stock_completions c
    JOIN saved_runs r ON r.id=c.run_id
    JOIN remnant_proposals p ON p.id=c.proposal_id
"""


def completed_by_key(connection, key, fingerprint):
    row = connection.execute(text(completion_select + " WHERE c.idempotency_key=:key"),
                             {"key": key}).mappings().one_or_none()
    if row is not None and row["request_fingerprint"] != fingerprint:
        raise PersistenceError(409, "idempotency_conflict", "This confirmation key was already used for different inputs.")
    return row


def read_completion(connection, completion_id):
    row = connection.execute(text(completion_select + " WHERE c.id=:id"),
                             {"id": completion_id}).mappings().one_or_none()
    return require_row(row, "Stock completion")


def insert_children(connection, completion_id, parent, proposal, review):
    if not review:
        return
    connection.execute(text("""
        INSERT INTO stock (id, code, material_id, width_mm, height_mm, location,
            geometry_kind, geometry, polygon_area_mm2, parent_stock_id, originating_run_id, completion_id)
        VALUES (:id, :code, :material, :width, :height, :location,
            'polygon', CAST(:geometry AS jsonb), :area, :parent, :run, :completion)
    """), [{
        "id": piece.stock_id, "code": piece.code, "material": parent["material_id"],
        "width": piece.bounds_mm.max.x, "height": piece.bounds_mm.max.y, "location": piece.location,
        "geometry": canonical_json({"schema_version": 1, "outer": piece.outline_mm}),
        "area": piece.area_mm2, "parent": parent["id"], "run": proposal["run_id"],
        "completion": completion_id,
    } for piece in review])


@router.get("/remnants/completions/{completion_id}", response_model=Completion)
def get_completion(completion_id: UUID):
    with transaction() as connection:
        return read_completion(connection, completion_id)


@router.post("/remnants/proposals/{proposal_id}/confirm", response_model=Completion)
def confirm(proposal_id: UUID, data: Confirmation):
    fields = data.attestation
    request = {
        "proposal_id": str(proposal_id), "attestation": fields.model_dump(),
        "notes": data.notes or None,
        "pieces": [item.model_dump(mode="json") for item in sorted(data.pieces, key=lambda piece: piece.code)],
    }
    fingerprint = hashlib.sha256(canonical_json(request).encode("ascii")).hexdigest()

    with transaction() as connection:
        original = completed_by_key(connection, data.idempotency_key, fingerprint)
        if original is not None:
            return original
        proposal = read_proposal(connection, proposal_id)
        parent = read_stock(connection, proposal["parent_stock_id"])
        require_current_parent(parent, proposal["parent_revision"])

    if not all((fields.layout_matches_cut, fields.parent_was_used, fields.pieces_are_separate, fields.outlines_are_usable)):
        raise PersistenceError(422, "attestation_required", "Explicitly attest to the cut, parent use and usable separate outlines.")
    if fields.zero_retained != (not data.pieces):
        raise PersistenceError(422, "attestation_required", "Explicitly confirm zero retained pieces when the list is empty.")
    reviewed = validate_pieces(Nominal.model_validate(proposal["nominal"]), data.pieces)
    children = [ConfirmedPiece(stock_id=uuid4(), **item.model_dump()) for item in reviewed.pieces]

    try:
        with transaction() as connection:
            parent = read_stock(connection, proposal["parent_stock_id"], lock=True)
            original = completed_by_key(connection, data.idempotency_key, fingerprint)
            if original is not None:
                return original
            require_current_parent(parent, proposal["parent_revision"])
            source = connection.execute(text("""
                SELECT id FROM saved_runs
                WHERE id=:run AND stock_id=:parent AND stock_revision=:revision AND fingerprint=:fingerprint
            """), {
                "run": proposal["run_id"], "parent": parent["id"], "revision": parent["revision"],
                "fingerprint": proposal["input_fingerprint"],
            }).scalar_one_or_none()
            if source is None:
                raise PersistenceError(409, "invalid_saved_layout", "The saved run does not match the proposal source.")

            completion_id = uuid4()
            connection.execute(text("""
                INSERT INTO stock_completions (id, proposal_id, run_id, parent_stock_id, parent_revision,
                    idempotency_key, request_fingerprint, retained, retained_area_mm2, verification_method, attestation, notes)
                VALUES (:id, :proposal, :run, :parent, :revision, :key, :fingerprint, CAST(:retained AS jsonb),
                    :area, 'user_confirmed', CAST(:attestation AS jsonb), :notes)
            """), {
                "id": completion_id, "proposal": proposal_id, "run": proposal["run_id"], "parent": parent["id"],
                "revision": parent["revision"], "key": data.idempotency_key, "fingerprint": fingerprint,
                "retained": canonical_json([piece.model_dump(mode="json") for piece in children]),
                "area": reviewed.retained_area_mm2, "attestation": canonical_json(fields.model_dump()), "notes": data.notes or None,
            })
            insert_children(connection, completion_id, parent, proposal, children)
            connection.execute(text("""
                UPDATE stock SET status='consumed', revision=revision+1, updated_at=now() WHERE id=:id
            """), {"id": parent["id"]})
            return read_completion(connection, completion_id)
    except IntegrityError as error:
        constraint = getattr(error.orig.diag, "constraint_name", None)
        if constraint == "stock_completions_idempotency_key_key":
            with transaction() as connection:
                return completed_by_key(connection, data.idempotency_key, fingerprint)
        if constraint == "stock_code_key":
            raise PersistenceError(409, "duplicate_stock_code", "A retained stock code already exists. Use a unique code.") from error
        if constraint == "stock_completions_parent_stock_id_key":
            raise PersistenceError(409, "parent_unavailable", "This parent stock was already consumed.") from error
        raise
