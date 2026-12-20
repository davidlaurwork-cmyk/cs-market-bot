# CS2 Market Bot – notes for Claude

Self-hosted CS2 skin tracker (FastAPI + SQLite + vanilla JS) running in Docker on the owner's
Ubuntu mini PC. Pushing to `main` deploys automatically: `deploy/update.sh` on the server pulls
every 2 minutes, rebuilds, health-checks `/api/status` and rolls back if the new version fails.

## Rules
- Never commit `config.yaml`, `patterns.yaml`, `data/` or any token/key. Add new settings to
  `config.example.yaml` and give them a default in code (`config.src(...).get(key, default)`),
  because the server keeps its own `config.yaml`.
- Database changes must be additive (new tables/columns via `db.MIGRATIONS` or `CREATE … IF NOT EXISTS`);
  the live DB holds years of price history.
- Test before pushing: run the app against simulated markets (mock httpx transport) and check every
  page renders without JS errors. A broken push is rolled back, but it costs the owner an update cycle.

## Reading the server's state
The server pushes `HEALTH.md` to the `health` branch (every 15 min and after every update/rollback):
container status, each market's last success/error, disk use, last 150 log lines, and the log of
any version that was rolled back. `git fetch origin health && git show origin/health:HEALTH.md`.

## Layout
- `app/main.py` API + jobs · `app/sources/*` one file per market (+ catalog, images, inventory)
- `app/analyzer.py` deal finding · `app/pricing.py` fair value (float/phase/pattern) · `app/forecast.py`
- `app/discover.py` screener table · `app/static/` dashboard (app.js, discover.js, style.css)
- `deploy/` install.sh (one-time), update.sh (timer), report.py (health report)
