# One image, two roles:
#   read API (default):  uvicorn ml.api:server
#   batch job:           python -m ml.jobs.forecast --seed 42

# Builder: statsforecast has no prebuilt linux/arm64 wheel for Python 3.14, so
# it is compiled here; the compiler never reaches the runtime image.
FROM ghcr.io/astral-sh/uv:python3.14-bookworm-slim AS builder
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1 UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked

FROM python:3.14-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 NUMBA_CACHE_DIR=/tmp/numba PATH="/app/.venv/bin:$PATH"
COPY --from=builder /app /app
# /data: local results folder (named volumes inherit this ownership).
RUN useradd --create-home app && mkdir /data && chown app /data
USER app

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://localhost:8001{os.environ.get(\"ROOT_PATH\",\"\")}/health')"
CMD ["uvicorn", "ml.api:server", "--host", "0.0.0.0", "--port", "8001", "--proxy-headers", "--forwarded-allow-ips", "*"]
