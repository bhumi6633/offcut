# Offcut synthetic benchmark

Source commit `f5d923ba04e4702687580f52a5a05d688ead7c0c`, dirty tree `false`. Engine 0.1.0, Clang 18.1.8, Release on macOS-15.0.1-arm64-arm-64bit.
2 warm-up(s) and 5 measured trial(s) per fixture. Algorithm order alternated. Contour budget: 2000 evaluations, 24000 constructions, 300 ms.

| Fixture | Algorithm | Valid / attempted | Solve ms median (range) | Validation ms median (range) | Placed median | Utilization % median | Stops |
| --- | --- | --- | --- | --- | --- | --- | --- |
| exact_tie | `shelf_baseline_v1` | 5/5 | 0.000666 (0.000583–0.000708) | 0.001542 (0.001541–0.001792) | 4 (4–4) | 100 (100–100) | completed (5) |
| exact_tie | `contour_candidate_v1` | 5/5 | 0.04387 (0.04333–0.05029) | 0.005709 (0.005667–0.006084) | 4 (4–4) | 100 (100–100) | completed (5) |
| interlocking | `shelf_baseline_v1` | 5/5 | 0.000417 (0.000416–0.000458) | 0.001458 (0.001375–0.0015) | 1 (1–1) | 64 (64–64) | completed (5) |
| interlocking | `contour_candidate_v1` | 5/5 | 0.02471 (0.02383–0.02558) | 0.009834 (0.009541–0.01058) | 2 (2–2) | 100 (100–100) | completed (5) |
| rotation_only | `shelf_baseline_v1` | 5/5 | 0.000208 (0.000166–0.000208) | 0.001 (0.000959–0.001042) | 1 (1–1) | 100 (100–100) | completed (5) |
| rotation_only | `contour_candidate_v1` | 5/5 | 0.001833 (0.00175–0.001875) | 0.003708 (0.003416–0.003832) | 1 (1–1) | 100 (100–100) | completed (5) |
| spacing_partial | `shelf_baseline_v1` | 5/5 | 0.000417 (0.000416–0.0005) | 0.001208 (0.001084–0.00125) | 2 (2–2) | 97.56 (97.56–97.56) | completed (5) |
| spacing_partial | `contour_candidate_v1` | 5/5 | 0.06379 (0.06104–0.064) | 0.004124 (0.004083–0.00425) | 2 (2–2) | 97.56 (97.56–97.56) | completed (5) |
| geometry_limit | `shelf_baseline_v1` | 5/5 | 0.00225 (0.002208–0.0025) | 0.009417 (0.009166–0.01) | 25 (25–25) | 100 (100–100) | completed (5) |
| geometry_limit | `contour_candidate_v1` | 5/5 | 0.002041 (0.002–0.002208) | 0.01033 (0.009917–0.01079) | 0 (0–0) | 0 (0–0) | geometry_limit (5) |
| mixed_sizes | `shelf_baseline_v1` | 5/5 | 0.001625 (0.001458–0.001708) | 0.005584 (0.00525–0.005833) | 9 (9–9) | 61.01 (61.01–61.01) | completed (5) |
| mixed_sizes | `contour_candidate_v1` | 5/5 | 2.744 (2.729–2.831) | 0.01033 (0.01013–0.01092) | 8 (8–8) | 59.67 (59.67–59.67) | evaluation_budget (5) |
| oversized | `shelf_baseline_v1` | 5/5 | 0.0005 (0.0005–0.000666) | 0.001625 (0.001625–0.001959) | 2 (2–2) | 32 (32–32) | completed (5) |
| oversized | `contour_candidate_v1` | 5/5 | 0.01046 (0.01029–0.011) | 0.005708 (0.005501–0.005915) | 2 (2–2) | 32 (32–32) | completed (5) |
| large_budget | `shelf_baseline_v1` | 5/5 | 0.002375 (0.002208–0.002667) | 0.009875 (0.009416–0.01) | 24 (24–24) | 2.156 (2.156–2.156) | completed (5) |
| large_budget | `contour_candidate_v1` | 5/5 | 1.33 (1.322–1.38) | 0.01413 (0.01379–0.01462) | 11 (11–11) | 0.9883 (0.9883–0.9883) | construction_budget (5) |
| irregular_l | `shelf_baseline_v1` | N/A | — | — | — | — | — |
| irregular_l | `contour_stock_v2` | 5/5 | 0.009959 (0.00975–0.01054) | 0.008585 (0.00846–0.008874) | 1 (1–1) | 62.5 (62.5–62.5) | completed (5) |
| irregular_slanted | `shelf_baseline_v1` | N/A | — | — | — | — | — |
| irregular_slanted | `contour_stock_v2` | 5/5 | 3.705 (3.694–3.796) | 0.02617 (0.02542–0.02654) | 7 (7–7) | 26.37 (26.37–26.37) | evaluation_budget (5) |

## Recommendations and deltas

| Fixture | Recorded recommendations | Contour minus shelf, percentage points median (range) | Combined native ms median (range) |
| --- | --- | --- | --- |
| exact_tie | shelf_baseline_v1 | 0 (0–0) | 0.05171 (0.05117–0.05888) |
| interlocking | contour_candidate_v1 | 36 (36–36) | 0.03629 (0.03525–0.03804) |
| rotation_only | shelf_baseline_v1 | 0 (0–0) | 0.006749 (0.006374–0.006791) |
| spacing_partial | shelf_baseline_v1 | 0 (0–0) | 0.06963 (0.06663–0.06979) |
| geometry_limit | shelf_baseline_v1 | -100 (-100–-100) | 0.02408 (0.02337–0.0255) |
| mixed_sizes | shelf_baseline_v1 | -1.337 (-1.337–-1.337) | 2.762 (2.746–2.849) |
| oversized | shelf_baseline_v1 | 0 (0–0) | 0.01842 (0.01821–0.01921) |
| large_budget | shelf_baseline_v1 | -1.168 (-1.168–-1.168) | 1.357 (1.348–1.407) |
| irregular_l | contour_stock_v2 | — | 0.01854 (0.01821–0.01942) |
| irregular_slanted | contour_stock_v2 | — | 3.731 (3.72–3.823) |

Native solve times exclude compilation, fixture decoding, HTTP, and the database. Validation includes all internal contour validation and a separate full check of the returned layout. Combined times include both applicable solver attempts and their validation. Shelf and contour may perform different amounts of work.

Valid deadline-stopped partial results are counted as validated and their stops remain visible. Occupied height is a separate metric in the raw data. Equal placed parts on the same stock give equal utilization.

These are synthetic fixtures on one machine and build. They describe placement behavior and measured work for those fixtures. The timings support no tail-latency, factory cost, or production savings claims.
