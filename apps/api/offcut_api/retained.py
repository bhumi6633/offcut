from typing import Annotated, Literal
from uuid import UUID

import offcut_engine
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints, field_validator

from .database import PersistenceError, transaction
from .inspection import Bounds, PolygonVertices
from .jobs import canonical_outline
from .nesting import Gap
from .remnants import Nominal, bounds, points, read_proposal, router


class PieceFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None

    @field_validator("code", mode="before")
    @classmethod
    def uppercase_code(cls, value):
        return value.upper() if isinstance(value, str) else value

    @field_validator("code", "location")
    @classmethod
    def no_nul(cls, value):
        if value is not None and "\x00" in value:
            raise ValueError("Text cannot contain a null character.")
        return value


class ComponentPiece(PieceFields):
    kind: Literal["component"]
    component_id: Annotated[str, StringConstraints(pattern=r"^region-[1-9][0-9]{0,2}$")]


class ImportedPiece(PieceFields):
    kind: Literal["imported"]
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]+$")]
    outline_mm: PolygonVertices
    rotation_deg: StrictInt
    x_mm: Gap
    y_mm: Gap

    @field_validator("rotation_deg")
    @classmethod
    def allowed_rotation(cls, value):
        if value not in (0, 90):
            raise ValueError("Use 0 or 90 degrees.")
        return value


PieceInput = Annotated[ComponentPiece | ImportedPiece, Field(discriminator="kind")]


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pieces: list[PieceInput] = Field(max_length=16)


class RetainedPiece(BaseModel):
    code: str
    location: str | None
    outline_mm: list[tuple[float, float]]
    placed_outline_mm: list[tuple[float, float]]
    area_mm2: float
    bounds_mm: Bounds
    submitted: PieceInput


class Review(BaseModel):
    pieces: list[RetainedPiece]
    retained_area_mm2: float


def validate_pieces(nominal: Nominal, pieces: list[PieceInput]) -> Review:
    ordered = sorted(pieces, key=lambda piece: piece.code)
    if len({piece.code for piece in ordered}) != len(ordered):
        raise PersistenceError(422, "duplicate_stock_code", "Each retained piece needs its own stock code.")
    components = {item.component_id: item for item in nominal.components}
    native = []
    for piece in ordered:
        if isinstance(piece, ComponentPiece):
            component = components.get(piece.component_id)
            if component is None:
                raise PersistenceError(422, "unsupported_retained_geometry", "Select a component from this proposal.")
            if component.holes:
                raise PersistenceError(422, "unsupported_retained_geometry", "Import a hole-free subset of this component.")
            origin = component.bounds_mm.min
            native.append(offcut_engine.RetainedInput(component.outer, 0, origin.x, origin.y))
        else:
            native.append(offcut_engine.RetainedInput(piece.outline_mm, piece.rotation_deg, piece.x_mm, piece.y_mm))
    try:
        results = offcut_engine.validate_retained(
            [offcut_engine.MaterialRegion(component.outer, component.holes) for component in nominal.components],
            native,
        )
    except ValueError as error:
        code, _, message = str(error).partition(": ")
        raise PersistenceError(422, code, message) from error
    except RuntimeError as error:
        raise PersistenceError(422, "unsupported_retained_geometry", str(error)) from error
    checked = [
        RetainedPiece(code=source.code, location=source.location, submitted=source,
                      outline_mm=canonical_outline(points(result.outline)), placed_outline_mm=points(result.placed),
                      area_mm2=result.area_mm2, bounds_mm=bounds(result.bounds_mm))
        for source, result in zip(ordered, results, strict=True)
    ]
    return Review(pieces=checked, retained_area_mm2=sum(result.area_mm2 for result in checked))


@router.post("/remnants/proposals/{proposal_id}/validate", response_model=Review)
def validate_proposal(proposal_id: UUID, data: ReviewInput):
    with transaction() as connection:
        proposal = read_proposal(connection, proposal_id)
    return validate_pieces(Nominal.model_validate(proposal["nominal"]), data.pieces)
