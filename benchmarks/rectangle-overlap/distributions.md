# Raw contour comparisons

Times are native search milliseconds, shown as median [min–max]. Shelf and recommendation rows are retained in the raw JSON.

## Fixed work, 5,000 ms safeguard

| Fixture | Before ms | After ms | Median Δ | Placed count / area (mm²) | Stop |
| --- | ---: | ---: | ---: | --- | --- |
| exact_tie | 0.045562 [0.040333–0.10287] | 0.017292 [0.016458–0.031709] | -62.0% | 4 / 24000 | completed |
| interlocking | 0.024 [0.021791–0.036209] | 0.023521 [0.021917–0.17204] | -2.0% | 2 / 10000 | completed |
| rotation_only | 0.001792 [0.001583–0.012458] | 0.001833 [0.001625–0.005333] | +2.3% | 1 / 6000 | completed |
| spacing_partial | 0.064688 [0.057291–0.16346] | 0.026083 [0.025375–0.028959] | -59.7% | 2 / 12000 | completed |
| geometry_limit | 0.002042 [0.001792–0.017334] | 0.002083 [0.001833–0.022083] | +2.0% | 0 / 0 | geometry_limit |
| mixed_sizes | 2.7629 [2.5682–3.5288] | 0.97658 [0.87975–2.0932] | -64.7% | 8 / 14500 | evaluation_budget |
| oversized | 0.010625 [0.009375–0.012792] | 0.0057705 [0.005417–0.021583] | -45.7% | 2 / 800 | completed |
| large_budget | 1.3438 [1.255–1.5675] | 1.3574 [1.2659–3.0026] | +1.0% | 11 / 253 | construction_budget |
| irregular_l | 0.010084 [0.009583–0.0125] | 0.009875 [0.00875–0.01475] | -2.1% | 1 / 4000 | completed |
| irregular_slanted | 3.7923 [3.626–4.5719] | 3.2154 [2.9569–12.424] | -15.2% | 7 / 1200 | evaluation_budget |

## Equal 2 ms deadline

| Fixture | Before ms | After ms | Placed before → after | Area before → after (mm²) | Stops before → after |
| --- | ---: | ---: | --- | --- | --- |
| exact_tie | 0.043291 [0.040417–0.05] | 0.017604 [0.016708–0.021292] | 4 [4–4] → 4 [4–4] | 24000 [24000–24000] → 24000 [24000–24000] | completed ×48 → completed ×48 |
| interlocking | 0.02277 [0.021875–0.027125] | 0.023771 [0.022291–0.064958] | 2 [2–2] → 2 [2–2] | 10000 [10000–10000] → 10000 [10000–10000] | completed ×48 → completed ×48 |
| rotation_only | 0.00175 [0.001625–0.002167] | 0.0018125 [0.001542–0.002375] | 1 [1–1] → 1 [1–1] | 6000 [6000–6000] → 6000 [6000–6000] | completed ×48 → completed ×48 |
| spacing_partial | 0.062021 [0.057417–0.20408] | 0.027042 [0.02525–0.071917] | 2 [2–2] → 2 [2–2] | 12000 [12000–12000] → 12000 [12000–12000] | completed ×48 → completed ×48 |
| geometry_limit | 0.002125 [0.001958–0.002958] | 0.001979 [0.001792–0.014292] | 0 [0–0] → 0 [0–0] | 0 [0–0] → 0 [0–0] | geometry_limit ×48 → geometry_limit ×48 |
| mixed_sizes | 2.0189 [2.0167–3.706] | 0.99492 [0.91538–1.6958] | 7 [5–7] → 8 [8–8] | 13625 [11875–13625] → 14500 [14500–14500] | deadline ×48 → evaluation_budget ×48 |
| oversized | 0.010875 [0.009–0.035459] | 0.005541 [0.005208–0.007042] | 2 [2–2] → 2 [2–2] | 800 [800–800] → 800 [800–800] | completed ×48 → completed ×48 |
| large_budget | 1.3727 [1.2841–1.9539] | 1.3581 [1.2377–2.0512] | 11 [11–11] → 11 [10–11] | 253 [253–253] → 253 [230–253] | construction_budget ×48 → construction_budget ×47, deadline ×1 |
| irregular_l | 0.0098125 [0.009–0.018458] | 0.0094795 [0.009–0.015667] | 1 [1–1] → 1 [1–1] | 4000 [4000–4000] → 4000 [4000–4000] | completed ×48 → completed ×48 |
| irregular_slanted | 2.0194 [2.0168–3.2269] | 2.0207 [2.011–2.0307] | 5 [3–5] → 6 [5–6] | 1000 [800–1000] → 1100 [1000–1100] | deadline ×48 → deadline ×48 |
| large_budget (follow-up) | 1.3378 [1.2424–1.962] | 1.3268 [1.237–1.8042] | 11 [11–11] → 11 [11–11] | 253 [253–253] → 253 [253–253] | construction_budget ×80 → construction_budget ×80 |
