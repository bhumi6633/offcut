"""Bounded JSON transport in a private per-attempt directory."""

import json
from pathlib import Path

INPUT_LIMIT = 1024 * 1024
OUTPUT_LIMIT = 8 * 1024 * 1024
PROGRESS_LIMIT = 2048


def read_json(path: Path, limit: int):
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    if len(content) > limit:
        raise OverflowError("IPC message size limit exceeded.")
    return json.loads(content)


def write_json(path: Path, payload, limit: int):
    content = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    if len(content) > limit:
        raise OverflowError("IPC message size limit exceeded.")
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)
