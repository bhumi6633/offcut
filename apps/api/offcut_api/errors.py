from typing import Literal

from pydantic import BaseModel


class ValidationIssue(BaseModel):
    location: list[str | int]
    message: str


class ValidationError(BaseModel):
    code: Literal["invalid_request", "invalid_geometry"]
    issues: list[ValidationIssue]
