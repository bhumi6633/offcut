"""Run a synthetic two-job demo in a dedicated PostgreSQL database."""

import argparse
import csv
import json
import os
import socket
import subprocess
import sys
import time
from io import StringIO
from pathlib import Path
from uuid import UUID, uuid4, uuid5
from xml.etree import ElementTree

import ezdxf
import httpx
import offcut_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "apps/api"


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    if not response.is_success:
        raise RuntimeError(f"{method} {path} returned HTTP {response.status_code}: {response.text}")
    return response


def api(client, method, path, **kwargs):
    return request(client, method, path, **kwargs).json()


def wait_until(check, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if outcome := check():
            return outcome
        time.sleep(0.1)
    raise TimeoutError("Timed out waiting for local readiness or a terminal solve.")


def inspect_artifacts(client, job, run):
    route = f"/api/jobs/{job['id']}/runs/{run['id']}/export/"
    audit = api(client, "GET", route + "json")
    assert audit["run_id"] == run["id"]
    assert audit["input_fingerprint"] == run["fingerprint"]
    outlines = [placement["outline_mm"] for placement in audit["placements"]]
    source = run["snapshot"]["inputs"]
    stock = audit["stock"]
    native = offcut_engine.NestingRequest(
        source["sheet"]["width_mm"], source["sheet"]["height_mm"],
        source["edge_margin_mm"], source["part_spacing_mm"],
        [offcut_engine.NestingPart(p["part_id"], p["outline_mm"], p["quantity"], 90 in p["allowed_rotations"])
         for p in source["parts"]],
        stock["outline_mm"] if stock["kind"] == "polygon" else [],
    )
    validated = offcut_engine.validate_layout(native, offcut_engine.Layout(
        [offcut_engine.Placement(p["part_id"], p["instance_id"], p["rotation_deg"], p["x_mm"],
                                 p["y_mm"], p["outline_mm"]) for p in audit["placements"]],
        [offcut_engine.Unplaced(p["part_id"], p["instance_id"], p["reason"]) for p in audit["unplaced"]],
    ))
    assert not validated.violations
    assert validated.metrics.placed_area_mm2 == audit["metrics"]["placed_area_mm2"]
    assert validated.metrics.sheet_area_mm2 == audit["metrics"]["sheet_area_mm2"]

    dxf = ezdxf.read(StringIO(request(client, "GET", route + "dxf").text))
    assert dxf.units == ezdxf.units.MM
    entities = dxf.modelspace().query("LWPOLYLINE")
    assert all(entity.closed for entity in entities)
    assert [entity.dxf.layer for entity in entities] == ["OFFCUT_STOCK"] + ["OFFCUT_PARTS"] * len(outlines)
    assert [[list(point) for point in entity.get_points("xy")] for entity in entities] == [stock["outline_mm"], *outlines]
    svg = ElementTree.fromstring(request(client, "GET", route + "svg").content)
    polygons = svg.findall(".//{http://www.w3.org/2000/svg}polygon")
    assert [[[float(coord) for coord in point.split(",")] for point in item.attrib["points"].split()]
            for item in polygons] == [stock["outline_mm"], *outlines]
    csv_rows = list(csv.DictReader(StringIO(request(client, "GET", route + "csv").text)))
    assert [(row["instance_id"], float(row["area_mm2"])) for row in csv_rows] == [
        (item["instance_id"], item["area_mm2"]) for item in audit["placements"]]
    return audit


def demo(client, namespace):
    label = f"SYNTHETIC DEMO {namespace.hex[:10]}"
    grade = "DEMO-" + namespace.hex[:10].upper()
    thickness = "2.000"
    sheet = {"width_mm": 100, "height_mm": 100}
    parent = api(client, "POST", "/api/stock", json={
        **sheet, "code": grade + "-PARENT", "grade": grade, "thickness_mm": thickness, "location": label,
    })

    def save_job(file, stock, sequence):
        with (ROOT / "fixtures/dxf" / file).open("rb") as stream:
            part = api(client, "POST", "/api/parts/import-dxf",
                       files={"file": (file, stream, "application/dxf")})
        metadata = {key: part[key] for key in (
            "source_units", "resolved_units", "mm_per_source_unit", "source_origin_mm", "translation_mm", "warnings",
        )}
        return api(client, "POST", "/api/jobs", json={
            "name": f"{label} / Job {sequence}", "grade": grade, "thickness_mm": thickness,
            "stock_id": stock["id"], "sheet": sheet, "edge_margin_mm": 0, "part_spacing_mm": 0,
            "parts": [{"part_id": f"demo-{sequence}", "filename": file, "quantity": 1,
                       "outline_mm": part["outline_mm"], "allowed_rotations": [0], "import_metadata": metadata}],
        })

    def submit_and_open(job, mode):
        route = f"/api/jobs/{job['id']}/solve-operations"
        payload = {"revision": job["revision"], "mode": mode, "idempotency_key": str(uuid5(namespace, job["id"]))}
        operation = api(client, "POST", route, json=payload)
        assert api(client, "POST", route, json=payload)["id"] == operation["id"]

        def terminal():
            latest = api(client, "GET", operation["status_url"])
            return latest if latest["status"] not in ("queued", "running") else None

        finished = wait_until(terminal)
        assert finished["status"] == "succeeded" and not finished["result_stale"], finished
        run = api(client, "GET", f"/api/jobs/{job['id']}/runs/{finished['result_run_id']}")
        assert api(client, "GET", f"/api/jobs/{job['id']}")["current_run_id"] == run["id"]
        return run

    first_job = save_job("concave.dxf", parent, 1)
    first_run = submit_and_open(first_job, "baseline")
    first = inspect_artifacts(client, first_job, first_run)
    assert first["metrics"]["placed_area_mm2"] == 600
    first_path = f"/api/jobs/{first_job['id']}/runs/{first_run['id']}"
    proposal = api(client, "POST", first_path + "/remnant-proposals", json={})
    nominal = proposal["nominal"]
    assert nominal["stock_area_mm2"] == 10000
    assert nominal["remainder_area_mm2"] == 9400
    component, = nominal["components"]
    assert component["hole_count"] == 0
    proposal_path = f"/api/remnants/proposals/{proposal['id']}"
    pieces = [{"kind": "component", "component_id": component["component_id"], "code": grade + "-CHILD",
               "location": label}]
    assert api(client, "POST", proposal_path + "/validate", json={"pieces": pieces})["retained_area_mm2"] == 9400
    confirmation = {
        "idempotency_key": str(uuid5(namespace, "simulation")),
        "notes": label + " / SIMULATED PHYSICAL CONFIRMATION. No cut or physical stock.",
        "pieces": pieces, "attestation": {"layout_matches_cut": True, "parent_was_used": True,
                                         "pieces_are_separate": True, "outlines_are_usable": True,
                                         "zero_retained": False},
    }
    confirmed = api(client, "POST", proposal_path + "/confirm", json=confirmation)
    assert api(client, "POST", proposal_path + "/confirm", json=confirmation) == confirmed
    child_id = confirmed["retained"][0]["stock_id"]
    child = api(client, "GET", f"/api/stock/{child_id}")
    assert child["status"] == "available" and child["geometry_kind"] == "polygon"
    assert api(client, "GET", f"/api/stock/{parent['id']}")["status"] == "consumed"
    historical = api(client, "GET", first_path + "/export/json")
    assert historical["context"]["historical"] and historical["context"]["current_stock"]["status"] == "consumed"
    assert historical["placements"] == first["placements"]

    second_job = save_job("remnant_arm.dxf", child, 2)
    second_run = submit_and_open(second_job, "comparison")
    print(f"PASS first job placed 600 mm², simulated confirmation consumed {parent['id']}, retained {child_id} (9400 mm²)")
    return second_job, second_run, child, parent


def run_server(port, env):
    return subprocess.Popen([sys.executable, "-m", "uvicorn", "offcut_api.web:app",
                             "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                            cwd=API, env=env)


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def verify_reopened(fresh, job, run, child, parent):
    reopened = api(fresh, "GET", f"/api/jobs/{job['id']}/runs/{run['id']}")
    assert reopened == run
    audit = inspect_artifacts(fresh, job, reopened)
    assert audit["algorithm"] == "contour_stock_v2"
    assert audit["stock"]["outline_mm"] == child["geometry"]["outer"]
    assert audit["metrics"]["sheet_area_mm2"] == 9400
    assert audit["metrics"]["placed_area_mm2"] == 4000
    assert audit["metrics"]["utilization_percent"] == 100 * 4000 / 9400
    assert api(fresh, "GET", f"/api/jobs/{job['id']}")["current_run_id"] == run["id"]
    assert api(fresh, "GET", f"/api/stock/{parent['id']}")["status"] == "consumed"
    assert api(fresh, "GET", f"/api/stock/{child['id']}")["status"] == "available"
    lineage = api(fresh, "GET", f"/api/stock/{child['id']}/lineage")
    assert [entry["id"] for entry in lineage["stocks"]] == [parent["id"], child["id"]]
    print(f"PASS reloaded second run {UUID(run['id'])}; 4000/9400 mm², two-generation lineage, four parsed exports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    external = parser.add_mutually_exclusive_group()
    external.add_argument("--record", type=Path, help="Run against an isolated API already listening on --port.")
    external.add_argument("--verify", type=Path, help="Recheck a previously recorded demo after restarting services.")
    args = parser.parse_args()
    try:
        url = make_url(os.environ.get("OFFCUT_DATABASE_URL", ""))
    except ArgumentError:
        parser.error("Set OFFCUT_DATABASE_URL to a PostgreSQL URL.")
    if url.drivername != "postgresql+psycopg" or not (url.database or "").startswith("offcut_demo_"):
        parser.error("Set OFFCUT_DATABASE_URL to a dedicated PostgreSQL database named offcut_demo_*.")
    if not 1 <= args.port <= 65535:
        parser.error("Use an available loopback port between 1 and 65535.")
    origin = f"http://127.0.0.1:{args.port}"
    if args.record or args.verify:
        with httpx.Client(base_url=origin, timeout=5, trust_env=False) as client:
            request(client, "GET", "/ready")
            assert request(client, "GET", "/").headers["content-type"].startswith("text/html")
            if args.record:
                with args.record.open("x", encoding="utf-8") as record:
                    outcome = demo(client, uuid4())
                    verify_reopened(client, *outcome)
                    json.dump(outcome, record)
            else:
                verify_reopened(client, *json.loads(args.verify.read_text(encoding="utf-8")))
        return

    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError:
            parser.error(f"Loopback port {args.port} is unavailable. Choose another port.")
    env = os.environ.copy()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API, env=env, check=True)
    services = []
    try:
        services.append(run_server(args.port, env))
        services.append(subprocess.Popen([sys.executable, "-m", "offcut_api.worker", "--concurrency", "1"],
                                         cwd=API, env=env))

        def ready(client, server):
            def probe():
                if server.poll() is not None:
                    raise RuntimeError(f"API process exited ({server.returncode})")
                try:
                    return client.get("/ready").is_success
                except httpx.TransportError:
                    return False
            wait_until(probe)

        with httpx.Client(base_url=origin, timeout=5, trust_env=False) as client:
            ready(client, services[0])
            assert request(client, "GET", "/").headers["content-type"].startswith("text/html")
            job, run, child, parent = demo(client, uuid4())
        stop(services[0])
        services[0] = run_server(args.port, env)
        with httpx.Client(base_url=origin, timeout=5, trust_env=False) as fresh:
            ready(fresh, services[0])
            verify_reopened(fresh, job, run, child, parent)
    finally:
        for process in reversed(services):
            stop(process)


if __name__ == "__main__":
    main()
