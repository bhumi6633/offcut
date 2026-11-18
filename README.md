# Offcut

Offcut is a sheet-metal nesting project. Milestone 1 covers inspection of a single sample polygon through a native geometry engine.

## Run locally

Install Python 3.12, uv, CMake 3.20 or newer, and a C++20 compiler. From the repository root, install the locked API dependencies and build and install the native extension into the API environment:

```sh
uv --directory apps/api sync --locked
uv --directory apps/api run --locked python -m uvicorn offcut_api.main:app --host 127.0.0.1 --port 8000
```

In another terminal, submit the 100 × 60 mm sample:

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS -H 'Content-Type: application/json' \
  --data-binary @fixtures/rectangle.json \
  http://127.0.0.1:8000/api/geometry/inspect
```

Expect 6,000 mm², bounds from (0, 0) to (100, 60) mm, and 4 vertices. The local API serves OpenAPI docs at `http://127.0.0.1:8000/docs`. The approved frontend source is pending. The frontend can use a same-origin development proxy for `/api`.

## Build and test

Build a standalone engine wheel, run the C++ tests, and exercise the API against the installed native extension:

```sh
uv build --wheel packages/engine --out-dir dist
cmake -S packages/engine -B build/engine -DOFFCUT_BUILD_PYTHON=OFF -DOFFCUT_BUILD_TESTS=ON
cmake --build build/engine
ctest --test-dir build/engine --output-on-failure
uv --directory apps/api run --locked python -m pytest
```

See [the polygon contract](docs/geometry.md) and [the repository architecture](docs/architecture.md).
