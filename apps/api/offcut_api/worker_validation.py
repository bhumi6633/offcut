"""Independently check the subprocess layout before opening a write transaction."""

from math import isclose, isfinite

import offcut_engine

from .nesting import (
    ComparisonMetrics, ComparisonResponse, NestingRequest, SolveResponse, comparison_result,
    diagnostic_failure, native_request,
)
from .runs import IrregularResponse
from .stock_region import StockRegion


class PlacementValidationError(ValueError):
    def __init__(self, detail):
        super().__init__("Independent layout validation failed.")
        self.detail = detail


def validate_result(snapshot, payload):
    request = NestingRequest.model_validate(snapshot["inputs"])
    region_data = (snapshot["stock"] or {}).get("region")
    region = StockRegion.model_validate(region_data) if region_data else None
    polygon = region is not None and region.kind == "polygon"
    native = native_request(request, region.outline_mm if polygon else ())
    stock_outline = region.outline_mm if polygon else ()

    def check(result, algorithm):
        if (result.algorithm != algorithm or result.sheet != request.sheet or
                not isfinite(result.solve_duration_ms) or result.solve_duration_ms < 0):
            raise ValueError("Invalid solver result header.")
        if hasattr(result, "candidate_evaluations") and (
            not 0 <= result.candidate_evaluations <= 2000 or
            result.search_complete != (result.stop_reason == "completed")
        ):
            raise ValueError("Invalid search termination fields.")
        layout = offcut_engine.Layout([
            offcut_engine.Placement(item.part_id, item.instance_id, item.rotation_deg,
                                     item.x_mm, item.y_mm, item.outline_mm)
            for item in result.placements
        ], [offcut_engine.Unplaced(item.part_id, item.instance_id, item.reason) for item in result.unplaced])
        validation = offcut_engine.validate_layout(native, layout)
        failure = diagnostic_failure(request.sheet, stock_outline, (algorithm, validation))
        if failure is not None:
            raise PlacementValidationError(failure)
        if getattr(result, "stop_reason", None) == "invalid_candidate_layout":
            raise ValueError("Rejected search output cannot be saved.")
        metrics = type(result.metrics).model_validate(validation.metrics)
        for name, value in metrics.model_dump().items():
            supplied = getattr(result.metrics, name)
            if (supplied != value if isinstance(value, int) else
                    not isclose(supplied, value, rel_tol=1e-12, abs_tol=1e-9)):
                raise ValueError("Reported metrics disagree with independently measured values.")
        status = "empty" if not result.placements else "partial" if result.unplaced else "complete"
        if result.status != status:
            raise ValueError("Layout status disagrees with independently checked counts.")
        return result.model_copy(update={
            "metrics": metrics, "validation_duration_ms": validation.validation_duration_ms,
        })

    if polygon:
        result = check(IrregularResponse.model_validate(payload), "contour_stock_v2")
        if (result.stock_region != region or not isinstance(result.metrics, ComparisonMetrics) or
                not isclose(result.metrics.sheet_area_mm2, region.area_mm2, abs_tol=1e-9, rel_tol=1e-12)):
            raise ValueError("Reported stock disagrees with the submitted stock snapshot.")
        return result
    if snapshot["settings"]["mode"] == "baseline":
        return check(SolveResponse.model_validate(payload), "shelf_baseline_v1")

    comparison = ComparisonResponse.model_validate(payload)
    shelf = check(comparison.shelf, "shelf_baseline_v1")
    contour = check(comparison.contour, "contour_candidate_v1")

    def score(result):
        metric = result.metrics
        return metric.placed_area_mm2, metric.placed_count, -metric.occupied_height_mm

    recommended = contour.algorithm if score(contour) > score(shelf) else shelf.algorithm
    verified = comparison_result(shelf, contour, recommended)
    if (verified.recommended_algorithm != comparison.recommended_algorithm or
            verified.contour_minus_shelf != comparison.contour_minus_shelf):
        raise ValueError("Reported comparison disagrees with verified results.")
    return verified
