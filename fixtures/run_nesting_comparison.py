"""Run the checked-in comparison fixtures against a local Offcut API."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    options = parser.parse_args()
    fixtures = Path(__file__).resolve().parent / "nesting"
    rows = []
    for fixture in sorted(fixtures.glob("*.json")):
        request_data = fixture.read_bytes()
        request = Request(
            options.base_url.rstrip("/") + "/api/nesting/compare",
            data=request_data,
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=10) as response:
            result = json.load(response)
        row = {
            "fixture": fixture.stem,
            "request_sha256": hashlib.sha256(request_data).hexdigest(),
            "recommended_algorithm": result["recommended_algorithm"],
            "contour_minus_shelf": result["contour_minus_shelf"],
        }
        for name in ("shelf", "contour"):
            strategy = result[name]
            row[name] = {
                key: strategy[key] for key in (
                    "algorithm", "validation_status", "metrics", "stop_reason",
                    "search_complete", "candidate_evaluations", "solve_duration_ms", "validation_duration_ms",
                )
            }
        rows.append(row)
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
