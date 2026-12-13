# Project Radar - Roadmap

Phases 0 to 10. Status is as of 2026-12-09, current milestone. Standalone Radar. No Ruxt runtime. Dynamic agents. clients/ is in the main checkout, no git worktree. The app is not finished. Final 5 was not executed; FINAL_25.md supersedes the Final 25 list. Real submissions stay off. Bourbon Penpot is not a dependency. H1 wake is hourly, prh1-radar-hourly-20261209, not 20 minutes. Client: four props views present in clients/radar-app/src (proposals, profile, inbox, settings), each exporting pub fn view and wired in main.rs; CLIENT_CAPABILITY_MAP.md has Write bodies and Platform coverage sections; Rune PoC present in clients/poc-rune (VERDICT.md: Linux aarch64 cargo check and headless scenes reported, login and interactive input unverified); GPUI PoC exists separately in clients/poc-gpui; Rune native window 1024x640 in clients/radar-app/src/main.rs (AppSpec, rune::run); Connect view is placeholder text only (relaunch with RADAR_URL, no input or action, no code in main.rs sets connected); no native ABI, transport is HTTP via radar-client with bearer in keyring and no shared DB; client and shell integration not yet verified; product integration remains incomplete. Release not complete. Release blocker: unexpected edit to radar/submissions/service.py duplicate detection is unverified; read-only review found service and scheduler differ on requires_reconciliation for simulated adapters and on failed/awaiting_approval candidate statuses. Preserve all files; no regression or correctness claim without verification. Real submissions stay off and final tests paused.

Update 2026-12-10: native window runs offline; overview and matches work is in progress; server-side ABI and release verification remain incomplete; tests paused.

Current milestone 2026-12-09, live local demo verified: http://127.0.0.1:8814, PID 3214111, HTTP 200, workspace 2, own SQLite /home/shin/.local/share/project-radar/local-demo-20261209-0825.db, 4 recorded fixture opportunities, 3 mock drafts, 7 product agents. Mock gateway, auth off, fixture mode on, real submissions off, loopback only; not live Model and not a production release. Demo workflow was initially threshold-blocked; integration is fixing demo only. Native timer prh1-radar-hourly-20261209 (1 hour), H1 wake not chat. CSS graphite palette + 248px sidebar saved 08:27; geometry, fonts and Overview not complete. Runtime bound-gateway facade saved 08:33; scheduler root radar/scheduler.py + CLI 08:26, fencing fixes pending; workflows future API pending. Final 5 tests not run; the 17/22/8 pytest runs reported on worker screens are unauthorized, outside the final 5, and never release verification. Design source: only the local tree design/penpot/radar/ (R00-R15 SVG+PNG, renderkit.py, radarkit.py). Bourbon Penpot is not available and is not a dependency; do not open, fetch, or cite it.

Statuses are partly done unless stated otherwise; the lead updates status after verification.

Owner override, 2026-12-08 evening: STOP TESTING. No more pytest, component suites or repeat runs. The only future test execution is the centrally selected 5 final cases. Verification in this milestone is by source review and build only. Every phase exit below that needs a test run is therefore still open, and no test pass is claimed in this milestone. See IMPLEMENTATION_STATUS.md.

## Phase 0 - Audit and docs - partly done

- Missing: lead verification that audit results are recorded and no unrun test pass is claimed.
- Audit the existing Job Radar code: services/api, crawler, ingest, ai, salary, mlops and web, with exact check results.
- Write AUDIT.md, ARCHITECTURE.md, DECISIONS.md, ROADMAP.md and IMPLEMENTATION_STATUS.md. ARCHITECTURE.md and IMPLEMENTATION_STATUS.md were rewritten in this milestone as standalone Radar, current milestone, 2026-12-08.
- Exit: audit results recorded, no test pass claimed unless run, architecture and decisions written.

## Phase 1 - Foundation - partly done

- Missing: a test run proving the migrated in-memory database works and core tests pass (testing paused by the owner).
- radar/db.py, audit.py, notify.py, config.py, tests/conftest.py, migration 0001_core.
- Connection handling, migrations, UTC time, IDs, JSON helpers, FastAPI get_conn dependency, audit and notifications, settings from env.
- Exit: migrated in-memory database works in tests, core tests pass.

## Phase 2 - Discovery - partly done

- Missing: live discovery sources beyond fixtures, verified in this milestone. See SOURCES.md and IMPLEMENTATION_STATUS.md section 3.
- Opportunities model, normalize and store, migration 0002_opportunities.
- Connectors base, http (FixtureHttp and LiveHttp), registry, runner and store, migration 0011_sources, plus concrete source adapters. 14 adapter files exist, including itviec, github_bounties, hn_freelance, remoteok, himalayas, jobsgo, jobicy, arbeitnow. No vietnamworks.py adapter exists. CareerLink adapter is in progress by another worker.
- Exit: a fixture fetch normalizes, dedups and stores an opportunity offline.

## Phase 3 - Profile and matching - partly done

- Missing: a test run proving rank() scores non-duplicates against the verified profile with explanations (testing paused).
- Profile store, portfolio and verified facts, migration 0003_profile. CV variants import with text and OCR, migration 0014_profile_variants.
- Matching text similarity, scorer and store, migration 0004_matches. Explainable matching and a generic simulated-outcome exclusion are in progress by another worker in this milestone.
- Exit: rank() scores non-duplicate opportunities against the verified profile with explanations.

## Phase 4 - Gateway and proposals - partly done

- Missing: a real Model proxy run verified in this milestone; only the mock provider is verified offline in earlier records.
- Gateway with model and mock providers, completion and streaming, traces, migration 0006_model_traces. ModelProxy client, session, stream, recovery and recovery_classify under radar/gateway/modelproxy/.
- Proposal drafting from matched opportunities plus verified facts only, migration 0007_proposals. Proposal pricing schema alignment with nullable pricing, explicit agent gateway through draft and research, and atomic profile import with generic GitHub identity are in progress by another worker in this milestone.
- Preserved gateway source application (radar/gateway and gateway accounting from the preserved after-stop tree) is in progress by another worker; the gateway must route every inference with no fallback by default.
- Exit: a proposal drafts offline via the mock provider with no invented facts.

## Phase 5 - Submissions and policy - partly done

- Missing: an end-to-end mock submission run proving the idempotency key under retry (testing paused).
- Submission adapters (mock first, optional browser adapter), store and service, migration 0008_submissions, plus 0021_submission_version. Adapters present: ats_form, ITviec session, email, playwright, mock portal.
- Policy engine, modes, decide, pause and resume, migration 0010_policy. Default mode DISCOVER_ONLY denies drafting; real submissions are denied by default.
- The generic simulated-outcome guard (block simulated adapters from updating real win outcomes) is in progress by another worker in this milestone, not done.
- Exit: a mock submission runs end to end with an idempotency key, and a real submission is denied by default.

## Phase 6 - Agents and workflows - partly done

- Missing: a full acquire workflow run with checkpoints and leases verified end to end.
- Agent and task store, runtime, context and skills, migration 0005_agents, plus 0022_agent_tools and 0023_execution_recovery. Per-agent gateway and context injection, dynamic delegation, durable engineering tools, cancellation and recovery are in progress by another worker in this milestone.
- Workflow engine and the acquire pipeline, migration 0009_workflows. Lease recovery, pause and cancel fencing, approval freshness, mock challenge resume and idempotent submissions are in progress by another worker in this milestone.
- Durable scheduling tables (migration 0024_durable_scheduling.sql) landed; radar/workflows/scheduler.py with restart recovery is still in progress by another worker (no such file as of 2026-12-09); CLI and app and system startup are to fail closed on migration and router errors. Migration numbers 0015 to 0020 have no files, as found.
- Autopilot (radar/workflows/autopilot.py, every 300s, guarded) exists; built, not verified in this milestone.
- Exit: a workflow runs acquire (discover, match, propose, submit, track) with checkpoints and leases.

## Phase 7 - HTTP API - partly done

- Missing: a test run proving every module router is reachable through the app (testing paused).
- FastAPI app, one router per module, plus overview, analytics, mlops, health and notifications.
- Exit: every module router is included and reachable through the app in tests.

## Phase 8 - Frontend - partly done

- Missing: verification that each page mounts, calls the API and renders.
- Static app.js shell plus 17 pages under radar/web/, no build step. Correction to earlier docs: 17 pages are present (agents, analytics, credentials, gateway, hierarchy, index, login, mlops, opportunities, opportunity, policies, profile, proposals, settings, sources, submissions, tasks), not 15.
- Exit: each page mounts, calls the API, and renders its table or detail view.

## Phase 9 - End-to-end and deploy - partly done

- Missing: the end-to-end test file; the full acquire flow has not yet run offline from CLI and API.
- End-to-end checks in fixture mode, CLI entry point and deployment packaging. CLI covers serve, worker, demo, migrate, status, auth hash, sources seed-live.
- Exit: the full acquire flow runs offline from CLI and API, with failures reported honestly.

## Phase 10 - Learn and evaluate - not started

- Missing: a test proving a recorded outcome changes a later ranking. Only scorer-level test_history_win_rate exists; no test in radar/tests/test_matching.py seeds an outcome and re-runs rank().
- Outcome tracking feeding match history is won/lost only: radar/matching/feedback.py outcome_history() takes owner-recorded opportunity status won/lost and submitted, non-mock submission outcomes won/lost/no_reply (latest per opportunity), and radar/matching/store.py _load_history() drops no_reply before scoring. Applied and expired never enter history. History in radar/matching/scorer.py is wins/total in the same-category pool (whole history if none in category), 0.5 with no history, weight 0.10.
- Exit: a test seeds won and lost outcomes in the same category, runs rank(), and shows scores move in the expected direction versus no history, with no_reply having no effect; evaluation results are recorded rather than asserted. Blocked item verified 2026-12-09, false: radar/matching/api.py GET /{opp_id} passes conn to _load_history(conn) (api.py:37), so on-the-fly scoring with no saved match is not blocked on that ground.
