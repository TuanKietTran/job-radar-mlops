# Project Radar

Status: current milestone, 2026-12-09. Standalone Radar. No Ruxt runtime. Dynamic agents. clients/ is in the main checkout, no git worktree. The app is not finished. FINAL_25 was not executed. Real submissions stay off. Bourbon Penpot is not a dependency. H1 wake is hourly, prh1-radar-hourly-20261209, not 20 minutes. Client: four props views present in clients/radar-app/src (proposals, profile, inbox, settings), each exporting pub fn view and wired in main.rs; CLIENT_CAPABILITY_MAP.md has Write bodies and Platform coverage sections; Rune PoC present in clients/poc-rune (VERDICT.md: Linux aarch64 cargo check and headless scenes reported, login and interactive input unverified); GPUI PoC exists separately in clients/poc-gpui; client and shell integration not yet verified; product integration remains incomplete. Release not complete.

Current milestone 2026-12-09: coordination every hour via native timer prh1-radar-hourly-20261209, active. Local app only, own SQLite DB and auth, no deployed server or Ruxt needed. Tests paused; the 17/22/8 pytest runs reported on worker screens are unauthorized, outside final25, and never release verification. No test executed by the principal this turn.

Quiet triage console for project leads: discover opportunities, rank them, draft proposals, and track submissions. Nothing here performs a real submission unless `RADAR_ALLOW_REAL_SUBMISSIONS` is explicitly enabled; the demo runs with the mock LLM and mock submission adapter. Auth is fail-closed: without a configured owner hash, login returns 503 and protected pages and APIs stay blocked, unless `RADAR_AUTH=off` is set for local-only use.

## Run locally

```sh
python -m venv .venv
.venv/bin/pip install -r radar/requirements.txt
.venv/bin/python -m radar migrate
.venv/bin/python -m radar demo
.venv/bin/python -m radar serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` for the UI and `GET /api/health` for health. In a second terminal, run the worker:

```sh
.venv/bin/python -m radar worker
```

## Authentication

Generate a PBKDF2 owner hash (prompts for the password, prints a `pbkdf2_sha256$600000$...` hash):

```sh
.venv/bin/python -m radar auth hash
```

Set `RADAR_OWNER_PASSWORD_HASH` to that hash in the environment (export it before running `serve`/`worker`); a plain `.env` file is not auto-loaded by local runs, only Docker Compose loads one. Never commit the hash or the password. Then sign in at `/login.html`; the session is an HMAC-signed cookie valid for 7 days. `RADAR_AUTH=off` disables auth and is local-only only: never use it for a shared or network-exposed deployment.

## Live sources (no fixtures)

Fixture mode is on by default. For live data, set `RADAR_FIXTURE_MODE=false`, migrate, then seed the verified-live sources:

```sh
RADAR_FIXTURE_MODE=false .venv/bin/python -m radar migrate
RADAR_FIXTURE_MODE=false .venv/bin/python -m radar sources seed-live
```

`seed-live` is idempotent and creates no fixtures or fake opportunities. It seeds only GitHub Bounties (verified live against the GitHub search-issues API on 2026-12-08, 60-minute schedule). Remote OK is not seeded, pending attribution UI: its terms require a follow link back to the Remote OK URL and naming Remote OK as the source, and no logo use without written permission. Hacker News records link to their original comments.

Make targets (run from the repo root, or `cd radar` first):

```sh
make -f radar/Makefile test serve worker demo migrate status
docker docker-up docker-down
```

## Run with Docker

Build context is the `radar/` directory itself.

```sh
cd radar
docker build -t project-radar .
docker compose up --build -d
```

This starts `api` on `http://127.0.0.1:8000` and a `worker`, sharing the `radar_data` volume (`/data/radar.db` in both containers). The image runs as non-root user `radar`, exposes port 8000, and health-checks `GET /api/health` every 30s.

For the Model gateway, create a `.env` file next to `docker-compose.yml` (never commit it; it holds credentials):

```sh
LLM_PROVIDER=model
MODEL_BASE_URL=https://your-model-gateway.example/v1
MODEL_API_KEY=your-key
MODEL_NAME=model
```

Stop with `docker compose down`. Data stays in the `radar_data` volume; add `-v` to remove it.

## CLI

```sh
python -m radar migrate    # apply pending migrations
python -m radar demo       # migrate, seed demo data, run one mock acquire workflow
python -m radar serve --host 127.0.0.1 --port 8000
python -m radar worker [--workers N]
python -m radar discover [--source ID | --due]
python -m radar sources seed-live  # seed verified-live sources (GitHub Bounties only)
python -m radar rank [--limit 20]
python -m radar status     # db path, settings, table counts, migrations applied
```

## Environment

| Variable | Default | Notes |
| --- | --- | --- |
| `RADAR_DB` | `data/radar/radar.db` | SQLite path; `/data/radar.db` in Docker |
| `LLM_PROVIDER` | `model` | `mock` for demo/tests |
| `MODEL_BASE_URL` | unset | Model gateway base URL |
| `MODEL_API_KEY` | unset | Model gateway key; keep in `.env`, never commit |
| `MODEL_NAME` | `model` | Model name |
| `MODEL_TIMEOUT_SECONDS` | `120` | Gateway timeout |
| `LLM_ALLOW_FALLBACK` | `false` | Allow LLM fallback |
| `RADAR_WORKERS` | CPU count | Worker count |
| `RADAR_ALLOW_REAL_SUBMISSIONS` | `false` | Keep `false` unless a real submission is intended |
| `RADAR_AUTH` | unset (auth on) | `off` disables auth; local-only only |
| `RADAR_OWNER_PASSWORD_HASH` | unset | PBKDF2 hash from `python -m radar auth hash`; never commit it |
| `RADAR_FIXTURE_MODE` | `true` | Fixture/demo mode; set `false` for live sources |

## Tests

```sh
.venv/bin/pytest radar/tests -q
```

## Agents

- Agents and tasks are rows in SQLite (`radar/agents/store.py`); no fixed roster, no hard-coded caps on agent count, depth or subtasks. Concurrency comes only from `RADAR_WORKERS` (default CPU count).
- Runtime (`radar/agents/runtime.py`) claims tasks with a 300s lease, spawns and delegates children, defers blocked tasks via `ctx.defer(ids)` and re-runs them when children are terminal, checkpoints state, and cascades cancellation to children.
- Skills (`radar/agents/domain_skills.py`): `discover.run`, `match.rank`, `opportunity.research`, `proposal.draft`, `acquire.fanout`. `acquire.fanout` spawns a researcher and a proposal-writer per opportunity; the draft task depends on the research task.
- Policy gate: `proposal.draft` and `acquire.fanout` ask the policy engine about `draft_proposal` before drafting. Default mode `DISCOVER_ONLY` denies drafting; a deny raises in `proposal.draft` and returns zero proposals in `acquire.fanout`. The demo switches its own in-memory DB to `ASSISTED` so drafts run.
- The runtime never calls a model directly; all model work goes through the gateway, so traces, cost and latency are recorded per task and agent.
