# Isolated container demo

Install Docker Engine with the Compose v2 plugin and confirm `docker info` and `docker compose version` succeed. Use a Compose version that supports `up --wait --wait-timeout`. The host demo driver needs Python 3.12, uv, CMake 3.20 or newer and a C++20 compiler. It calls the container API over HTTP and independently checks the exported geometry with the locked native extension. The browser application is served by the same container and origin as the API.

The build uses the locked API dependencies, pinned native build dependencies and vendored Clipper2 source. Compose uses the same project-scoped application image for API, worker and migration. Only the explicit migration command changes the schema. PostgreSQL keeps its data in the project volume. API and database ports publish only to loopback.

Run from the repository root in one shell. Choose unused ports if 8010 or 55440 is already in use.

```sh
export COMPOSE_PROJECT_NAME=offcut-demo
export POSTGRES_USER=offcut POSTGRES_DB=offcut_demo_local
export POSTGRES_PASSWORD="$(openssl rand -hex 18)"
export OFFCUT_POSTGRES_PORT=55440 OFFCUT_API_PORT=8010
export OFFCUT_CONTAINER_DATABASE_URL="postgresql+psycopg://offcut:$POSTGRES_PASSWORD@postgres:5432/offcut_demo_local"
export OFFCUT_DATABASE_URL="postgresql+psycopg://offcut:$POSTGRES_PASSWORD@127.0.0.1:55440/offcut_demo_local"
demo_dir="$(mktemp -d "${TMPDIR:-/tmp}/offcut-demo.XXXXXX")"

uv --directory apps/api sync --locked
docker compose build --no-cache api
docker compose up -d --wait --wait-timeout 60 postgres
docker compose run --rm migrate
docker compose up -d --no-build --wait --wait-timeout 60 api worker
curl -fsS "http://127.0.0.1:$OFFCUT_API_PORT/ready"
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port "$OFFCUT_API_PORT" --record "$demo_dir/result.json"
```

Open `http://127.0.0.1:8010/` in Chrome and select a **SYNTHETIC DEMO** job. The driver uses real DXF fixtures, background operations and parsed DXF, SVG, JSON and CSV. The confirmation is explicitly simulated. Repeated demo invocations need distinct record paths. Keep the generated password and environment in the current shell or a private, untracked environment file. On an existing demo volume, reuse its original password. Generating a new password does not change an initialized database's credentials.

Check persistence on API restart, then restart the worker and the entire stack. Use the same project, database, and environment throughout.

```sh
docker compose stop api
docker compose up -d --no-build --wait --wait-timeout 60 api
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port "$OFFCUT_API_PORT" --verify "$demo_dir/result.json"

docker compose stop worker
docker compose up -d --no-build --wait --wait-timeout 60 worker
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port "$OFFCUT_API_PORT" --record "$demo_dir/worker-restart.json"

docker compose stop
docker compose up -d --no-build --wait --wait-timeout 60 api worker
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port "$OFFCUT_API_PORT" --verify "$demo_dir/result.json"
```

The worker restart command exercises processing new operations after restart. Lease expiry, child cleanup, and stale-worker fencing are covered by [worker integration tests](../apps/api/tests/test_worker.py).

For the database-dependent API and browser tests, use the [test commands](../README.md#build-and-test) with a separate `offcut_test_*` database. The browser background suite manages its own worker and requires the external worker for that test database to be stopped.

Run `docker compose stop` to shut down the demo and retain containers and data. For optional container and network cleanup, run `docker compose down` with the same project name. Do not pass a volume-removal flag. Keep API, database, and worker local to the demo. [Verified outcomes](release-readiness.md#milestone-11-verification)
