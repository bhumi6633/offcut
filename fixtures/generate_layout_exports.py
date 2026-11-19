"""Save a synthetic job through a local API and download its validated artifacts."""

import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    def call(endpoint, payload=None):
        request = Request(args.base_url.rstrip("/") + endpoint, headers={"Content-Type": "application/json"},
                          data=None if payload is None else json.dumps(payload).encode())
        with urlopen(request, timeout=15) as response:
            return response.read()

    folder = Path(__file__).resolve().parent
    data = json.loads((folder / "nesting/interlocking.json").read_text())
    stock = json.loads(call("/api/stock", {
        "code": "SAMPLE-" + uuid4().hex[:8].upper(), "grade": "S235", "thickness_mm": "2.000",
        **data["sheet"], "location": "Synthetic export fixture",
    }))
    data["parts"] = [{**part, "filename": "interlocking_" + part["part_id"].lower() + ".dxf"} for part in data["parts"]]
    job = json.loads(call("/api/jobs", {
        **data, "name": "Synthetic interlocking layout", "grade": stock["grade"],
        "thickness_mm": stock["thickness_mm"], "stock_id": stock["id"],
    }))
    base = f"/api/jobs/{job['id']}/runs"
    run = json.loads(call(base, {"revision": job["revision"], "mode": "comparison"}))
    args.output.mkdir(parents=True, exist_ok=True)
    for extension in ("dxf", "svg", "json", "csv"):
        artifact = call(f"{base}/{run['id']}/export/{extension}?algorithm=contour_candidate_v1")
        (args.output / f"interlocking.{extension}").write_bytes(artifact)
    print(f"Saved four verified artifacts for run {run['id']}.")


if __name__ == "__main__":
    main()
