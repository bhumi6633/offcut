"""One trusted solve subprocess. No database connections are opened here."""

import json
import os
import shutil
import sys
from pathlib import Path
from threading import Event, Thread
from time import monotonic

import offcut_engine
from fastapi.responses import JSONResponse

from .database import PersistenceError
from .nesting import NestingRequest, compute_baseline, compute_comparison
from .runs import solve_on_remnant
from .solve_ipc import INPUT_LIMIT, OUTPUT_LIMIT, PROGRESS_LIMIT, read_json, write_json
from .stock_region import StockRegion


def main():
    directory = Path(sys.argv[1])
    expected_parent = int(sys.argv[2])
    deadline = monotonic() + int(sys.argv[3]) / 1000
    control = offcut_engine.SolveControl()
    finished = Event()

    def monitor():
        while not finished.wait(0.1):
            if os.getppid() != expected_parent:
                shutil.rmtree(directory, ignore_errors=True)
                os._exit(125)
            if monotonic() >= deadline:
                control.request_cancel()
                if not finished.wait(0.25):
                    os._exit(124)
                return
            if (directory / "cancel").exists():
                control.request_cancel()
            write_progress("solving")

    def write_progress(phase):
        try:
            write_json(directory / "progress.json", {
                "phase": phase,
                "candidate_evaluations": control.candidate_evaluations,
                "completed_strategy_passes": control.completed_strategy_passes,
            }, PROGRESS_LIMIT)
        except OSError:
            pass

    watcher = Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        snapshot = read_json(directory / "request.json", INPUT_LIMIT)
        request = NestingRequest.model_validate(snapshot["inputs"])
        region_data = (snapshot["stock"] or {}).get("region")
        region = StockRegion.model_validate(region_data) if region_data else None
        if region is not None and region.kind == "polygon":
            outcome = solve_on_remnant(request, region, control)
        elif snapshot["settings"]["mode"] == "comparison":
            outcome = compute_comparison(request, control)
        else:
            outcome = compute_baseline(request, control)
        if isinstance(outcome, JSONResponse):
            envelope = {"failure": "invalid_input" if outcome.status_code == 422 else "invalid_result"}
            if outcome.status_code == 500:
                envelope["diagnostics"] = json.loads(outcome.body)
        else:
            envelope = {"result": outcome.model_dump(mode="json")}
    except (ValueError, PersistenceError):
        envelope = {"failure": "invalid_input"}
    except RuntimeError:
        envelope = {"failure": "invalid_result"}
    finally:
        finished.set()
        watcher.join()
    write_progress("checking_output")
    try:
        write_json(directory / "result.json", envelope, OUTPUT_LIMIT)
    except OverflowError:
        write_json(directory / "result.json", {"failure": "result_limit"}, OUTPUT_LIMIT)


if __name__ == "__main__":
    main()
