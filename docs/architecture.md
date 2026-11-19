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
