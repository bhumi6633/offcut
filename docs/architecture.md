# Architecture

The static pages in `apps/web` use the same origin as the FastAPI application in `apps/api`. The API owns imports, input validation, stock inventory, job revisions, and downloads. PostgreSQL stores drafts, immutable runs, stock lineage, and the durable solve queue.

```mermaid
flowchart LR
    Browser["Static browser pages"] <-->|HTTP| API["FastAPI"]
    API <-->|Jobs, snapshots, inventory| DB[("PostgreSQL")]
    Worker["Worker supervisor"] <-->|Claims, leases, saved results| DB
    Worker -->|Solve subprocess| Search["C++ search through pybind11"]
    Search -->|Candidate layout| Worker
    Worker -->|Recheck placements| Validator["Independent native validator"]
    API -->|Validate exports and synchronous results| Validator
```

The worker claims an immutable job and stock snapshot. Its solver subprocess uses `packages/engine` for C++20 shelf or contour search and has no database session. Search tries to find a useful layout within its budget. The separate validator checks transforms, containment, overlap, spacing, and accounting against the original inputs before a worker commits a result. This lets a partial layout pass when its geometry is valid while rejecting a candidate that violates the constraints. Downloads recheck the saved snapshot.

CMake builds the native library and tests. scikit-build-core packages the pybind11 extension. Repository-owned sample outlines live in `fixtures`. The original approved visual reference lives in `reference/offcut-frontend`.

## Development prerequisites

Use Python 3.12, uv, CMake 3.20 or newer, and a C++20 compiler. On macOS, install the Xcode command line tools if the compiler or SDK is missing.

```sh
uv --version
cmake --version
c++ --version
```

## Run the app on the host

Install Python 3.12, uv, CMake 3.20+, and a C++20 compiler. With the example `.env`, start PostgreSQL through Compose or point `OFFCUT_DATABASE_URL` to your own local PostgreSQL database. From the repository root:

```sh
test -f .env || cp .env.example .env
set -a
. ./.env
set +a
docker compose up -d --wait postgres
uv --directory apps/api sync --locked
uv --directory apps/api run --locked alembic upgrade head
uv --directory apps/api run --locked python -m uvicorn offcut_api.web:app --host 127.0.0.1 --port 8000
```

## Run background solves

In a second terminal, export the same `.env` from the repository root and start the worker. The Compose route already starts it.

```sh
set -a
. ./.env
set +a
uv --directory apps/api run --locked python -m offcut_api.worker --concurrency 1
```

Stop the host API and worker with Ctrl-C in their terminals. Stop the Compose database with `docker compose stop` to keep its saved data.
