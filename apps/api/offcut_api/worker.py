"""Supervise bounded solver subprocesses and own their PostgreSQL leases."""

import argparse
import logging
import os
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from uuid import uuid4

from .database import PersistenceError
from .runs import bounded_run_payload
from .solve_ipc import INPUT_LIMIT, OUTPUT_LIMIT, PROGRESS_LIMIT, read_json, write_json
from .solve_queue import DEFAULT_LEASE_SECONDS, claim, finish, heartbeat, recover
from .nesting import ValidationFailure
from .worker_validation import PlacementValidationError, validate_result

logger = logging.getLogger(__name__)
POLL_SECONDS = 0.1
HEARTBEAT_SECONDS = 0.35
CANCEL_GRACE_SECONDS = 0.25
MAX_CONCURRENCY = 4


def spawn_solver(directory, remaining_ms):
    allowed = {"PATH", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR"}
    environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    return subprocess.Popen(
        [sys.executable, "-m", "offcut_api.solve_child", str(directory), str(os.getpid()), str(remaining_ms)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env=environment, close_fds=True,
    )


def stop_child(child, directory):
    if child.poll() is not None:
        child.wait()
        return
    (directory / "cancel").touch()
    try:
        child.wait(timeout=CANCEL_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        child.terminate()
        try:
            child.wait(timeout=CANCEL_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def read_progress(directory):
    try:
        progress = read_json(directory / "progress.json", PROGRESS_LIMIT)
        phase = progress["phase"]
        candidates = progress["candidate_evaluations"]
        passes = progress["completed_strategy_passes"]
        if phase in ("solving", "checking_output") and type(candidates) is int and type(passes) is int:
            if 0 <= candidates <= 2000 and 0 <= passes <= 4:
                return {"phase": phase, "candidate_evaluations": candidates, "completed_strategy_passes": passes}
    except (OSError, ValueError, OverflowError, KeyError, TypeError):
        pass
    return None


def run_attempt(lease, stop, *, spawn=spawn_solver, lease_seconds=DEFAULT_LEASE_SECONDS):
    with TemporaryDirectory(prefix="offcut-solve-") as temporary:
        directory = Path(temporary)
        child = None
        try:
            lease_state = heartbeat(lease, None, lease_seconds)
            if lease_state is None:
                return
            if lease_state["cancel_requested"] or lease_state["execution_expired"]:
                finish(lease, failure="execution_deadline")
                return
            started = monotonic()
            time_left = lease["remaining_ms"]
            write_json(directory / "request.json", lease["snapshot"], INPUT_LIMIT)
            child = spawn(directory, max(1, time_left))
            next_heartbeat = started
            while child.poll() is None:
                now = monotonic()
                if stop.is_set():
                    stop_child(child, directory)
                    finish(lease, failure="worker_interrupted", retry=True)
                    return
                if (now - started) * 1000 >= time_left:
                    stop_child(child, directory)
                    finish(lease, failure="execution_deadline")
                    return
                if now >= next_heartbeat:
                    state = heartbeat(lease, read_progress(directory), lease_seconds)
                    if state is None:
                        return  # finally stops the child owned by this attempt.
                    if state["cancel_requested"] or state["execution_expired"]:
                        stop_child(child, directory)
                        finish(lease, failure="execution_deadline")
                        return
                    next_heartbeat = now + min(HEARTBEAT_SECONDS, lease_seconds / 3)
                stop.wait(min(POLL_SECONDS, lease_seconds / 4))

            code = child.wait()
            state = heartbeat(lease, read_progress(directory), lease_seconds)
            if state is None:
                return
            if state["cancel_requested"] or state["execution_expired"] or code == 124:
                finish(lease, failure="execution_deadline")
                return
            if code != 0:
                finish(lease, failure="worker_crashed", retry=True)
                return
            try:
                envelope = read_json(directory / "result.json", OUTPUT_LIMIT)
                failure = envelope.get("failure")
                if failure in ("invalid_input", "invalid_result", "result_limit"):
                    diagnostics = envelope.get("diagnostics") if failure == "invalid_result" else None
                    if diagnostics is not None:
                        diagnostics = ValidationFailure.model_validate(diagnostics).model_dump(mode="json")
                    finish(lease, failure=failure, diagnostics=diagnostics)
                    return
                checked = validate_result(lease["snapshot"], envelope["result"])
                payload = bounded_run_payload(lease["snapshot"], checked)
            except PlacementValidationError as error:
                finish(lease, failure="invalid_result", diagnostics=error.detail.model_dump(mode="json"))
                return
            except (OverflowError, PersistenceError):
                finish(lease, failure="result_limit")
                return
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, AttributeError):
                finish(lease, failure="invalid_result")
                return
            finish(lease, payload=payload)
        except OverflowError:
            finish(lease, failure="result_limit")
        except OSError:
            finish(lease, failure="worker_crashed", retry=True)
        finally:
            if child is not None:
                stop_child(child, directory)


def serve(concurrency, stop):
    owner = uuid4()
    tasks = set()
    with ThreadPoolExecutor(max_workers=concurrency) as slots:
        while not stop.is_set():
            for task in tuple(tasks):
                if task.done():
                    tasks.remove(task)
                    if task.exception() is not None:
                        logger.warning("A solve attempt stopped before finalization. Lease recovery will handle it.")
            try:
                recover()
                while len(tasks) < concurrency and not stop.is_set():
                    lease = claim(owner)
                    if lease is None:
                        break
                    tasks.add(slots.submit(run_attempt, lease, stop))
            except PersistenceError:
                logger.warning("The worker is waiting for the migrated PostgreSQL database.")
                stop.wait(1)
            stop.wait(0.2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concurrency", type=int, choices=range(1, MAX_CONCURRENCY + 1), default=1)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    stop = Event()

    def shutdown(_signal, _frame):
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    serve(args.concurrency, stop)


if __name__ == "__main__":
    main()
