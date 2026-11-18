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

The validator re-inspects source geometry, checks all instance references and counts, checks allowed rotations and coordinates, and rebuilds each transformed outline and bounding box from the request. Returned vertices must agree within 10⁻⁹ mm on each axis. It checks boundary and margin distances and requires each pair of boxes to have the requested separation along at least one axis within tolerance. Positive overlap larger than the tolerance on both axes is rejected. This can reject valid interlocking outlines or layouts with diagonal clearance. Contour-aware packing will need a corresponding validator.

Utilization uses the sum of placed polygon areas divided by the full sheet area, including the margin, times 100. Unoccupied area is the full sheet area minus placed polygon area. A reusable remnant and actual scrap are separate calculations. Native solve and validation durations use a monotonic clock and include source geometry validation in each phase.

## HTTP request and response

Send JSON to `POST /api/nesting/solve`. Provide `sheet.width_mm` and `sheet.height_mm`, `edge_margin_mm`, `part_spacing_mm` and a `parts` array. Each part has `part_id`, `outline_mm` (XY pairs), positive integer `quantity` and `allowed_rotations` equal to `[0]` or `[0, 90]`. Send the outline from the DXF import response. Area and bounds are computed from the outline in native code.

Sheet dimensions must be finite, positive and at most 1,000,000 mm. The full sheet area must be representable as a positive floating-point value, and both dimensions must exceed twice the margin. Spacing and margin must be finite, nonnegative and at most 1,000,000 mm. IDs must be unique and nonblank, with at most 64 UTF-8 bytes. Each request is limited to 512 KiB, 64 part types, 256 expanded instances, 1,024 vertices per part, 8,192 source vertices across part types, and 65,536 vertices across expanded instances. The native polygon coordinate limit is ±1,000,000 mm.

HTTP 200 returns `status` (`complete`, `partial` or `empty`), `algorithm`, `validation_status`, `sheet`, `placements`, `unplaced`, `metrics`, `solve_duration_ms` and `validation_duration_ms`. Each placement includes a part ID, instance ID, rotation, position and transformed `outline_mm`. Each unplaced instance has its part ID, instance ID and reason. Counts are reconciled against the original request.

Malformed or invalid inputs return HTTP 400 or 422 and a structured `invalid_request` with `issues`. Oversized requests return HTTP 413 using the same structure. If independent validation fails, the service returns HTTP 500 with `layout_validation_failed` and a `violations` array containing codes and implicated instance IDs. The endpoint runs this bounded work in a threadpool and releases the Python GIL during native computation. Long-running optimized solves will require worker jobs.
