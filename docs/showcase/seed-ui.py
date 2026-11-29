"""Populate a fresh, isolated Offcut showcase API with synthetic stock and runs."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from uuid import uuid4

import httpx

root = Path(__file__).resolve().parents[2]
spec = spec_from_file_location("two_job_demo", root / "tests/e2e/two_job_demo.py")
support = module_from_spec(spec)
spec.loader.exec_module(support)


def seed(client):
    def call(method, path, **kwargs):
        return support.api(client, method, path, **kwargs)

    if call("GET", "/api/jobs") or call("GET", "/api/stock"):
        raise RuntimeError("Use a fresh, isolated API with no jobs or inventory.")

    sheets = {}
    for code, width, height, grade, thickness in [
        ("S235-280", 280, 170, "S235", "2.000"),
        ("S235-300", 300, 170, "S235", "2.000"),
        ("S235-320", 320, 195, "S235", "2.000"),
        ("AL-240", 240, 160, "5052", "1.500"),
        ("AL-315", 315, 200, "5052", "1.500"),
    ]:
        sheets[code] = call("POST", "/api/stock", json=dict(
            code=code, width_mm=width, height_mm=height, grade=grade,
            thickness_mm=thickness, location="Synthetic demo rack",
        ))

    records = []
    for name, code, profiles in [
        ("Frame kit", "S235-300", [("rectangle", 3), ("interlocking_a", 2), ("concave", 4)]),
        ("Mounting plate set", "S235-280", [("interlocking_a", 3), ("interlocking_b", 3), ("concave", 2)]),
        ("Aluminium bracket set", "AL-315", [("remnant_arm", 3), ("concave", 5)]),
    ]:
        parts = []
        for profile, quantity in profiles:
            filename = profile + ".dxf"
            with (root / "fixtures/dxf" / filename).open("rb") as stream:
                imported = call("POST", "/api/parts/import-dxf", files={"file": (filename, stream, "application/dxf")})
            metadata = {key: imported[key] for key in (
                "source_units", "resolved_units", "mm_per_source_unit", "source_origin_mm", "translation_mm", "warnings",
            )}
            parts.append(dict(part_id=profile, filename=filename, quantity=quantity,
                              outline_mm=imported["outline_mm"], allowed_rotations=[0, 90], import_metadata=metadata))
        stock = sheets[code]
        job = call("POST", "/api/jobs", json=dict(
            name=name, stock_id=stock["id"], grade=stock["grade"], thickness_mm=stock["thickness_mm"],
            sheet={key: stock[key] for key in ("width_mm", "height_mm")},
            edge_margin_mm=3, part_spacing_mm=3, parts=parts,
        ))
        operation = call("POST", f"/api/jobs/{job['id']}/solve-operations", json=dict(
            revision=job["revision"], mode="comparison", idempotency_key=str(uuid4()),
        ))

        def terminal():
            current = call("GET", operation["status_url"])
            return current if current["status"] not in ("queued", "running") else None

        result = support.wait_until(terminal)
        if result["status"] != "succeeded":
            raise RuntimeError(result)
        run = call("GET", f"/api/jobs/{job['id']}/runs/{result['result_run_id']}")
        audit = support.inspect_artifacts(client, job, run)
        records.append(dict(job=job["id"], run=run["id"], algorithm=audit["algorithm"], metrics=audit["metrics"]))

    namespace = uuid4()
    job, run, retained, parent = support.demo(client, namespace)
    support.verify_reopened(client, job, run, retained, parent)
    return dict(jobs=records, stock=sheets, retained=retained, parent=parent,
                reused=dict(job=job["id"], run=run["id"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    with args.manifest.open("x") as output, httpx.Client(
        base_url=f"http://127.0.0.1:{args.port}", timeout=10, trust_env=False,
    ) as client:
        json.dump(seed(client), output, indent=2)
