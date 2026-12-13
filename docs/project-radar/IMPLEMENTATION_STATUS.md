# Project Radar - Implementation Status

Status: current milestone, 2026-12-09. Standalone Radar. No Ruxt runtime. Dynamic agents. clients/ is in the main checkout, no git worktree. The app is not finished. Final suite is 5 cases; see FINAL_25.md (supersedes the Final 25 list, list only, not executed). No tests authorized yet, none executed. Real submissions stay off. Bourbon Penpot is not a dependency. H1 wake is hourly, prh1-radar-hourly-20261209, not 20 minutes. Client: four props views present in clients/radar-app/src (proposals, profile, inbox, settings), each exporting pub fn view and wired in main.rs; CLIENT_CAPABILITY_MAP.md has Write bodies and Platform coverage sections; Rune PoC present in clients/poc-rune (VERDICT.md: Linux aarch64 cargo check and headless scenes reported, login and interactive input unverified); GPUI PoC exists separately in clients/poc-gpui; Rune native window 1024x640 in clients/radar-app/src/main.rs (AppSpec, rune::run); Connect view is placeholder text only (relaunch with RADAR_URL, no input or action, no code in main.rs sets connected); no native ABI, transport is HTTP via radar-client with bearer in keyring and no shared DB; client and shell integration not yet verified; product integration remains incomplete. Release not complete. Release blocker: unexpected edit to radar/submissions/service.py duplicate detection is unverified; read-only review found service and scheduler differ on requires_reconciliation for simulated adapters and on failed/awaiting_approval candidate statuses. Preserve all files; no regression or correctness claim without verification. Real submissions stay off and final tests paused. Note: pr-client unexpectedly wrote radar/tests/test_release_auth.py outside ownership despite the instruction not to create missing tests; preserve it, do not run or count it. Client cargo test ran without authorization and reported zero tests. pr-gpui also reports an unauthorized cargo test with zero tests. Client transport restrictions remain unfixed and unverified and product integration unfinished.

Update 2026-12-10: native Rune window runs offline with data unconnected; real server-side ABI is not implemented; tests paused; GitHub importer has a possible owner-title overwrite risk; real submissions are off.

Current milestone 2026-12-09, live local demo verified: http://127.0.0.1:8814, PID 3214111, HTTP 200, workspace 2, own SQLite /home/shin/.local/share/project-radar/local-demo-20261209-0825.db (450560 bytes, 08:26), 4 recorded fixture opportunities, 3 mock drafts, 7 product agents (sqlite3 counts verified). Mock gateway, auth off, fixture mode on, real submissions off, loopback only; not live Model and not a production release. Demo workflow was initially threshold-blocked; integration is fixing demo only. Native timer prh1-radar-hourly-20261209 (1 hour), H1 wake not chat. CSS graphite palette + 248px sidebar saved 08:27; geometry, fonts and Overview not complete. Runtime bound-gateway facade saved 08:33 in radar/agents/context.py; scheduler root radar/scheduler.py + CLI 08:26, fencing fixes pending; workflows future API pending. Final suite (5 cases) not run; no test executed by the principal this turn. Worker screens reporting 17 worker, 22 workflows and 8 discovery pytest runs are unauthorized, outside the final 5, and never release verification. Design source: only the local tree design/penpot/radar/ (R00-R15 SVG+PNG, renderkit.py, radarkit.py). Bourbon Penpot is not available and is not a dependency; do not open, fetch, or cite it.

## 0. How to read this file

- Built means the file exists in radar/ and was found by listing or reading it in this milestone. Verified means it was checked live or by a run in this milestone and the check is named.
- This milestone verifies by source review and build only. Owner override, 2026-12-08 evening: STOP TESTING. No more pytest, component suites or repeat runs. The only future test execution is the centrally selected final cases (5; see FINAL_25.md). Do not run acceptance commands from old notes.
- No test pass is claimed in this milestone. The 20 test files under radar/tests/ exist and are listed in section 2, but none were run here.
- Anything labelled historical production unverified was recorded in an earlier session and has not been re-verified in this milestone. Do not treat it as a live or deployed fact.
- Repo state in this milestone: branch project-radar-initial-release, head ff41b2f (api: tokenised q search incl city and nospace match). radar/ and docs/project-radar/ are untracked (git status shows ?? for both). Nothing is committed or pushed by this docs worker.
- Eleven workers implement in this repo in parallel. This docs worker owns docs/project-radar/ and radar/README.md only. Other workers own code paths; this file describes the code as found, it does not change it.

## 1. What exists, by listing

Checked by ls in this milestone, 2026-12-08.

- Foundation: radar/db.py, audit.py, notify.py, config.py, auth.py, cli.py, __main__.py, pyproject.toml, requirements.txt, Dockerfile, docker-compose.yml, Makefile.
- Migrations: 18 files, radar/migrations/0001_core.sql through 0014_profile_variants.sql, then 0021_submission_version.sql, 0022_agent_tools.sql, 0023_execution_recovery.sql, 0024_durable_scheduling.sql. Numbers 0015 to 0020 have no file; the gap is as found, not explained here.
- Tests present, not run: 20 test files under radar/tests/ plus conftest.py, __init__.py, run_smoke.py, smoke_nodes.json and fixtures/. Files: test_agents, test_api, test_api_http, test_cli, test_core, test_discovery, test_foundation, test_gateway, test_gateway_release, test_independence, test_intelligence, test_matching, test_migration_release, test_modelproxy_client, test_policy, test_release_workflows, test_security, test_standalone_packaging, test_submissions, test_workflows.
- Web: 17 pages under radar/web/: agents, analytics, credentials, gateway, hierarchy, index, login, mlops, opportunities, opportunity, policies, profile, proposals, settings, sources, submissions, tasks. Plus radar/web/assets/app.js. ROADMAP.md says 17 pages; 17 files are present.
- Connectors: radar/connectors/ with base, http, registry, runner, store, api, live_seed, github_budget_comments, plus adapters/: arbeitnow, file_import, github_bounties, himalayas, hn_freelance, itviec, jobicy, jobsgo, json_api, manual_url, remoteok, rss, sitemap, topdev. No vietnamworks.py adapter file exists; see section 3.
- Matching: radar/matching/ scorer, store and related modules. Profile: radar/profile/ with cv_import and variants API. Proposals: radar/proposals/ api, engine, research, store.
- Gateway: radar/gateway/ api, base, mock, model, prompts, traces, plus modelproxy/ with attachments, client, client_http, config, protocol, recovery, recovery_classify, session, session_rearm, session_text, session_tracker, smoke, stream.
- Agents: radar/agents/ api, context, domain_skills, engineering, execution_policy, runtime, skills, store, tools. No fixed roster; agents and tasks are SQLite rows.
- Workflows: radar/workflows/ api, autopilot, engine, pipeline, plan_api, skills. Submissions: radar/submissions/ adapters, api, apply_resolver, ats_adapter, base, email_adapter, itviec_adapter, mock_portal, playwright_adapter, service, store.
- Credentials: radar/credentials/ store and verify. Policy: radar/policy/. Opportunities: radar/opportunities/ model, normalize, store.

## 2. Phase status

Phases 0 to 10, per ROADMAP.md, updated to this milestone. Partly done unless stated otherwise.

- Phase 0 Audit and docs: partly done. AUDIT.md, ARCHITECTURE.md, DECISIONS.md, ROADMAP.md and this file exist. Missing: lead verification that audit results are recorded and no unrun test pass is claimed.
- Phase 1 Foundation: partly done. db, audit, notify, config, conftest, migration 0001 exist. Missing: a test run proving the migrated in-memory database works; testing is paused by the owner override.
- Phase 2 Discovery: partly done. Opportunities model, normalize and store, connectors base, http, registry, runner, store, migration 0011, concrete adapters exist. Missing: live discovery sources beyond fixtures, verified in this milestone.
- Phase 3 Profile and matching: partly done. Profile store, portfolio, verified facts, matching scorer and store exist. Missing: a test run proving rank() scores non-duplicates against the verified profile with explanations; testing paused.
- Phase 4 Gateway and proposals: partly done. Gateway with model and mock providers, completion and streaming, traces, migration 0006, proposal drafting exist. Missing: a real Model proxy run verified in this milestone; only the mock provider is verified offline in earlier records.
- Phase 5 Agents and skills: partly done. Dynamic runtime, skills, policy gate exist. Missing: a test run proving spawn, delegate, defer and checkpoint behaviour; testing paused. Lease recovery, pause and cancel fencing, approval freshness and mock challenge resume are in progress by other workers in this milestone, not claimed done here.
- Phase 6 Workflows: partly done. Workflow engine and acquire pipeline exist. Missing: a run proving a workflow runs acquire end to end with checkpoints and leases; testing paused. The generic simulated-outcome guard (block simulated adapters from updating real win outcomes) is in progress by another worker, not claimed done here.
- Phase 7 HTTP API: partly done. FastAPI app with one router per module plus overview, analytics, mlops, health and notifications exists. Missing: a test run proving every router is reachable; testing paused.
- Phase 8 Frontend: partly done. Static app.js shell plus 17 pages under radar/web/ exist, no build step. Missing: verification that each page mounts, calls the API and renders.
- Phase 9 End-to-end and deploy: partly done. CLI entry point, demo, serve, worker, migrate, status and Docker packaging exist. Missing: the end-to-end test file; the full acquire flow has not been run offline from CLI and API in this milestone.
- Phase 10 Learn and evaluate: not started. Outcome tracking feeding match history exists in code (matching/feedback.py, matching/store.py _load_history, matching/scorer.py history weight 0.10, store.rank()), but no test has shown a recorded outcome changing a later ranking in this milestone. History is won/lost only; no_reply is dropped by _load_history, and applied/expired never enter it. GET /api/matches/{opp_id} on-the-fly scoring is not blocked on that ground: matching/api.py:37 passes conn to _load_history(conn), verified 2026-12-09.

## 3. Discovery sources

From SOURCES.md, checked 2026-12-08. Live counts below are from the lead brief and live checks on that date, not re-verified in this milestone.

- Live as recorded: GitHub (250 fetched, 88 kept, 4 label queries), Hacker News (188, freelance and hiring threads), Remote OK (99, attribution required with a link back to Remote OK).
- ITviec: live source as recorded, verified by independent re-check 2026-12-08 06:19 ICT in session 3: 19 devops operations, first 3 descriptions 3018, 4654 and 3429 chars. robots.txt allows all except /subscriptions/new; terms 2.2 allow retrieval for reasonable personal use.
- VietnamWorks: seeded in live_seed.py (kind vietnamworks) but no adapter file exists, so it is not built.
- JobsGO: adapter written (radar/connectors/adapters/jobsgo.py), not yet seeded on prod as recorded. robots.txt allows listings; detail pages carry JobPosting JSON-LD.
- CareerLink: in progress as recorded; terms review and adapter in progress, no result claimed.
- Excluded: TopDev (connection resets from Radar client; api.topdev.vn robots.txt disallows all; no live jobs retrieved), TopCV (Cloudflare challenge for automated clients; no adapter written), Remotive and Grants.gov (robots.txt disallows automated access), We Work Remotely (terms forbid building a job search service on its data; no adapter written), Glints (robots.txt disallows job listing pages), CareerViet (robots.txt disallows job pages).
- Himalayas: disabled on prod as recorded; API answers Radar honest client with a Cloudflare 403 challenge. Radar does not evade challenges.

## 4. Gateway, proposals and agents

- Gateway providers model and mock exist, selected by LLM_PROVIDER. Mock gives deterministic offline responses; mock behaviour is never presented as real. LLM fallback is off by default. Every model call goes through get_gateway() and is traced.
- ModelProxy client, session, stream, recovery and recovery_classify modules exist under radar/gateway/modelproxy/. A smoke entry point exists (python -m radar.gateway.modelproxy.smoke, one live Model round trip, never prints the key). No live round trip is claimed in this milestone.
- Proposal drafting from matched opportunities plus verified facts exists, policy-gated and versioned, with claims checked. Default policy mode DISCOVER_ONLY denies drafting; the demo switches its own in-memory DB to ASSISTED so drafts run.
- Agent runtime claims tasks with a 300s lease, spawns and delegates children, defers blocked tasks and re-runs them when children are terminal, checkpoints state and cascades cancellation to children. Skills: discover.run, match.rank, opportunity.research, proposal.draft, acquire.fanout. acquire.fanout spawns a researcher and a proposal-writer per opportunity; the draft task depends on the research task.
- Autopilot: radar/workflows/autopilot.py exists, runs every 300s, guarded, drafting through acquire.fanout and executing at most 3 approvals as recorded. Built, not verified in this milestone.

## 5. Submissions, credentials and auth

- Submission adapters present: ats_form, ITviec session (radar/submissions/itviec_adapter.py, ItviecAdapter, name itviec, real True), email, playwright, mock portal. Each supports a dry-run preview that inspects fields and returns unanswered required questions as a challenge instead of submitting. No adapter solves CAPTCHA or MFA, clicks a final Submit or Apply button in a dry run, or sends email outside a dry run without approval.
- Still not real: no real application has been sent yet, as recorded. Real submissions are disabled by default (RADAR_ALLOW_REAL_SUBMISSIONS must be explicitly enabled) and disabled on prod until the owner enables them. Every submission carries an idempotency key, unique in the database.
- Credentials: Fernet-encrypted at rest, key in RADAR_VAULT_KEY, secrets never returned by the API, every use audited. Verification per kind; password credentials have no safe automatic check. Store, API, page, vault and capture are built; in this milestone they are not re-verified beyond source review.
- Auth is fail-closed: without a configured owner hash, login returns 503 and protected pages and APIs stay blocked, unless RADAR_AUTH=off for local-only use. Session is an HMAC-signed cookie valid 7 days. POST /api/auth/token exists as recorded (HMAC-signed bearer token valid 30 days); no live token round-trip is claimed in this milestone.

## 6. Historical production, unverified

Recorded in earlier sessions on 2026-12-08, not re-verified in this milestone. Do not treat as live or deployed fact.

Session 3:

- CV profiles with OCR as recorded: PDF import returns OCR text, 6037 chars, 67 variant facts, fit_score 4 for DevOps Engineer against kubernetes, aws and CI-CD, reimport keeps the same id. Variants API as recorded: text import 201, PDF upload 201 with OCR text and 26 skills, list 200 with no cv_text, delete 204 then 404.
- Credential verification as recorded: expired ITviec cookies recorded with a logged-out marker. Capture zen dry-run found 4 cookies; interactive capture and live upload were not run.
- Prod opportunities as recorded: 504 total, GitHub 135, Hacker News 188, Remote OK 99, ITviec 82. ITviec last run 2026-12-08T07:58:51Z fetched 82, created 0, updated 82, status ok.
- CV profiles on prod as recorded: two CV profiles OCR'd on the server. One ITviec session stored.

Session 4, evening:

- Prod pipeline run on bourbon as recorded, no person applied: 38 agent-runtime agents done, 9 proposals drafted through Model, 9 submission attempts via ats_form: 8 failed with no submit button found (Ashby forms), 1 stopped at a challenge. 0 applications sent. Owner target: 30.
- Model pool for extra gadgets as recorded: harness extension accepts an endpoints list and MODEL_PROXY_ENDPOINT (6 node tests pass as recorded); Radar gateway config.py accepts MODEL_PROXY_ENDPOINT; agent-toolkit/scripts/model-pool provides list, health, pick, env and spawn-prefix, and with no endpoints list it sets nothing. Only one gadget (g1, :8766) exists; a second needs the owner to pair it. Whether a second gadget raises the 35 to 40 session ceiling is not verified.
- Web Submissions page as recorded: Needs your answer card using GET /api/challenges and POST /api/challenges/{id}/resolve; node --check passes as recorded; not live-tested; not deployed.
- Rune app as recorded: proposals.rs and profile.rs written (helper-reported cargo check pass); main shell plus actions and connect view in progress.
- In progress as recorded, no results: Ashby, Greenhouse and Lever submit fix, ITviec apply dry run, CareerLink source, Ruxt CV pull, Deploy C staging.
- Codex is no longer used (owner, 2026-12-08); all development is harness and Model helpers.

## 7. Known gaps and blockers

- radar/ and docs/project-radar/ are untracked; nothing is committed or pushed.
- Migration numbers 0015 to 0020 have no files.
- VietnamWorks has no adapter; CareerLink adapter is in progress; TopDev and TopCV are excluded.
- No test pass is claimed in this milestone under the owner testing override; the only future test execution is the centrally selected 5 final cases.
- Lease recovery, pause and cancel fencing, approval freshness, mock challenge resume and the simulated-outcome guard are in progress by other workers; none is claimed done in this file.
- Phase 10 has no recorded outcome changing a later ranking.
- No real application has been sent; real submissions stay disabled until the owner enables them.

## 8. How to reproduce (source review only)

- git status --short --branch; git log --oneline -10
- ls radar/migrations/; ls radar/tests/; ls radar/web/*.html; ls radar/connectors/adapters/; ls radar/gateway/modelproxy/
- python -m radar demo --db :memory:
- python -m radar serve, then GET /api/health
- MODEL_PROXY_CONFIG=<proxy config json> python -m radar.gateway.modelproxy.smoke (one live Model round trip; never prints the key)
