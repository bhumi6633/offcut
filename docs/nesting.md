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
