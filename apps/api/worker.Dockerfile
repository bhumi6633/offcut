FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends cmake g++ ninja-build \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.9.26
WORKDIR /app/apps/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
COPY packages/engine /app/packages/engine
RUN uv sync --locked --no-dev
COPY apps/api/offcut_api ./offcut_api
CMD ["/app/apps/api/.venv/bin/python", "-m", "offcut_api.worker"]
