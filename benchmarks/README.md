# Native solver benchmarks

From the repository root, install the locked API environment and run the existing comparison CLI directly against the compiled engine.

```sh
uv --directory apps/api sync --locked
apps/api/.venv/bin/python fixtures/run_nesting_comparison.py --suite all \
  --warmups 2 --repetitions 7 --deadline-ms 300 --output benchmarks/generated/local
```

The CLI writes `results.json`, `trials.csv`, and `summary.md`. The versioned JSON report is the source for the Markdown and includes per-fixture settings and SHA-256 content hashes, environment metadata, raw trials, aggregate medians and ranges, and per-trial recommendations. The default generated output directory is ignored. Use `--suite correctness` or `--suite evaluation` to select a fixture family, or repeat `--fixture FIXTURE_ID` to select named cases. [Fixture manifest](../fixtures/benchmark_fixtures.json)

The same request goes to shelf and contour for rectangular stock. Shelf has no candidate search deadline and is bounded by the input limits. The two applicable attempts use their own native timers and alternate order after warm-up. On polygon stock the shelf entry is recorded as inapplicable. The harness checks each returned layout with the native validator and exits with status 1 if a timed trial fails validation. A valid partial result that hits the deadline remains visible as a deadline stop.

Native solve time includes engine geometry preparation and excludes internal validation, process startup, fixture parsing, compilation, HTTP, and database work. Internal validation time counts all contour attempts. Independent validation time measures a separate native check on the returned layout. Combined recommendation time is the sum of the applicable attempts and both forms of validation. Recommendations use placed polygon area, then placed count, then lower occupied height, with shelf preferred on an exact tie. Utilization deltas are contour minus shelf in percentage points.

The standard Python test suite runs a small deterministic smoke test with a fixed work budget and generous deadline. There are no CI speed assertions.

```sh
uv --directory apps/api run --locked python -m pytest tests/test_benchmarks.py
```

## Measured reference run

The [generated summary](representative/summary.md), [raw JSON](representative/results.json), and [trial CSV](representative/trials.csv) were captured together on one arm64 macOS host using the Clang 18.1.8 Release build. The source commit is recorded in the report. The dirty-tree flag reflects the pre-existing staged frontend archive.

```sh
apps/api/.venv/bin/python fixtures/run_nesting_comparison.py --suite all \
  --warmups 2 --repetitions 5 --deadline-ms 300 --output benchmarks/generated/representative
```

All 90 applicable measured layouts validated. Shelf was inapplicable for 10 polygon-stock entries. There were no deadline stops. Contour improved interlocking utilization by 36 percentage points, trailed shelf by 1.34 points on mixed sizes and 1.17 points on the larger bounded job, and hit its geometry limit on the 25-instance fixture. Four rectangular fixtures tied on utilization. The result is specific to this synthetic fixture suite, work budget, machine, and build. Five repetitions support a median and observed range.

## Engine performance investigation

The [rectangle overlap performance note](rectangle-overlap/README.md) records the measured bottleneck, the search-only shortcut, and before-and-after results under fixed work and equal deadlines.
