# Search-only rectangle overlap shortcut

## What the profile showed

Baseline `e01f610fc2ccad3c5485ffa03327abdd96e4d246`. Optimized engine `965ca9c609dd68acc1bfc9ea4d63e5d6e2e04e8c`. Both measured checkouts were clean. Measurements used an Apple M3 with 8 GiB RAM, macOS 15.0.1, and Homebrew Clang 18.1.8. The locked Python extension was built in Release with `-O3 -DNDEBUG -g` and stripping disabled for both builds.

macOS `sample` could not attach to Python without elevated system privileges. A separate instrumented build used steady-clock timers around each phase and emitted one aggregate line per process after 200 contour solves. Construction includes candidate generation and deduplication. The inner edge timer also counts calls from internal validation and is used only to bound the importance of that path. Extra timer calls add overhead and make these phase shares approximate. The timed comparison used instrument-free binaries. [Instrumentation patch](profile.patch) · [Profile output](profile.txt)

| Fixture | Construction share | Stock containment share | Part clearance share |
| --- | ---: | ---: | ---: |
| Mixed sizes | 9% | — | 77% |
| Larger octagon job | 52% | — | 36% |
| Slanted remnant | 8% | 65% | 17% |

On mixed sizes, part clearance took about 465 ms across 200 solves. The edge-distance path accounted for under 6 ms, pointing to polygon intersection as the target. Containment remains the largest measured cost on slanted stock.

## What changed

The search recognizes exact four-corner axis-aligned rectangles on the existing integer grid. When two such rectangles overlap by at least two ticks on each axis, their intersection necessarily exceeds the one-square-tick area threshold. Search can reject the candidate without constructing a Clipper intersection. Contact, thin intersections, nonrectangles, all spacing checks and all stock containment checks retain the original path. The independent validator still uses the original Clipper intersection. The shortcut adds no cache and does not change candidate order, accounting, cancellation checkpoints, budget checks, or placement ranking.

The regression compares shortcut decisions with original clearance for rotated rectangles, concave and slanted outlines, contact, sub-tick slivers, positive spacing, and placements near the coordinate limit. The Release and ASan/UBSan native suites passed all 27 cases. The Python/native suite passed all 139 tests against isolated PostgreSQL 14.18.

## Results

With the 5,000 ms safeguard inactive, all 960 paired rows matched on every field except timing, including exact layout hashes, area, counts, evaluations, validation and stop reason. Both builds used 2,000 candidate evaluations and 24,000 constructions per solve. Recognizing an overlap advances the same search without changing its raw contour output. Shelf and recommendation data remain separate in the archive.

Mixed sizes improved from 2.763 to 0.977 ms median search time, a 64.7% reduction. The slanted remnant improved 15.2%. The construction-limited octagon workload had a 1.0% higher median and overlapping timing ranges. Rotation only and the geometry-limit case were each about 0.04 microseconds slower at the median. Samples on the other near-unchanged cases were also too short for strong timing conclusions. [Per-fixture distributions, area, counts, and stops](distributions.md)

Under an equal 2 ms search deadline, mixed sizes went from a median of 7 placed parts to 8 and stopped at the evaluation cap in every optimized trial. Slanted stock moved from a median of 5 to 6 and still reached the deadline in every trial. One optimized octagon trial stopped at the deadline with 10 parts instead of 11. A focused follow-up of 80 trials per build returned 11 in every trial. The observed lower result remains in the report. Short deadlines are sensitive to scheduling, and native solve time includes setup outside the internal deadline. Every applicable measured layout passed independent validation. The measurements cover one machine and synthetic fixtures. Memory usage was not measured. [Raw harness reports, including the initial baseline and follow-up](raw-results.json.gz)

## Reproduce

Use two clean checkouts of the revisions above. Set `before` and `after` to their absolute paths and `out` to an absolute output directory. Run the following with Bash from either checkout using uv 0.9.26 and Python 3.12. The harness records hashes, settings, algorithm order, metrics, stop reasons, and validation results in each output directory.

```bash
export CXX=/opt/homebrew/bin/clang++
export CMAKE_ARGS='-DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -g" -DCMAKE_EXPORT_COMPILE_COMMANDS=ON'
export SKBUILD_INSTALL_STRIP=false

for tree in "$before" "$after"; do
  (cd "$tree" && uv --directory apps/api sync --locked \
    --reinstall-package offcut-engine --refresh-package offcut-engine)
done

for deadline in 5000 2; do
  for block in 1 2 3 4 5 6; do
    order=(before after)
    if (( block % 2 == 0 )); then order=(after before); fi
    for variant in "${order[@]}"; do
      (cd "${!variant}" && apps/api/.venv/bin/python fixtures/run_nesting_comparison.py \
        --warmups 3 --repetitions 8 --deadline-ms "$deadline" \
        --output "$out/$deadline-$block-$variant")
    done
  done
done
```

The initial baseline used four warmups and 20 repetitions with a 5,000 ms deadline. For the focused repeat, use four alternating blocks and add `--fixture large_budget --repetitions 20` at 2 ms. For profiling, apply `profile.patch` with `git apply --unidiff-zero /absolute/path/to/profile.patch` in a disposable baseline checkout and rebuild with the same flags. From its root, repeat this command with `mixed_sizes`, `large_budget`, `irregular_slanted`, and `spacing_partial`.

```bash
PYTHONPATH=fixtures apps/api/.venv/bin/python - mixed_sizes <<'PY'
import sys
import run_nesting_comparison as bench

_, (case,) = bench.read_fixtures("all", {sys.argv[1]})
for _ in range(200):
    bench.engine.benchmark_contour(case[1], 2000, 24000, 5000)
PY
```

Earlier benchmark reports remain historical. The prior milestone's local container run passed. Its hosted run passed native, API, sanitizer, and Compose checks and failed a narrow-screen Chrome assertion. Container and hosted CI checks were not repeated for this native change. [Hosted run](https://github.com/bhumi6633/offcut/actions/runs/44460377434)
