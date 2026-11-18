# Nesting on confirmed remnants

A confirmed, available remnant can be selected for a compatible saved job. The server reads the stock revision, material, thickness and polygon from inventory. A client may submit draft sheet dimensions, but the selected stock is authoritative. Selecting or solving leaves stock available. Explicitly confirming a completed cut uses the existing atomic inventory transaction.

## Geometry and frames

Snapshot schema 2 includes `stock.region` when stock is selected. Region schema 1 records its kind, local bounds, area, and `stock_local_xy_mm_y_up` coordinate frame. Polygon stock adds its complete hole-free outline and `parent_origin_mm`. Rectangle stock uses its dimensions and bounds. The stock region, identity and revision participate in the input fingerprint. Existing schema 1 rectangular runs and proposals remain readable.

The version 1 inventory adapter uses the existing normalized child outline as stored. It derives the origin in the parent frame from the minimum X and Y of the immutable completion's placed outline. It does not change historical coordinates. A child point maps to its parent by adding this origin. Any imported rotation is already reflected in the child's stored outline, while the original submitted rotation and placement remain in the completion. Repeating the translation along the lineage maps a descendant back to the root, within floating-point precision.

The candidate checker and independent validator use Clipper2 difference to find area outside the actual polygon. The bounding box may quickly exclude a placement, but cannot prove containment. The difference is measured on the existing 1,000,000-ticks-per-mm grid, with outside area over 10⁻¹² mm² rejected. Boundary distances use unsnapped edge segments. Positive margin requires Euclidean clearance from every stock edge, with a 10⁻⁹ mm tolerance. At zero margin, shared boundaries are permitted at grid precision. Spacing applies between parts. Both remain geometric distances.

Utilization uses actual placed polygon area divided by the actual stock area. The existing metrics field `sheet_area_mm2` contains that actual area for either stock kind. Missing notches are outside the stock. Saved layout previews are rendered from the stored stock region and stored placements.

## Search and API

`POST /api/jobs/{id}/runs` uses `contour_stock_v2` for polygon stock when called in comparison mode. The response has one validated strategy and `baseline_applicable: false`. A baseline-only request on polygon stock returns `baseline_not_applicable`. Rectangle requests retain the established baseline and comparison responses. Current stock is never passed to the rectangular baseline as a bounding-box substitute.

The irregular strategy uses the three existing instance orders and the Y, X, then rotation candidate tie-break. In addition to the existing placed-part candidates, it aligns up to eight evenly indexed oriented part vertices to up to 16 evenly indexed stock vertices. It tries the unshifted offsets and eight axis or diagonal offsets using the required margin. A 5 × 5 grid, with both endpoints on each usable bounding-box axis included, adds coarse positions. Those positions still require full stock containment and clearance. The search uses the existing 2,000 evaluation, 24,000 construction, 300 ms, 24-instance and 64-vertices-per-part limits. It skips stock contours over 128 vertices with a valid empty result and a geometry-limit stop reason. The selected result is independently validated.

Sampling, axis-aligned offsets, the coarse grid, greedy order and work limits can miss placements. In particular, a tight fit along a slanted boundary can fall between sampled positions, or a usable notch can lie between sampled vertices. Unplaced or empty layouts do not establish infeasibility.

## Completing another generation

The nominal remainder is the actual stock polygon minus the placed union. The existing region contract preserves holes and connected components. Only separate, hole-free retained outlines can be physically confirmed. The completion uses the same parent revision lock, attestation, idempotency and rollback rules for every generation. Database constraints prevent revising confirmed geometry or parent links. A confirmed child must name the existing parent and an immutable completion that records that child. The generation history endpoint `GET /api/stock/{id}/lineage` lists the selected item and up to 63 ancestors in root-to-child order, with an explicit truncation flag when needed.

The nominal calculation does not model kerf or damage. There is no correction or reversal workflow. The fixture's zero spacing and margin are mathematical settings for verification.
