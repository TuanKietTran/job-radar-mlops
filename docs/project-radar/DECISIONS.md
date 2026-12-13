# Project Radar - Decisions

Status: current milestone, 2026-12-09. Standalone Radar. No Ruxt runtime. Dynamic agents. clients/ is in the main checkout, no git worktree. FINAL_25 was not executed. Bourbon Penpot is not a dependency. The app is not finished. Real submissions stay off. H1 wake is hourly, prh1-radar-hourly-20261209, not 20 minutes. Client: four props views present in clients/radar-app/src (proposals, profile, inbox, settings), each exporting pub fn view and wired in main.rs; CLIENT_CAPABILITY_MAP.md has Write bodies and Platform coverage sections; Rune PoC present in clients/poc-rune (VERDICT.md: Linux aarch64 cargo check and headless scenes reported, login and interactive input unverified); GPUI PoC exists separately in clients/poc-gpui; client and shell integration not yet verified; product integration remains incomplete. Release not complete.

Current milestone 2026-12-09, live local demo verified: http://127.0.0.1:8814, PID 3214111, HTTP 200, workspace 2, own SQLite /home/shin/.local/share/project-radar/local-demo-20261209-0825.db, 4 recorded fixture opportunities, 3 mock drafts, 7 product agents. Mock gateway, auth off, fixture mode on, real submissions off, loopback only; not live Model and not a production release. Demo workflow was initially threshold-blocked; integration is fixing demo only. Native timer prh1-radar-hourly-20261209 (1 hour), H1 wake not chat. CSS graphite palette + 248px sidebar saved 08:27; geometry, fonts and Overview not complete. Runtime bound-gateway facade saved 08:33 in radar/agents/context.py; scheduler root radar/scheduler.py + CLI 08:26, fencing fixes pending; workflows future API pending. Final 25 tests not run; no test executed by the principal this turn. Design source: only the local tree design/penpot/radar/ (R00-R15 SVG+PNG, renderkit.py, radarkit.py). Bourbon Penpot is not available and is not a dependency; do not open, fetch, or cite it.

ADR-style record. Status is Accepted unless stated otherwise. Each entry states context, decision and consequences. No test pass is claimed in this milestone; verification here is by source review only, per the owner override (STOP TESTING, 2026-12-08 evening).

## ADR-1: SQLite plus migrations, with Postgres-ready SQL

Context: Radar needs durable state for opportunities, matches, agents, tasks, proposals, submissions, workflows, policy and traces, with a single-file store that works offline and in tests.

Decision: SQLite at data/radar/radar.db, path from RADAR_DB. Schema changes only through radar/migrations/*.sql, applied once each in filename order and recorded in schema_migrations(version, applied_at). SQL is written to stay portable to Postgres where practical. JSON columns are TEXT.

Consequences: no server to run, tests use an in-memory migrated database, and a later Postgres move is a migration exercise rather than a rewrite. Cost: no concurrent writer scaling beyond what SQLite WAL allows; that is acceptable for a single-operator system.

## ADR-2: In-repo independent package, no imports from existing services

Context: the repo already has services/, mlops/ and web/ for Job Radar, with a broad MLOps tree and services tests that only pass when run per-service (see AUDIT.md 1.1). Radar must not inherit that coupling.

Decision: Radar lives at radar/ plus radar/web/, imports only stdlib plus fastapi, pydantic, httpx, uvicorn, pytest, cryptography, pypdf and python-multipart. Playwright is an optional import only, guarded by try/except. It never imports from services/, mlops/ or ops/. Existing code is read for ideas only. Correction in this milestone: cryptography, pypdf and python-multipart were missing from this list.

Consequences: Radar can be tested and run without the old services. Cost: some duplication of ideas such as adapters and normalization, kept deliberately small.

## ADR-3: Static no-build frontend

Context: the UI needs 17 pages (agents, analytics, credentials, gateway, hierarchy, index, login, mlops, opportunities, opportunity detail, policies, profile, proposals, settings, sources, submissions, tasks) without adding a build toolchain. Correction in this milestone: 17 files are present under radar/web/, not 15.

Decision: static files under radar/web/, vanilla ES modules, no build step, served at / by the API. Shared helpers live in radar/web/assets/app.js: api, h, mount, table, badge, fmtDate, toast and poll.

Consequences: no build failures, pages load directly, and the frontend is easy to review. Cost: no component framework; shared behaviour must stay in app.js.

## ADR-4: Stdlib TF-IDF matching

Context: matching must rank opportunities against a verified profile, explain itself, and run offline with no model dependency.

Decision: matching is stdlib TF-IDF text similarity plus explicit component scoring (skills, semantic, experience, budget, deadline, complexity, history) in radar/matching/scorer.py, with weights, explanation lines, confidence and hard_fail reasons.

Consequences: scores are reproducible and explainable, and tests need no model. Cost: semantic quality is limited to token overlap; that limit is stated in the score, not hidden.

## ADR-5: Own runtime instead of an external agent framework

Context: Radar needs dynamic spawn, delegate, defer, checkpoint, leases and parent-child tasks, with no fixed roster or cap.

Decision: own runtime on SQLite in radar/agents/, with task and agent stores, claim_task leases, checkpoints, messages, artifacts and claim_path. Concurrency comes only from RADAR_WORKERS, default os.cpu_count().

Consequences: full control of persistence, pausing and recovery, and no framework upgrade risk. Cost: the runtime must be tested as thoroughly as a dependency would be.

## ADR-6: Mock provider for offline tests

Context: every model call goes through the gateway, and tests must run offline without cost or network.

Decision: gateway provider model or mock, selected by LLM_PROVIDER. mock.MockProvider.register(prompt_id, response) gives deterministic offline responses. Every model call goes through get_gateway() and is traced. LLM fallback is off by default.

Consequences: tests are fast, deterministic and free. Cost: mock responses prove wiring, not model quality; live behaviour is verified separately.

## ADR-7: Idempotency key on every submission

Context: submissions retry after failures, and a duplicate run must never create a second real submission for the same proposal.

Decision: every submission carries an idempotency key, unique in the database. Adapters and the submission store treat a repeated key as the same submission, not a new one.

Consequences: safe retries and safe re-runs of the acquire workflow. Cost: callers must supply a stable key per proposal and target, and key generation must be deterministic.

## ADR-8: Defer protocol for delegation

Context: a skill that spawns child tasks must wait for their outputs without holding a thread or losing its place if the process restarts.

Decision: a skill spawns children and returns `ctx.defer(ids)`; the runtime records the waits in task_deps via `store.add_dependency`, blocks the task with `store.block_task`, and re-runs it once the children are terminal, reading their outputs from `ctx.results` (done output, or status plus error for a failed or cancelled child). State survives restarts through checkpoints (`store.save_checkpoint` / `load_checkpoint`).

Consequences: no long-lived threads per parent, and a deferred parent resumes after a restart. Cost: a deferred skill runs again from the start, so it must re-read `ctx.results` and be safe to re-run.

## ADR-9: Ready rules

Context: the runtime must decide when a pending task may run, and a failed dependency must neither stall its parent forever nor silently run a task whose input will never arrive.

Decision: a task that never ran (attempts 0) is ready only when every dependency is done; a task that already ran (a deferred parent, attempts >= 1) becomes ready once every dependency is terminal (done, failed or cancelled), so it can report failed children; a never-run task whose dependency failed or was cancelled is failed with "dependency <id> <status>" (`Runtime._fail_orphans`).

Consequences: a failed child does not stall its parent, and a never-run task fails fast instead of waiting on a dead dependency. Cost: deferred parents must handle failed or cancelled children in `ctx.results` instead of assuming success.

## ADR-10: Proposal claims must cite a verified fact id

Context: proposal drafts are model output, and only verified profile facts may be presented as claims about the applicant.

Decision: `radar/proposals/engine.py` `check_claims` splits each claim by whether its `fact_id` is in the verified facts; supported claims are rendered in the body by `_render_body`, and claims without a verified fact id are stored as `unsupported` on the proposal version and kept out of the body.

Consequences: an unsupported claim cannot reach a submitted proposal through the body. Limit: free-text sections (intro, approach, deliverables, timeline, risks, questions) are not yet checked sentence by sentence, so a claim embedded in prose is not caught.

## ADR-11: No caps in code on agents, depth or subtasks

Context: the agent system must grow with the workload without a code change for each new agent, level or fan-out.

Decision: no hard-coded caps on agent count, depth, roster or subtask count anywhere in `radar/`; concurrency comes only from `radar.config.load_settings().workers` (RADAR_WORKERS), as stated in the runtime module docstring and used by `Runtime.__init__`.

Consequences: scaling is a configuration change, not a code change. Cost: the operator must size workers for the machine; nothing in code stops a large fan-out from being requested.

## ADR-12: Central credential store, Fernet-encrypted at rest

Context: submission adapters and discovery need stored logins, cookies and tokens, and those secrets must not leak through the API, logs or files.

Decision: credentials live in one store (radar/credentials/store.py, migration 0013), encrypted with Fernet (radar/credentials/vault.py). The key comes from RADAR_VAULT_KEY, else RADAR_VAULT_KEY_FILE, else vault.key beside radar.db; on bourbon the key file is .env.vault, outside the data volume, never overwritten. The API never returns secrets, only a fingerprint and has_secret, and every use is audited. Kinds are storage_state, cookies, password, smtp and api_token.

Consequences: one place holds secrets, rotation is a key-file change, and the API cannot disclose a secret by accident. Cost: losing the key file makes stored credentials unreadable; verification of stored credentials is per kind, and password credentials have no safe automatic check.

## ADR-13: CV profile variants as imported facts

Context: one CV does not fit every role, so Radar needs per-role variants derived from the owner's real CV files, with no invented terms.

Decision: CVs are imported by radar/profile/cv_import.py (migration 0014), text or OCR, into profile variants with parsed facts (skills, contact, headline). The variants API (radar/profile/variants_api.py) offers list, get with facts, import, delete and best-for-opportunity. List responses omit cv_text, and facts carry no email leak. Fit is scored against the variant facts only.

Consequences: each variant is traceable to a real import, and matching uses only what the CV actually says. Cost: OCR text can miss terms, so a fit score can understate a match, as in the verified DevOps import where kubernetes/aws did not occur in the OCR text.

## ADR-14: No replay of anti-bot clearance, no impersonating user agents

Context: sites protect themselves with bot checks, and replaying a clearance cookie or faking a browser would bypass that protection.

Decision: Cloudflare bot-check cookies (cf_clearance, __cf_bm, and similar) are dropped on capture and on replay. Radar meets challenges itself and pauses for the owner (spec section 8). Radar does not use a browser user agent to impersonate a person. Sources that cannot be read this way are excluded: TopCV, behind a Cloudflare challenge, and TopDev, which resets Radar's client connections.

Consequences: a stored session that depends on a clearance cookie stops working instead of silently bypassing a check, and the owner is asked to complete a challenge. Cost: some sources are unusable, and capture must be repeated after a challenge.

## ADR-15: Submission adapters are policy-gated with dry-run preview

Context: adapters fill real application forms, so a mistake could send an application the owner did not approve.

Decision: submission adapters (ATS forms as ats_form, ITviec session, email, playwright, mock portal) run only when policy allows the action and real submissions are enabled. Each adapter supports a dry-run preview that inspects fields and returns unanswered required questions as a challenge instead of submitting. No adapter solves CAPTCHA or MFA, clicks a final Submit/Apply button in a dry run, or sends email outside a dry run without approval. Correction in this milestone: radar/submissions/itviec_adapter.py exists, so the ITviec session adapter is present, not still in progress; its behaviour was not verified by a test run in this milestone (testing paused).

Consequences: the owner sees what would be sent before anything is sent, and a dry run cannot submit by accident. Cost: an application that needs answers or a challenge stops at review until the owner provides them.

## ADR-16: Native client, server remains the authority

Context: a native client is being built for Project Radar alongside the existing server and static frontend.

Decision: the native client is a presentation client only. The server remains the authority for state, policy, approvals, submissions, and accounting; the client renders server payloads and sends requests, and does not invent endpoints, sample jobs, or local decisions. Work is done in the main checkout; no git worktree is created for this work. Design source is only design/penpot/radar in the local tree.

Consequences: client and server stay consistent because the server decides; worktree drift is avoided; design stays reproducible from the local tree. Bourbon Penpot is not a dependency and is not opened, fetched, or cited.

## Open item: native ABI for the Rust app

Status: open, undecided. This is not an approved decision.

Context: a versioned native C ABI has been requested for the Rust app to reach the existing separate server process.

Current state: clients/radar-abi is an app-side adapter over radar-client, which does blocking HTTP to the already-running server. It is not a server-side ABI, implements no server, route, storage, or database access, and returns no token.

Unresolved: the authenticated process boundary, including how the app and the separate server process connect and authenticate while preserving server-owned data and offline behaviour, with no app-side backend or shared database. No design is approved here.
