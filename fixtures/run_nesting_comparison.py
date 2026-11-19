"""Compare real compiled Offcut solvers on versioned synthetic fixtures."""

import argparse
import csv
import hashlib
import json
import platform
import statistics
import subprocess
from importlib.metadata import version
from pathlib import Path

import offcut_engine as engine

ROOT = Path(__file__).resolve().parent
SHELF = "shelf_baseline_v1"
CONTOUR = "contour_candidate_v1"
IRREGULAR = "contour_stock_v2"
ROW_FIELDS = (
    "fixture", "fixture_sha256", "suite", "stock_kind", "repetition", "order", "algorithm", "status",
    "validation", "requested_count", "placed_count", "unplaced_count", "placed_area_mm2", "stock_area_mm2",
    "utilization_percent", "occupied_height_mm", "candidate_evaluations", "stop_reason", "search_complete",
    "solve_ms", "internal_validation_ms", "independent_validation_ms", "layout_sha256", "failure_codes",
)


def content_hash(content):
    return hashlib.sha256(content).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT.parent, text=True).strip()


def read_fixtures(suite, requested):
    manifest = json.loads((ROOT / "benchmark_fixtures.json").read_text())
    if manifest["schema_version"] != 1:
        raise ValueError("Unsupported fixture manifest version.")
    if requested - {entry["id"] for entry in manifest["fixtures"]}:
        raise ValueError("Unknown fixture ID.")
    cases = []
    for entry in manifest["fixtures"]:
        if requested and entry["id"] not in requested:
            continue
        if not requested and suite != "all" and entry["suite"] != suite:
            continue
        content = (ROOT / entry["file"]).read_bytes()
        data = json.loads(content)
        stock = data.get("stock_outline_mm", [])
        parts = [engine.NestingPart(part["part_id"], part["outline_mm"], part["quantity"],
                                    part["allowed_rotations"] == [0, 90]) for part in data["parts"]]
        request = engine.NestingRequest(data["sheet"]["width_mm"], data["sheet"]["height_mm"],
                                        data["edge_margin_mm"], data["part_spacing_mm"], parts, stock)
        digest = content_hash(content)
        metadata = {**entry, "sha256": digest, "sheet": data["sheet"],
                    "edge_margin_mm": data["edge_margin_mm"], "part_spacing_mm": data["part_spacing_mm"],
                    "stock_kind": "polygon" if stock else "rectangle",
                    "parts": [{key: part[key] for key in ("part_id", "quantity", "allowed_rotations")}
                              for part in data["parts"]]}
        cases.append((metadata, request, sum(p["quantity"] for p in data["parts"])))
    if not cases:
        raise ValueError("No benchmark fixtures selected.")
    return manifest["provenance"], cases


def geometry_hash(layout):
    parts = [
        (p.part_id, p.instance_id, p.rotation_deg, p.x_mm, p.y_mm, [(point.x, point.y) for point in p.outline_mm])
        for p in layout.placements
    ]
    misses = [(p.part_id, p.instance_id, p.reason) for p in layout.unplaced]
    return content_hash(json.dumps((parts, misses), separators=(",", ":"), allow_nan=False).encode())


def measure(case, algorithm, repetition, order, budget):
    entry, request, requested = case
    polygon = entry["stock_kind"] == "polygon"
    row = dict.fromkeys(ROW_FIELDS)
    row.update(fixture=entry["id"], fixture_sha256=entry["sha256"], suite=entry["suite"],
               stock_kind=entry["stock_kind"], repetition=repetition,
               order=order, algorithm=algorithm, requested_count=requested)
    if polygon and algorithm == SHELF:
        row["status"] = "not_applicable"
        return row
    try:
        if algorithm == SHELF:
            layout = engine.solve_shelves(request)
            stop, complete, evaluations, internal_ms = "completed", True, 0, 0
        else:
            result = engine.benchmark_contour(request, budget["candidate_evaluations"],
                                              budget["candidate_constructions"], budget["deadline_ms"])
            layout = result.layout
            stop, complete, evaluations = result.stop_reason, result.search_complete, result.candidate_evaluations
            internal_ms = result.internal_validation_duration_ms
        checked = engine.validate_layout(request, layout)
        metrics = checked.metrics
        failures = [issue.code for issue in checked.violations]
        if algorithm != SHELF:
            failures.extend(issue.code for issue in result.validation.violations)
        if stop == "invalid_candidate_layout":
            failures.append(stop)
        row.update(
            status="invalid" if failures else "validated", validation=not failures,
            placed_count=metrics.placed_count, unplaced_count=metrics.unplaced_count,
            placed_area_mm2=metrics.placed_area_mm2, stock_area_mm2=metrics.sheet_area_mm2,
            utilization_percent=metrics.utilization_percent, occupied_height_mm=metrics.occupied_height_mm,
            candidate_evaluations=evaluations, stop_reason=stop, search_complete=complete,
            solve_ms=layout.solve_duration_ms, internal_validation_ms=internal_ms,
            independent_validation_ms=checked.validation_duration_ms, layout_sha256=geometry_hash(layout),
            failure_codes=sorted(set(failures)),
        )
    except (RuntimeError, TypeError, ValueError, OverflowError) as error:
        row.update(status="error", validation=False, failure_codes=[type(error).__name__])
    return row


def recommendation(pair):
    valid = [row for row in pair if row["validation"] is True]
    if not valid:
        return {"algorithm": None, "combined_native_ms": None, "contour_delta_percentage_points": None}
    winner = max(valid, key=lambda item: (item["placed_area_mm2"], item["placed_count"], -item["occupied_height_mm"],
                                         item["algorithm"] == SHELF))
    attempts = [row for row in pair if row["status"] != "not_applicable"]
    combined = None if any(row["solve_ms"] is None for row in attempts) else sum(
        row["solve_ms"] + row["internal_validation_ms"] + row["independent_validation_ms"] for row in attempts)
    delta = None
    if len(valid) == 2:
        rows = {row["algorithm"]: row for row in valid}
        delta = rows[CONTOUR]["utilization_percent"] - rows[SHELF]["utilization_percent"]
    return {"algorithm": winner["algorithm"], "combined_native_ms": combined,
            "contour_delta_percentage_points": delta}


def distribution(values):
    return None if not values else {
        "median": statistics.median(values), "min": min(values), "max": max(values),
    }


def summary(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault((row["fixture"], row["algorithm"]), []).append(row)
    results = []
    for (fixture, algorithm), group in grouped.items():
        valid = [row for row in group if row["validation"] is True]
        results.append({
            "fixture": fixture, "algorithm": algorithm, "trials": len(group),
            "validated": len(valid), "not_applicable": sum(row["status"] == "not_applicable" for row in group),
            "failures": sum(row["validation"] is False for row in group),
            "deadline_stops": sum(row["stop_reason"] == "deadline" for row in group),
            "stop_reasons": {stop: sum(row["stop_reason"] == stop for row in group)
                             for stop in sorted({row["stop_reason"] for row in group if row["stop_reason"]})},
            "solve_ms": distribution([row["solve_ms"] for row in valid]),
            "validation_ms": distribution([row["internal_validation_ms"] + row["independent_validation_ms"] for row in valid]),
            "placed": distribution([row["placed_count"] for row in valid]),
            "utilization_percent": distribution([row["utilization_percent"] for row in valid]),
        })
    return results


def benchmark(args):
    provenance, fixtures = read_fixtures(args.suite, set(args.fixture))
    budget = {"candidate_evaluations": 2000, "candidate_constructions": 24000, "deadline_ms": args.deadline_ms}
    report = {
        "schema_version": 1, "fixture_schema_version": 1, "fixture_provenance": provenance,
        "environment": {
            "source_commit": git("rev-parse", "HEAD"),
            "dirty_tree": bool(git("status", "--porcelain", "--untracked-files=normal")),
            "engine_package_version": version("offcut-engine"),
            "compiler": engine.COMPILER_ID + " " + engine.COMPILER_VERSION,
            "build_configuration": engine.BUILD_CONFIGURATION,
            "os": platform.platform(), "machine": platform.machine(),
            "cpu": platform.processor() or platform.machine(),
        },
        "settings": {
            "warmups": args.warmups, "repetitions": args.repetitions,
            "contour_budget": budget,
            "shelf_budget": {"bounded_by_instance_and_geometry_limits": True, "candidate_deadline": None},
            "contour_limits": {"instances": 24, "part_vertices": 64, "stock_vertices": 128},
            "tolerances": {"contour_ticks_per_mm": 1_000_000, "coordinate_mm": 1e-9, "intersection_mm2": 1e-12},
        },
        "fixtures": [case[0] for case in fixtures], "rows": [], "recommendations": [],
    }
    for case in fixtures:
        contour = IRREGULAR if case[0]["stock_kind"] == "polygon" else CONTOUR
        for iteration in range(args.warmups + args.repetitions):
            order = (SHELF, contour) if iteration % 2 == 0 else (contour, SHELF)
            repetition = iteration - args.warmups + 1
            pair = [measure(case, algorithm, repetition, position, budget)
                    for position, algorithm in enumerate(order, 1)]
            if repetition >= 1:
                report["rows"].extend(pair)
                report["recommendations"].append({
                    "fixture": case[0]["id"], "repetition": repetition, **recommendation(pair),
                })
    report["summary"] = summary(report["rows"])
    return report


def markdown(report):
    env = report["environment"]
    settings = report["settings"]
    def interval(stats):
        return "—" if stats is None else f"{stats['median']:.4g} ({stats['min']:.4g}–{stats['max']:.4g})"
    lines = [
        "# Offcut synthetic benchmark", "",
        f"Source commit `{env['source_commit']}`, dirty tree `{str(env['dirty_tree']).lower()}`. "
        f"Engine {env['engine_package_version']}, {env['compiler']}, {env['build_configuration']} on {env['os']}.",
        f"{settings['warmups']} warm-up(s) and {settings['repetitions']} measured trial(s) per fixture. "
        f"Algorithm order alternated. Contour budget: {settings['contour_budget']['candidate_evaluations']} evaluations, "
        f"{settings['contour_budget']['candidate_constructions']} constructions, {settings['contour_budget']['deadline_ms']} ms.",
        "", "| Fixture | Algorithm | Valid / attempted | Solve ms median (range) | Validation ms median (range) | Placed median | Utilization % median | Stops |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for group in report["summary"]:
        count = "N/A" if group["not_applicable"] else f"{group['validated']}/{group['trials']}"
        stops = ", ".join(f"{reason} ({n})" for reason, n in group["stop_reasons"].items()) or "—"
        if group["failures"]:
            stops += f", {group['failures']} failure(s)"
        lines.append(
            f"| {group['fixture']} | `{group['algorithm']}` | {count} | {interval(group['solve_ms'])} | "
            f"{interval(group['validation_ms'])} | {interval(group['placed'])} | "
            f"{interval(group['utilization_percent'])} | {stops} |"
        )
    lines.extend(["", "## Recommendations and deltas", "",
                  "| Fixture | Recorded recommendations | Contour minus shelf, percentage points median (range) | Combined native ms median (range) |",
                  "| --- | --- | --- | --- |"])
    for fixture in dict.fromkeys(row["fixture"] for row in report["recommendations"]):
        trials = [row for row in report["recommendations"] if row["fixture"] == fixture]
        names = ", ".join(sorted({row["algorithm"] or "none" for row in trials}))
        delta = distribution([row["contour_delta_percentage_points"] for row in trials
                              if row["contour_delta_percentage_points"] is not None])
        elapsed = distribution([row["combined_native_ms"] for row in trials if row["combined_native_ms"] is not None])
        lines.append(f"| {fixture} | {names} | {interval(delta)} | {interval(elapsed)} |")
    lines.extend([
        "", "Native solve times exclude compilation, fixture decoding, HTTP, and the database. Validation includes"
        " all internal contour validation and a separate full check of the returned layout. Combined times include both"
        " applicable solver attempts and their validation. Shelf and contour may perform different amounts of work.",
        "", "Valid deadline-stopped partial results are counted as validated and their stops remain visible. Occupied"
        " height is a separate metric in the raw data. Equal placed parts on the same stock give equal utilization.",
        "", "These are synthetic fixtures on one machine and build. They describe placement behavior and measured work"
        " for those fixtures. The timings support no tail-latency, factory cost, or production savings claims.", "",
    ])
    return "\n".join(lines)


def write_report(report, output):
    output.mkdir(parents=True, exist_ok=True)
    (output / "results.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (output / "trials.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=ROW_FIELDS)
        writer.writeheader()
        writer.writerows(report["rows"])
    (output / "summary.md").write_text(markdown(report), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT.parent / "benchmarks" / "generated")
    parser.add_argument("--suite", choices=("all", "correctness", "evaluation"), default="all")
    parser.add_argument("--fixture", action="append", default=[])
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repetitions", type=int, default=7)
    parser.add_argument("--deadline-ms", type=int, default=300)
    args = parser.parse_args()
    if not (0 <= args.warmups <= 50 and 1 <= args.repetitions <= 100 and 1 <= args.deadline_ms <= 5000):
        parser.error("Use 0–50 warmups, 1–100 repetitions and a 1–5000 ms deadline.")
    report = benchmark(args)
    write_report(report, args.output)
    print(f"Wrote {len(report['rows'])} benchmark trials to {args.output}.")
    if any(row["validation"] is False for row in report["rows"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
