# eovictor demos

Interactive demos of data-science projects, live at **demos.eovictor.com**.
All data is synthetic, produced by a deterministic, clock-driven simulator.

| Demo | Status |
|---|---|
| Hierarchical demand forecast (region → store → SKU) | planned |
| Monthly purchase recommendations for franchise stores | planned |
| E-commerce coupon/resale anomaly detection | planned |

## Layout

- `api/`: simulation API (FastAPI, uv). Synthetic data only, no ML
  - `sim/`: world generators (Brazilian retail network, calendar, sales, inventory)
  - `app/`: HTTP endpoints
- `ml/`: ML service (uv). Reads data from the simulation API like a client would
  - `ml/jobs/`: scheduled batch jobs (ECS/Fargate scheduled tasks in production)
  - `ml/api.py`: read-only API serving job results from storage (S3 in production)
- `web/`: SvelteKit front end (to come)
- `docs/`: method write-ups

## How the simulation works

Every random draw is a pure function of `(seed, entity, month)`. There's no
database: the API regenerates any slice on demand, history is append-only as
the clock advances, and every visitor sees the same world.

Retail demand = store scale × growth × SKU base × trend × store/category
affinity × Brazilian seasonality (Carnival, Mother's Day, Children's Day,
Black Friday, Christmas/13th salary) × SKU lifecycle × promotions × noise,
with hidden stockout censoring and SKU replacement (from → to) transitions.

## Architecture

```
sim API ──HTTP──▶ ML batch jobs (scheduled) ──▶ S3 results ──▶ ML read API ──▶ web
   └──────────────────────────────── raw data ─────────────────────────────────▶ web
```

Models never run inside a web request.

## Running locally

```bash
cd api && uv run uvicorn app.main:server --port 8000       # simulation
cd ml  && uv run python -m ml.jobs.forecast --seed 42       # monthly forecast job
cd ml  && uv run uvicorn ml.api:server --port 8001          # ML results API
```

Or the whole stack in Docker: `docker compose up -d --build`, then
`docker compose run --rm forecast-job`.

## Deployment

Hosted on the [eovictor platform](https://github.com/victorac/eovictor): this
repo's workflows call the platform's reusable deploy workflows.

- Push to `main` → tests → images built for arm64 and pushed to ECR → host re-synced
- `run forecast` workflow → runs the forecast job on Fargate now (otherwise monthly)
