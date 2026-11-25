# Baseline nesting

The `shelf_baseline_v1` algorithm packs one rectangular sheet using each simple outline's axis-aligned bounding box. It handles concave outlines conservatively. It neither mirrors parts nor rotates them by arbitrary angles.

## Placement order

Expand each part into instances numbered from 1. The instance ID is the part ID followed by a colon and the decimal instance number. Sort by descending unrotated box height, descending unrotated box width, ascending case-sensitive part ID (UTF-8 byte order), then ascending numeric instance number. Input part order has no effect on placement.

Try existing shelves in creation order. Each shelf has a fixed height. In the first shelf with a fit, choose the allowed orientation with the smallest horizontal extent, breaking ties in favour of 0°. If no shelf fits, try a new shelf positioned above the last one. Minimize the new shelf height, then its width, then the angle. The first part in a shelf begins at the edge margin. Each subsequent part starts after the previous bounding box plus spacing. Shelves use the same spacing vertically. No trailing gap is reserved at a sheet edge.

An instance receives `exceeds_sheet_bounds` when every allowed orientation exceeds the usable dimensions of an empty sheet. Otherwise, a missed instance receives `not_placed_by_baseline`. Subsequent instances are still attempted. A missed instance records the heuristic outcome.

## Coordinate convention

All distances use millimetres, with X right and Y up. Rotate the source points counterclockwise about the origin, subtract the rotated bounding-box minimum, then add the returned placement `(x_mm, y_mm)`. The 90° rotation uses `(-y, x)`. Returned outlines have the original vertex order and omit an optional repeated closing pair. The workspace maps CAD Y to screen Y using `sheet.height_mm - y`.

Edge margin measures the minimum distance from a part to each sheet edge. Part spacing measures minimum separation between parts. Neither controls laser kerf. Validation permits exact boundary contact when the corresponding margin or spacing is zero, and accepts deficits up to 10⁻⁹ mm. The [polygon contract](geometry.md) governs the source geometry.

## Independent validation and metrics

The validator re-inspects source geometry, validates all references and counts, rebuilds each outline and its bounds, and checks every placed pair. Returned vertices must agree within 10⁻⁹ mm on each axis. The box separation is a broad-phase test. Overlapping boxes are checked with Clipper2 polygon intersection, including containment. Euclidean edge-to-edge distance checks use the unsnapped outlines, with a 10⁻⁹ mm clearance tolerance. Metrics come exclusively from the validator's recomputation.

Clipper2 2.0.1 uses 64-bit integer paths at 1,000,000 ticks per millimetre. Oriented local vertices and placement origins round to the nearest tick, with ties away from zero. Each rounding step can move a coordinate by at most 0.0000005 mm. Source coordinates are bounded to ±1,000,000 mm, so even an outline spanning both limits stays within 2 × 10¹² local ticks per axis. The snapped outline must pass native polygon inspection with the original vertex count. Geometry that collapses or becomes invalid at this precision produces a structured input error. The overlap threshold is 10⁻¹² mm² in the clipped result. Sub-grid features and overlaps can round differently from the original double-precision geometry. The source area and transformed output coordinates remain unsnapped. [Clipper2 Execute](https://angusj.com/clipper2/Docs/Units/Clipper.Engine/Classes/Clipper64/Functions/Execute.htm)

Utilization uses the sum of placed polygon areas divided by the full sheet area, including the margin, times 100. Unoccupied area is the full sheet area minus placed polygon area. A reusable remnant and actual scrap are separate calculations. Native solve and validation durations use a monotonic clock and include source geometry validation in each phase.

## HTTP request and response

Send JSON to `POST /api/nesting/solve`. Provide `sheet.width_mm` and `sheet.height_mm`, `edge_margin_mm`, `part_spacing_mm` and a `parts` array. Each part has `part_id`, `outline_mm` (XY pairs), positive integer `quantity` and `allowed_rotations` equal to `[0]` or `[0, 90]`. Send the outline from the DXF import response. Area and bounds are computed from the outline in native code.

Sheet dimensions must be finite, positive and at most 1,000,000 mm. The full sheet area must be representable as a positive floating-point value, and both dimensions must exceed twice the margin. Spacing and margin must be finite, nonnegative and at most 1,000,000 mm. IDs must be unique and nonblank, with at most 64 UTF-8 bytes. Each request is limited to 512 KiB, 64 part types, 256 expanded instances, 1,024 vertices per part, 8,192 source vertices across part types, and 65,536 vertices across expanded instances. The native polygon coordinate limit is ±1,000,000 mm.

HTTP 200 returns `status` (`complete`, `partial` or `empty`), `algorithm`, `validation_status`, `sheet`, `placements`, `unplaced`, `metrics`, `solve_duration_ms` and `validation_duration_ms`. Each placement includes a part ID, instance ID, rotation, position and transformed `outline_mm`. Each unplaced instance has its part ID, instance ID and reason. Counts are reconciled against the original request.

Malformed or invalid inputs return HTTP 400 or 422 and a structured `invalid_request` with `issues`. Oversized requests return HTTP 413 using the same structure. If independent validation fails, the service returns HTTP 500 with `layout_validation_failed` and [structured placement diagnostics](#placement-validation-diagnostics). The endpoint runs this bounded work in a threadpool and releases the Python GIL during native computation. Long-running optimized solves will require worker jobs.

## Placement validation diagnostics

The independent validator reconstructs each supported transform from saved or submitted source geometry. It checks the supplied outline for consistency and uses the reconstructed outline for containment, margins, overlap and spacing. Diagnostics use stable instance IDs of the form `part_id:ordinal`. Unknown or malformed references retain their reported IDs for investigation. They have no canonical outline unless the instance matches the saved part.

| Code | Interpretation |
| --- | --- |
| `out_of_bounds` | Reconstructed part extends past the stock's rectangular bounds. |
| `outside_stock_region` | Part crosses the actual remnant boundary, including concave notches. |
| `edge_margin_violation` | Part is inside the bounds but does not meet the requested stock-edge margin. |
| `overlap` | Reconstructed parts intersect with positive area above tolerance. Full containment also counts. |
| `part_spacing_violation` | Two parts have less than the required edge-to-edge separation. |
| `forbidden_rotation` | The requested transform uses an unsupported or unallowed rotation. |
| `duplicate_instance_id`, `unknown_part_id`, `invalid_instance_id` | An instance is repeated, refers to a missing part, or does not belong to the named part and quantity. |
| `count_mismatch`, `excess_quantity` | Placement and unplaced records do not reconcile. A count mismatch lists missing expected instance IDs when known. |
| `outline_mismatch`, `nonfinite_transform`, `invalid_unplaced_reason` | The result contains inconsistent geometry, non-finite coordinates, or an unsupported unplaced reason. |

Distances are in millimetres. `required_mm` is present for margin and spacing failures. `measured_mm` is available for the minimum rectangular edge clearance, which can be slightly negative within the containment tolerance. No penetration depth or closest-point distance is estimated. Existing distance tolerance is 10⁻⁹ mm. Polygon containment and overlap use the 10⁻⁶ mm contour grid and an area tolerance of 10⁻¹² mm². Touching is allowed at zero spacing.

For example, a part 1 mm from the rectangular stock edge with a 5 mm margin produces this violation:

```json
{"code":"edge_margin_violation","instance_ids":["panel:1"],"required_mm":5.0,"measured_mm":1.0}
```

The response includes a flat `violations` list capped at 64, with `violations_truncated`. The `diagnostics` array groups failures by algorithm, each with up to 64 violations and bounded geometry for implicated instances. A group includes the stock dimensions, actual polygon outline for a remnant, and up to 32 reconstructed outlines using at most 2,048 placement vertices. `preview_truncated` marks the preview limit. Geometry-free issues still have text and IDs. No contact-point or overlap-region witness is emitted.

A valid partial or empty layout retains its normal result status. Work limits describe the search and do not prove that the unplaced instances cannot fit.

## Contour candidate search

`contour_candidate_v1` tries three instance orders. Their primary keys descend by polygon area, maximum unrotated box dimension, and unrotated box height respectively. Ties descend by unrotated height and width, then ascend by part ID and instance number. Each allowed orientation is prepared once per search.

Candidates start at the usable lower-left origin. For each placed shape, additional candidates come from upper and right box edges paired with its lower/left edges or the sheet margin. Vertex offsets align oriented vertices on the two polygons, using up to eight evenly indexed vertices per outline, starting with index zero. With positive spacing the search also tries left, right, up, down, and upper-right shifts by the requested spacing. Candidates snap to the contour grid, with candidate origins raised to the next grid point at the edge margin when necessary. Sheet-feasible candidates are deduplicated and sorted by Y, then X, then rotation angle. The first polygon-feasible candidate wins. There is no grid fallback.

A comparison permits at most 24 instances and 64 normalized vertices per part for the contour attempt. The shelf baseline retains its general request limits. The contour attempt allows 2,000 candidate evaluations, 24,000 candidate constructions (including duplicates and filtered positions), and a cooperative 300 ms deadline, shared across all orders. Deadline checks occur between bounded operations. Completed placements survive a stop and all remaining instances are accounted for. The best independently validated attempt is returned. Finishing this search means the configured candidates were exhausted or each instance got its first feasible candidate for all three orders. A miss is not proof of infeasibility. Vertex sampling, limited offsets, grid rounding, greedy ordering and the work limits can miss fits.

Recommendations rank by placed polygon area, then placed count, then lower occupied height (highest placed Y measured from the sheet bottom, including the lower margin). The shelf baseline wins an exact tie. This prioritizes large parts when they increase total area, which may differ from a production schedule's priorities. Both strategy results retain their identifiers. Moving identical parts around the same sheet can reduce height while leaving utilization unchanged.

### Comparison API and harness

`POST /api/nesting/compare` accepts the same request as `/api/nesting/solve`. It returns separate `shelf` and `contour` strategies, the `recommended_algorithm` identifier, and signed `contour_minus_shelf` differences in utilization percentage points, placed area and placed count. Each strategy includes occupied height, native solve and validation durations, candidate evaluations, and a search completion flag and stop reason. A contour miss within sheet bounds has reason `not_placed_by_contour`. The baseline-only endpoint retains its existing response fields and reason codes. The geometry check rejects outlines that collapse at the documented contour precision on either route.

With the API running, execute `python3 fixtures/run_nesting_comparison.py --base-url http://127.0.0.1:8000`. The harness outputs JSON with fixture names, hashes of the request bodies, independently validated metrics, algorithm and stop identifiers, and measured durations. Timings vary with the host and are not performance assertions.
