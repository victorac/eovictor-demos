# eovictor demos

Interactive demos of data-science projects, live at **demos.eovictor.com**.
All data is synthetic, produced by a deterministic, clock-driven simulator.

| Demo | Status |
|---|---|
| Hierarchical demand forecast (region → store → SKU) | [live](https://demos.eovictor.com/forecast) |
| Monthly purchase recommendations for franchise stores | [live](https://demos.eovictor.com/recommendations) |
| E-commerce coupon/resale anomaly detection | planned |

## Layout

- `api/`: simulator and data API (FastAPI + DuckDB, uv). Synthetic data only, no ML
  - `sim/`: world generators (Brazilian retail network, calendar, sales, daily split, inventory)
  - `sim/jobs/generate.py`: daily job that appends new days to the data lake
  - `app/`: read-only HTTP endpoints over the lake
- `ml/`: ML service (uv). Reads the lake's published tables like a client's data platform
  - `ml/jobs/`: scheduled batch jobs (ECS/Fargate scheduled tasks in production)
  - `ml/api.py`: read-only API serving job results from storage (S3 in production)
- `web/`: React + Vite front end (Observable Plot charts), a static SPA on CloudFront
- `docs/`: method write-ups

## How the simulation works

Every random draw is a pure function of `(seed, entity, month)`, so history is
append-only as the clock advances and every visitor sees the same world. A
daily job writes each new day to a Parquet data lake (`s3://…/demos/retail/`):

| Table | Partition | Notes |
|---|---|---|
| `sales_daily` | `date=YYYY-MM-DD` | store × SKU units and revenue, up to yesterday (São Paulo time) |
| `sales_monthly` | `month=YYYY-MM` | complete months; equals the sum of the daily rows |
| `inventory` | `month=YYYY-MM` | stock at the start of each month |
| `dims/*` | | regions, stores, SKUs, SKU transitions |

Monthly units are split into days by a multinomial draw weighted for busy
Fridays and Saturdays, payday, Mother's Day, Black Friday and Christmas.

Retail demand = store scale × growth × SKU base × trend × store/category
affinity × Brazilian seasonality (Carnival, Mother's Day, Children's Day,
Black Friday, Christmas/13th salary) × SKU lifecycle × promotions × noise,
with hidden stockout censoring and SKU replacement (from → to) transitions.

## Architecture

```
generate job (daily) ──▶ Parquet lake ──▶ ML jobs (monthly) ──▶ S3 results ──▶ ML read API ──▶ web
                              └────────▶ data API (DuckDB) ────────────────────────────────▶ web
```

Models never run inside a web request.

## Running locally

```bash
cd api && uv run python -m sim.jobs.generate                 # build/extend the lake in api/.lake
cd api && uv run uvicorn app.main:server --port 8000         # data API
cd ml  && uv run python -m ml.jobs.forecast --seed 42        # monthly forecast job
cd ml  && uv run uvicorn ml.api:server --port 8001          # ML results API
cd web && npm run dev                                      # front end; proxies /sim and /ml to production
```

Or the whole stack in Docker: `docker compose up -d --build`, then
`docker compose run --rm generate` and `docker compose run --rm forecast-job`.

## Deployment

Hosted on the [eovictor platform](https://github.com/victorac/eovictor): this
repo's workflows call the platform's reusable deploy workflows.

- Push to `main` → tests → images built for arm64 and pushed to ECR → host re-synced
- `run job` workflow → runs `generate` (daily at 03:00 UTC) or `forecast` (1st of the month) on Fargate now
