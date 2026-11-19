# Offcut synthetic benchmark

Source commit `c5efaecb351799f159576f21f25c6f6ae76cd6f3`, dirty tree `true`. Engine 0.1.0, Clang 18.1.8, Release on macOS-15.0.1-arm64-arm-64bit.
2 warm-up(s) and 5 measured trial(s) per fixture. Algorithm order alternated. Contour budget: 2000 evaluations, 24000 constructions, 300 ms.

| Fixture | Algorithm | Valid / attempted | Solve ms median (range) | Validation ms median (range) | Placed median | Utilization % median | Stops |
| --- | --- | --- | --- | --- | --- | --- | --- |
| exact_tie | `shelf_baseline_v1` | 5/5 | 0.000667 (0.000583–0.00075) | 0.0015 (0.001416–0.001542) | 4 (4–4) | 100 (100–100) | completed (5) |
| exact_tie | `contour_candidate_v1` | 5/5 | 0.04437 (0.04304–0.04671) | 0.005707 (0.005376–0.00575) | 4 (4–4) | 100 (100–100) | completed (5) |
| interlocking | `shelf_baseline_v1` | 5/5 | 0.000583 (0.000459–0.000584) | 0.001375 (0.001333–0.001417) | 1 (1–1) | 64 (64–64) | completed (5) |
| interlocking | `contour_candidate_v1` | 5/5 | 0.02367 (0.02221–0.02446) | 0.009625 (0.009417–0.01013) | 2 (2–2) | 100 (100–100) | completed (5) |
| rotation_only | `shelf_baseline_v1` | 5/5 | 0.00025 (0.000208–0.00025) | 0.001041 (0.000959–0.001084) | 1 (1–1) | 100 (100–100) | completed (5) |
| rotation_only | `contour_candidate_v1` | 5/5 | 0.001708 (0.001666–0.001833) | 0.003624 (0.003417–0.003792) | 1 (1–1) | 100 (100–100) | completed (5) |
| spacing_partial | `shelf_baseline_v1` | 5/5 | 0.000459 (0.000417–0.000541) | 0.001125 (0.001083–0.001208) | 2 (2–2) | 97.56 (97.56–97.56) | completed (5) |
| spacing_partial | `contour_candidate_v1` | 5/5 | 0.06654 (0.06463–0.07083) | 0.004459 (0.004209–0.004582) | 2 (2–2) | 97.56 (97.56–97.56) | completed (5) |
| geometry_limit | `shelf_baseline_v1` | 5/5 | 0.002167 (0.002167–0.0025) | 0.009333 (0.009083–0.009792) | 25 (25–25) | 100 (100–100) | completed (5) |
| geometry_limit | `contour_candidate_v1` | 5/5 | 0.002125 (0.002042–0.002459) | 0.01 (0.009792–0.01067) | 0 (0–0) | 0 (0–0) | geometry_limit (5) |
| mixed_sizes | `shelf_baseline_v1` | 5/5 | 0.002416 (0.001958–0.003708) | 0.0065 (0.005958–0.007917) | 9 (9–9) | 61.01 (61.01–61.01) | completed (5) |
| mixed_sizes | `contour_candidate_v1` | 5/5 | 3.042 (2.943–3.265) | 0.0125 (0.01104–0.01425) | 8 (8–8) | 59.67 (59.67–59.67) | evaluation_budget (5) |
| oversized | `shelf_baseline_v1` | 5/5 | 0.000666 (0.000584–0.000667) | 0.001625 (0.001542–0.001709) | 2 (2–2) | 32 (32–32) | completed (5) |
| oversized | `contour_candidate_v1` | 5/5 | 0.01087 (0.01038–0.01171) | 0.005875 (0.005625–0.006125) | 2 (2–2) | 32 (32–32) | completed (5) |
| large_budget | `shelf_baseline_v1` | 5/5 | 0.002375 (0.00225–0.00275) | 0.0095 (0.009458–0.01013) | 24 (24–24) | 2.156 (2.156–2.156) | completed (5) |
| large_budget | `contour_candidate_v1` | 5/5 | 1.356 (1.348–1.375) | 0.014 (0.01358–0.01437) | 11 (11–11) | 0.9883 (0.9883–0.9883) | construction_budget (5) |
| irregular_l | `shelf_baseline_v1` | N/A | — | — | — | — | — |
| irregular_l | `contour_stock_v2` | 5/5 | 0.01033 (0.01013–0.01075) | 0.009084 (0.008875–0.009416) | 1 (1–1) | 62.5 (62.5–62.5) | completed (5) |
| irregular_slanted | `shelf_baseline_v1` | N/A | — | — | — | — | — |
| irregular_slanted | `contour_stock_v2` | 5/5 | 4.275 (4–5.175) | 0.03729 (0.02967–0.03854) | 7 (7–7) | 26.37 (26.37–26.37) | evaluation_budget (5) |

## Recommendations and deltas

| Fixture | Recorded recommendations | Contour minus shelf, percentage points median (range) | Combined native ms median (range) |
| --- | --- | --- | --- |
| exact_tie | shelf_baseline_v1 | 0 (0–0) | 0.05229 (0.05071–0.05471) |
| interlocking | contour_candidate_v1 | 36 (36–36) | 0.03488 (0.03363–0.03659) |
| rotation_only | shelf_baseline_v1 | 0 (0–0) | 0.006623 (0.006374–0.006834) |
| spacing_partial | shelf_baseline_v1 | 0 (0–0) | 0.07254 (0.07042–0.077) |
| geometry_limit | shelf_baseline_v1 | -100 (-100–-100) | 0.02363 (0.02308–0.02525) |
| mixed_sizes | shelf_baseline_v1 | -1.337 (-1.337–-1.337) | 3.061 (2.966–3.29) |
| oversized | shelf_baseline_v1 | 0 (0–0) | 0.01921 (0.01821–0.02021) |
| large_budget | shelf_baseline_v1 | -1.168 (-1.168–-1.168) | 1.382 (1.374–1.402) |
| irregular_l | contour_stock_v2 | — | 0.01942 (0.019–0.02017) |
| irregular_slanted | contour_stock_v2 | — | 4.312 (4.03–5.213) |

Native solve times exclude compilation, fixture decoding, HTTP, and the database. Validation includes all internal contour validation and a separate full check of the returned layout. Combined times include both applicable solver attempts and their validation. Shelf and contour may perform different amounts of work.

Valid deadline-stopped partial results are counted as validated and their stops remain visible. Occupied height is a separate metric in the raw data. Equal placed parts on the same stock give equal utilization.

These are synthetic fixtures on one machine and build. They describe placement behavior and measured work for those fixtures. The timings support no tail-latency, factory cost, or production savings claims.
