import csv
import hashlib
import json
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def test_benchmark_cli_smoke(tmp_path):
    subprocess.run([
        sys.executable, str(ROOT / "fixtures/run_nesting_comparison.py"),
        "--suite", "correctness", "--fixture", "exact_tie", "--fixture", "interlocking",
        "--fixture", "irregular_l", "--warmups", "1", "--repetitions", "2",
        "--deadline-ms", "5000", "--output", str(tmp_path),
    ], check=True, cwd=ROOT)

    report = json.loads((tmp_path / "results.json").read_text())
    assert report["schema_version"] == report["fixture_schema_version"] == 1
    assert len(report["environment"]["source_commit"]) == 40
    assert report["environment"]["compiler"]
    assert len(report["rows"]) == 12
    for fixture in report["fixtures"]:
        source = ROOT / "fixtures" / fixture["file"]
        assert hashlib.sha256(source.read_bytes()).hexdigest() == fixture["sha256"]
    with (tmp_path / "trials.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(report["rows"])
    assert rows[0].keys() == report["rows"][0].keys()

    for group in report["summary"]:
        attempts = [row for row in report["rows"]
                    if row["fixture"] == group["fixture"] and row["algorithm"] == group["algorithm"]]
        if group["fixture"] == "irregular_l" and group["algorithm"] == "shelf_baseline_v1":
            assert group["not_applicable"] == 2
            assert all(row["validation"] is None for row in attempts)
            continue
        assert group["validated"] == 2
        assert group["deadline_stops"] == group["failures"] == 0
        assert {row["order"] for row in attempts} == {1, 2}
        assert len({row["layout_sha256"] for row in attempts}) == 1
        duration = [row["solve_ms"] for row in attempts]
        assert group["solve_ms"] == {
            "min": min(duration), "max": max(duration), "median": statistics.median(duration),
        }
        for row in attempts:
            assert row["placed_count"] + row["unplaced_count"] == row["requested_count"]
            assert row["utilization_percent"] == pytest.approx(
                100 * row["placed_area_mm2"] / row["stock_area_mm2"])

    for pick in report["recommendations"]:
        attempts = [row for row in report["rows"] if row["fixture"] == pick["fixture"]
                    and row["repetition"] == pick["repetition"] and row["validation"]]
        assert pick["combined_native_ms"] == pytest.approx(sum(
            row["solve_ms"] + row["internal_validation_ms"] + row["independent_validation_ms"]
            for row in attempts))
        assert (pick["algorithm"], pick["contour_delta_percentage_points"]) == {
            "interlocking": ("contour_candidate_v1", 36),
            "exact_tie": ("shelf_baseline_v1", 0),
            "irregular_l": ("contour_stock_v2", None),
        }[pick["fixture"]]
    assert "percentage points" in (tmp_path / "summary.md").read_text()
