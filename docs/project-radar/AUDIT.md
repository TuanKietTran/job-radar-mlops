# Project Radar - Phase 0 audit

Date: 2026-12-07
Scope: existing Job Radar code in this repo, before Project Radar (radar/) is complete.
Method: file listing plus the five checks below. Only claims verified by reading or running are stated as fact.

## 1. Checks run and exact results

### 1.1 `.venv/bin/pytest services -q`

Result: FAILED at collection, 0 tests ran.

- 3 errors during collection, 1 warning, in 0.26s.
- services/api/tests/test_api.py: TypeError: create_app() got an unexpected keyword argument 'jobs'.
- services/api/tests/test_filters_openapi.py: same TypeError, same 'jobs' keyword.
- services/api/tests/test_search.py: ImportError: cannot import name 'load_jobs' from 'app' (resolved to services/ai/app.py).
- Warning: StarletteDeprecationWarning about using httpx with starlette.testclient; suggests httpx2.

Correction 2026-12-07: the all-at-once failure is a collection-mode artefact, not a broken API suite. Run separately, from the repo root:

- services/api/tests: 28 passed, 1 warning in 0.25s
- services/ai: 14 passed, 1 warning in 0.20s
- services/ingest: 21 passed in 49.70s
- services/salary: 1 error in 0.06s, ModuleNotFoundError: No module named 'services'; PYTHONPATH=. .venv/bin/pytest services/salary -q: 68 passed in 0.08s
- services/crawler: no tests ran in 0.01s; services/crawler/tests contains only fixtures, no test files

The repo check is Makefile verify, which runs only `.venv/bin/pytest services/api/tests -q`. The all-at-once run collides bare `app` modules (services/ai/app.py shadows services/api/app.py) and, for salary, pytest puts services/ rather than the repo root on sys.path because services/__init__.py does not exist, so `services.salary` is not importable without PYTHONPATH=.

### 1.2 `.venv/bin/python -m unittest discover mlops`

Result: PASS.

- Ran 209 tests in 5.473s, OK.
- The tail output showed repeated salary-model training lines, for example trained salary with mae about 2107084.5, rmse about 2717867.8, rows 120, test_rows 24, followed by registered salary v1 at stage dev and promoted to staging and production.

### 1.3 `python3 docs/platform/check.py`

Result: PASS, exit 0. Output was a single line: check: PASS.

### 1.4 `git status --short`

Result: clean tracked tree, one untracked directory. Only entry: ?? radar/. No modified, staged, or deleted tracked files were listed.

### 1.5 `git log --oneline | head`

Head commit: ff41b2f api: tokenised q search incl city and nospace match

Next entries, in order:
- 8b187d3 Merge remote-tracking branch 'origin/wip/scale/s4-etl-index' into HEAD
- 05fb221 Merge remote-tracking branch 'origin/wip/realdata/c-6-careerlink' into HEAD
- f5ab6ef Merge remote-tracking branch 'origin/wip/docs/sources-eval' into HEAD
- 604851c rd-c-6-careerlink-adapter-fixtures-test-14-14
- ad6ea09 S4 WIP: sharded ETL module (wind-down, partial, no tests yet)
- 9cf8b60 docs-sources-verify-hoteljob-500-cause
- 9030b15 Remove agent traces from docs, tests and web
- 4589e96 docs: add sources.md with evaluated chosen 10 providers
- 6ff06d5 Merge branch 'realdata/c-4-adapter-2'

## 2. What the existing code contains

Verified by directory and file listing only. Behaviour below is inferred from file and module names, not from running each service end to end, except where a check above proves otherwise.

### 2.1 services/api

Files seen: README.md, app.py, main.py, openapi.json, requirements.txt, tests test_api.py, test_filters_openapi.py, test_redirect_clicks.py, test_search.py.

- Appears to be the HTTP API for job search, with an OpenAPI spec checked in as openapi.json.
- Current tests do not collect (see 1.1), so search behaviour is not verified by a passing test run here.

### 2.2 services/crawler

Files seen: __init__.py, crawl.py, fetch.py, adapters/__init__.py, adapters arbeitnow.py, careerlink.py, itviec.py, remoteok.py, vieclam24h.py, weworkremotely.py.

- Six source adapters, one per provider named above, plus a crawl entry point and a fetch helper.
- Recent history mentions fixture mode, sitemap and JSON API adapters, and adapter fixture tests, which matches the adapter-per-source shape.

### 2.3 services/ingest

Files seen: __init__.py, dedupe.py, docstore.py, normalize.py, sharded.py, store.py, schema/, tests/.

- Appears to own ingest normalization, dedup, document storage and a sharded store. Contents were listed, not read in full, so no deeper behaviour claim is made here.

### 2.4 services/ai

Files seen: README.md, __init__.py, app.py, ledger.py, main.py, requirements.txt, serving.py, tests/__init__.py, tests/test_app.py.

- Appears to be an AI service with its own app and serving entry points and a ledger module.
- test_search.py under services/api imports from an app module that resolves to services/ai/app.py, which is part of the collection failure in 1.1.

### 2.5 services/salary

Files seen: __init__.py, cli.py, salary_engine.py, README.md, examples.md, tests/.

- Appears to own salary estimation, with a CLI and an engine module. The salary model training lines in 1.2 came from the mlops unittest run, not from a direct read of services/salary.

### 2.6 mlops

Top-level entries seen: cicd, data, eval, features, features-extra, governance, iac, ingest, lakehouse-extra, Makefile, maturity, metadata, monitoring, orchestration, registry, scripts, serving, tests, training, README.md, __init__.py.

- A broad MLOps tree: orchestration with dag.py, dagster_mapping.md, dagster_stub.py and run.py; registry with registry.py; serving with app.py and canary.py; plus eval, features, monitoring, training, governance, iac, data, lakehouse-extra, maturity, metadata, cicd, scripts and tests.
- mlops/tests includes test_arbeitnow.py. The full mlops test list was not enumerated here.
- Unittest result is PASS, 209 tests (see 1.2).

### 2.7 web

Files seen: README.md, direction.md, index.html, job.html, companies.html, pricing.html, tools.html, assets/, pages-extra/, tools/.

- A static web frontend for the existing Job Radar, with job, companies, pricing and tools pages.
- This is separate from radar/web/, which is the new static frontend for Project Radar.

### 2.8 docs

Top-level entries seen: cards/, evidence/, mlops-governance/, platform/, sources.md.

- docs/platform/check.py passes (see 1.3).
- docs/sources.md is recorded in history as listing evaluated chosen providers.

## 3. Reusable ideas for Project Radar

These are ideas suggested by the existing structure, not code to import. Project Radar must not import from services/, mlops/ or ops/.

- Adapter-per-source crawling: one adapter per provider, with a shared fetch and crawl entry point. This maps directly to the connector base, registry and concrete adapters in radar/.
- Fixture-mode crawling and recorded fixtures: the existing history mentions fixture mode and adapter fixture tests. Radar keeps the same discipline with FixtureHttp and recorded fixtures for offline tests.
- Checked-in OpenAPI spec: services/api keeps openapi.json. Radar should keep its API surface explicit per module router, even though the spec file itself is not copied.
- Separate serving, registry and evaluation concerns in mlops: registry, serving with canary, eval and monitoring as distinct areas. Radar mirrors this separation at smaller scale with gateway traces, proposals, submissions, policy and workflows as distinct modules.
- Salary model training and promotion flow (train, register, promote dev to staging to production): a useful pattern for any learned component, but Radar matching is specified as stdlib TF-IDF, so no model training is assumed for matching.
- Ingest dedup and normalize as separate steps: dedupe.py and normalize.py as distinct modules. Radar keeps the same split in opportunities normalize and store upsert dedup.

## 4. Gaps and blockers found

- services/api tests pass when run as the repo check does (28 passed). Do not run `pytest services -q` all at once; it fails at collection on bare-`app` shadowing. Salary needs PYTHONPATH=. to collect (68 passed with it). Radar itself is independent and is not blocked by this.
- radar/ is untracked (?? radar/). That is expected during the parallel build; it is listed here so the clean-tree claim in 1.4 is not misread as radar/ being committed.
- No radar/ tests were run by the docs owner in this audit. No Radar test pass is claimed in this file.

## 5. Audit status

- Phase 0 audit: checks recorded, inventory complete at file-listing level for services/ingest and services/salary as of 2026-12-07.
- mlops unittest: PASS, 209 tests in 5.473s. services pytest, run separately: api/tests 28 passed, ai 14 passed, ingest 21 passed, salary 68 passed with PYTHONPATH=., crawler no tests. docs/platform/check.py: PASS.
