# Project Radar - Client Capability Map

Scope: server of record is this checkout, branch project-radar-initial-release. Source under radar/, excluding radar/build/. Live checks against the demo server started for this map only. Never invent an endpoint: every route below is from a router prefix plus a route decorator in source, cross-checked against /openapi.json.

## Method and live verification

- Server started loopback only, per brief, because GET http://127.0.0.1:8814/api/health first failed with curl exit 7 (connection refused).
- Demo command used: RADAR_DB=/home/shin/.local/share/project-radar/local-demo-20261209-0825.db RADAR_AUTH=off RADAR_FIXTURE_MODE=true LLM_PROVIDER=mock LLM_ALLOW_FALLBACK=false .venv/bin/python -m radar serve --host 127.0.0.1 --port 8814
- GET /api/health returned 200: status ok, version 0.1.0, db ok, routers_loaded system, overview, analytics, mlops, opportunities, sources, profile, profile_variants, credentials, matches, agents, tasks, gateway, proposals, submissions, approvals, challenges, policy, workflows, autopilot. routers_missing empty.
- GET /openapi.json present; its path list matches the route table below.
- Live GET status checked for 25 routes, all 200: /api/health, /api/overview, /api/opportunities, /api/sources, /api/profile, /api/profile/variants, /api/matches, /api/proposals, /api/submissions, /api/approvals, /api/challenges, /api/agents, /api/tasks, /api/workflows, /api/autopilot/plan, /api/autopilot/runs, /api/policy, /api/credentials, /api/gateway/config, /api/gateway/routes, /api/analytics, /api/mlops, /api/notifications, /api/audit, /api/metrics.
- Mutating routes (POST, PUT, PATCH, DELETE) were NOT live-tested, to avoid side effects and real submissions. Their classification rests on source only. No tokens are printed in this file. Secrets redacted: none were observed.
- Auth mode note: this verification ran with RADAR_AUTH=off. That is local demo only and is NOT the production auth mode. With auth enabled, radar/api/app.py requires auth for every /api/ path except the public set in radar/auth.py: /api/health, /api/auth/login, /api/auth/logout, /api/auth/session, /api/auth/token. CORS defaults in radar/api/app.py allow tauri://localhost, http://tauri.localhost and https://tauri.localhost, allow_credentials False, allow_headers Authorization and Content-Type.

## Summary

- IMPLEMENTED AND AVAILABLE: auth, health, overview, opportunities, sources, profile and variants, matches, proposals, submissions, approvals, challenges, agents, tasks, workflows, policy, credentials, gateway, analytics, notifications.
- PARTIALLY IMPLEMENTED: autopilot, mlops.
- NOT IMPLEMENTED: realtime.
- IMPLEMENTED BUT NOT EXPOSED: none found for the areas below; the model-proxy SSE parser is internal code, not a client route (see realtime).
- UNKNOWN: none of the listed areas; every area was found in source or OpenAPI.

## Auth - IMPLEMENTED AND AVAILABLE

- File: radar/auth.py, prefix /api/auth. App assembly: radar/api/app.py.
- POST /api/auth/login - body {password}, sets an httponly cookie on success (radar/auth.py:177). Returns 401 on invalid credentials, 503 when auth is not configured. With RADAR_AUTH=off it returns authenticated True without a password.
- POST /api/auth/token - body {password}, returns a bearer token with expires_at (radar/auth.py:198). Returns 401 on invalid credentials, 503 when auth is not configured. With RADAR_AUTH=off it still issues a token only if create_api_token succeeds; otherwise 503.
- GET /api/auth/session - returns authenticated, auth_enabled and configured (radar/auth.py:226).
- POST /api/auth/logout - clears the session cookie (radar/auth.py:221).
- No token list, token revoke, password change, or user-management route was found in radar/auth.py or /openapi.json.

## Health - IMPLEMENTED AND AVAILABLE

- File: radar/api/system.py, prefix /api.
- GET /api/health - 200 live. Reports status, version, db state, routers_loaded and routers_missing.
- GET /api/metrics - 200 live. Prometheus text (PlainTextResponse) in radar/api/system.py:74.
- GET /api/audit - 200 live. Lists audit_log rows, limit query, radar/api/system.py:135.

## Overview - IMPLEMENTED AND AVAILABLE

- File: radar/api/overview.py, prefix /api.
- GET /api/overview - 200 live, radar/api/overview.py:37.

## Opportunities - IMPLEMENTED AND AVAILABLE

- File: radar/opportunities/api.py, prefix /api/opportunities.
- GET /api/opportunities - 200 live, radar/opportunities/api.py:25.
- GET /api/opportunities/{opp_id} - radar/opportunities/api.py:58.
- POST /api/opportunities/{opp_id}/status - radar/opportunities/api.py:66.
- POST /api/opportunities/import - radar/opportunities/api.py:75.

## Sources - IMPLEMENTED AND AVAILABLE

- File: radar/connectors/api.py, prefix /api/sources.
- GET /api/sources/kinds - radar/connectors/api.py:32.
- GET /api/sources - 200 live, radar/connectors/api.py:47.
- POST /api/sources - 201, radar/connectors/api.py:52.
- GET /api/sources/{source_id} - radar/connectors/api.py:57.
- PATCH /api/sources/{source_id} - radar/connectors/api.py:65.
- DELETE /api/sources/{source_id} - radar/connectors/api.py:74.
- POST /api/sources/{source_id}/run - radar/connectors/api.py:83.

## Profile and variants - IMPLEMENTED AND AVAILABLE

- Profile file: radar/profile/api.py, prefix /api/profile.
- GET /api/profile - 200 live, radar/profile/api.py:25.
- PUT /api/profile - radar/profile/api.py:30.
- GET /api/profile/portfolio - radar/profile/api.py:38.
- POST /api/profile/portfolio - 201, radar/profile/api.py:43.
- PATCH /api/profile/portfolio/{item_id} - radar/profile/api.py:51.
- POST /api/profile/import-github - radar/profile/api.py:61.
- GET /api/profile/facts - radar/profile/api.py:73.
- POST /api/profile/import - radar/profile/api.py:78.
- Variants file: radar/profile/variants_api.py, prefix /api/profile/variants.
- GET /api/profile/variants - 200 live, radar/profile/variants_api.py:42.
- POST /api/profile/variants/import - 201, radar/profile/variants_api.py:48.
- GET /api/profile/variants/best/{opportunity_id} - radar/profile/variants_api.py:74.
- GET /api/profile/variants/{variant_id} - radar/profile/variants_api.py:88.
- DELETE /api/profile/variants/{variant_id} - 204, radar/profile/variants_api.py:98.

## Matches - IMPLEMENTED AND AVAILABLE

- File: radar/matching/api.py, prefix /api/matches.
- GET /api/matches - 200 live, radar/matching/api.py:19.
- POST /api/matches/rank - radar/matching/api.py:24.
- GET /api/matches/{opp_id} - radar/matching/api.py:29.

## Proposals - IMPLEMENTED AND AVAILABLE

- File: radar/proposals/api.py, prefix /api/proposals.
- GET /api/proposals - 200 live, radar/proposals/api.py:25.
- POST /api/proposals - 201, radar/proposals/api.py:30.
- POST /api/proposals/research/{opportunity_id} - radar/proposals/api.py:47.
- GET /api/proposals/{proposal_id} - radar/proposals/api.py:60.
- GET /api/proposals/{proposal_id}/versions/{n} - radar/proposals/api.py:66.
- POST /api/proposals/{proposal_id}/versions - 201, radar/proposals/api.py:74.
- POST /api/proposals/{proposal_id}/revise - radar/proposals/api.py:95.
- POST /api/proposals/{proposal_id}/status - radar/proposals/api.py:112.

## Submissions - IMPLEMENTED AND AVAILABLE

- File: radar/submissions/api.py, prefix /api/submissions.
- GET /api/submissions - 200 live, radar/submissions/api.py:64.
- POST /api/submissions - 201, radar/submissions/api.py:75.
- GET /api/submissions/{submission_id} - radar/submissions/api.py:83.
- POST /api/submissions/{submission_id}/execute - radar/submissions/api.py:91.
- POST /api/submissions/{submission_id}/outcome - radar/submissions/api.py:99.
- POST /api/submissions/{submission_id}/reconcile - radar/submissions/api.py:107.
- POST /api/submissions/{submission_id}/cancel - radar/submissions/api.py:115.
- POST /api/submissions/{submission_id}/preview - radar/submissions/api.py:185.
- GET /api/submissions/{submission_id}/screenshot - radar/submissions/api.py:193.

## Approvals - IMPLEMENTED AND AVAILABLE

- File: radar/submissions/api.py, approvals_router prefix /api/approvals.
- GET /api/approvals - 200 live, radar/submissions/api.py:123.
- GET /api/approvals/{approval_id} - radar/submissions/api.py:134.
- POST /api/approvals/{approval_id}/approve - radar/submissions/api.py:142.
- POST /api/approvals/{approval_id}/reject - radar/submissions/api.py:150.

## Challenges - IMPLEMENTED AND AVAILABLE

- File: radar/submissions/api.py, challenges_router prefix /api/challenges.
- GET /api/challenges - 200 live, radar/submissions/api.py:158.
- GET /api/challenges/{challenge_id} - radar/submissions/api.py:169.
- POST /api/challenges/{challenge_id}/resolve - radar/submissions/api.py:177.

## Agents - IMPLEMENTED AND AVAILABLE

- File: radar/agents/api.py, prefix /api/agents.
- GET /api/agents - 200 live, radar/agents/api.py:64.
- POST /api/agents - 201, radar/agents/api.py:67.
- GET /api/agents/tree - radar/agents/api.py:70.
- GET /api/agents/usage - radar/agents/api.py:73.
- GET /api/agents/runtime - radar/agents/api.py:76.
- GET /api/agents/tools - radar/agents/api.py:84.
- PATCH /api/agents/{agent_id} - radar/agents/api.py:89.
- POST /api/agents/runtime/tick - radar/agents/api.py:108.
- GET /api/agents/{agent_id} - radar/agents/api.py:115.
- POST /api/agents/{agent_id}/pause - radar/agents/api.py:121.
- POST /api/agents/{agent_id}/resume - radar/agents/api.py:127.
- POST /api/agents/{agent_id}/cancel - radar/agents/api.py:133.
- POST /api/agents/{agent_id}/spawn - 201, radar/agents/api.py:139.
- GET /api/agents/{agent_id}/messages - radar/agents/api.py:146. Polling only; see realtime.

## Tasks - IMPLEMENTED AND AVAILABLE

- File: radar/agents/api.py, tasks_router prefix /api/tasks.
- GET /api/tasks - 200 live, radar/agents/api.py:151.
- POST /api/tasks - 201, radar/agents/api.py:157.
- GET /api/tasks/graph - radar/agents/api.py:160.
- POST /api/tasks/run - 201, radar/agents/api.py:189.
- GET /api/tasks/{task_id} - radar/agents/api.py:193.
- POST /api/tasks/{task_id}/resume - radar/agents/api.py:209.
- POST /api/tasks/{task_id}/tools/{call_id}/reconcile - radar/agents/api.py:220.
- POST /api/tasks/{task_id}/delegate - 201, radar/agents/api.py:235.
- POST /api/tasks/{task_id}/cancel - radar/agents/api.py:241.

## Workflows - IMPLEMENTED AND AVAILABLE

- File: radar/workflows/api.py, prefix /api/workflows.
- POST /api/workflows - 201, radar/workflows/api.py:34.
- GET /api/workflows - 200 live, radar/workflows/api.py:43.
- GET /api/workflows/{workflow_id} - radar/workflows/api.py:54.
- POST /api/workflows/{workflow_id}/run - radar/workflows/api.py:59.
- POST /api/workflows/{workflow_id}/pause - radar/workflows/api.py:68.
- POST /api/workflows/{workflow_id}/resume - radar/workflows/api.py:76.
- POST /api/workflows/{workflow_id}/cancel - radar/workflows/api.py:86.

## Autopilot - PARTIALLY IMPLEMENTED

- File: radar/workflows/plan_api.py, prefix /api/autopilot.
- GET /api/autopilot/plan - 200 live, radar/workflows/plan_api.py:70. Returns plan items with eligibility, route and CV, plus counts.
- GET /api/autopilot/runs - 200 live, radar/workflows/plan_api.py:88. Returns past runs read from audit_log rows with action autopilot.run.
- No POST, PUT, PATCH or DELETE route under /api/autopilot exists in source or /openapi.json. A client can read the plan and run history, but cannot start, stop, pause or configure an autopilot run through the API.

## Policy - IMPLEMENTED AND AVAILABLE

- File: radar/policy/api.py, prefix /api/policy.
- GET /api/policy and GET /api/policy/ - 200 live, radar/policy/api.py:22-23.
- PUT /api/policy and PUT /api/policy/ - radar/policy/api.py:28-29.
- POST /api/policy/mode - radar/policy/api.py:34.
- POST /api/policy/pause - radar/policy/api.py:42.
- POST /api/policy/resume - radar/policy/api.py:47.
- POST /api/policy/decide - radar/policy/api.py:52.

## Credentials - IMPLEMENTED AND AVAILABLE

- File: radar/credentials/api.py, prefix /api/credentials.
- GET /api/credentials - 200 live, radar/credentials/api.py:20.
- GET /api/credentials/platforms - radar/credentials/api.py:25.
- POST /api/credentials - 201, radar/credentials/api.py:30.
- PATCH /api/credentials/{cred_id} - radar/credentials/api.py:50.
- DELETE /api/credentials/{cred_id} - 204, radar/credentials/api.py:60.
- POST /api/credentials/{cred_id}/verify - radar/credentials/api.py:67.

## Gateway - IMPLEMENTED AND AVAILABLE

- File: radar/gateway/api.py, prefix /api/gateway.
- GET /api/gateway/config - 200 live, radar/gateway/api.py:44.
- GET /api/gateway/routes - 200 live, radar/gateway/api.py:57.
- PUT /api/gateway/routes - radar/gateway/api.py:69.
- GET /api/gateway/traces - radar/gateway/api.py:79.
- GET /api/gateway/traces/{trace_id} - radar/gateway/api.py:84.
- POST /api/gateway/test - radar/gateway/api.py:92.
- The gateway here is LLM/model routing configuration and traces, not a client event gateway. No route under /api/gateway exposes a live model stream to a client.

## Analytics - IMPLEMENTED AND AVAILABLE

- File: radar/api/analytics.py, prefix /api.
- GET /api/analytics - 200 live, radar/api/analytics.py:48.
- GET /api/analytics/agents - radar/api/analytics.py:159.

## MLOps - PARTIALLY IMPLEMENTED

- File: radar/api/mlops.py, prefix /api.
- GET /api/mlops - 200 live, radar/api/mlops.py:14. This is the only /api/mlops route in source or /openapi.json.
- A client can read the single mlops summary, but cannot honestly implement model, experiment, run, metric-detail or deployment views from the API; no such routes exist.

## Notifications - IMPLEMENTED AND AVAILABLE

- File: radar/api/system.py, prefix /api. Store in radar/notify.py.
- GET /api/notifications - 200 live, with unread_only query, radar/api/system.py:115.
- POST /api/notifications - 201, radar/api/system.py:120.
- POST /api/notifications/{notif_id}/read - radar/api/system.py:127.
- No DELETE route, no push subscription route, and no separate unread-count route was found. Delivery to a native client is polling only.

## Realtime - NOT IMPLEMENTED

- No websocket route, no SSE route, no /ws path, and no StreamingResponse app route was found in radar/ (excluding radar/build and tests) or in /openapi.json.
- The only SSE code found is radar/gateway/modelproxy/stream.py: an internal SseParser used by the model-proxy client to read a model provider stream, with chunk kinds progress, reply, cancel and other. It is not mounted as a FastAPI route and does not expose app state to clients.
- A native client therefore has no server-push channel for opportunities, matches, tasks, agents, submissions or notifications. The honest implementation is polling the GET routes above, including GET /api/agents/{agent_id}/messages, GET /api/notifications and GET /api/audit.

## Gaps a native client cannot honestly implement

- Realtime app state: no websocket or SSE endpoint, so no live updates, no push notifications, and no live agent or task stream. Polling is the only option, with its latency and staleness.
- Autopilot control: no endpoint to start, stop, pause, resume or configure an autopilot run. The client can show the plan and past runs, but cannot run autopilot.
- MLOps detail: only GET /api/mlops exists, so model, experiment, run-detail and deployment screens have no API backing.
- Token lifecycle: POST /api/auth/token issues a bearer token, but there is no list or revoke endpoint, and POST /api/auth/logout only clears the session cookie. A client cannot show or revoke issued tokens.
- Notification management: no delete and no push subscription, so a client cannot clean up notifications or receive them without polling.
- Production auth is unverified in this map: all live checks ran with RADAR_AUTH=off. With auth on, the password-hash configuration, 401 behaviour on non-public /api/ paths, and cookie versus bearer handling still need a production-mode check. Do not ship a client that assumes the demo auth behaviour.
- Mutating endpoints are source-verified only, not live-tested here; other mutation verification is unperformed. POST /api/submissions/{submission_id}/execute must not be called, and real submissions remain off (RADAR_ALLOW_REAL_SUBMISSIONS defaults to False).

## Payload shapes

Live GETs on http://127.0.0.1:8814, recorded 2026-12-09, all 200. Only status and top-level JSON keys are recorded; no values, tokens, or secret values are recorded. For arrays, length is the live count and first-item keys are the keys of the first element.

- GET /api/health - 200 - object keys: db, db_ok, routers_loaded, routers_missing, status, version
- GET /api/overview - 200 - object keys: counts, open_challenges, opportunities, pending_approvals, policy_mode, running_agents
- GET /api/opportunities - 200 - object keys: items, total
- GET /api/agents - 200 - array, length 7 - first-item keys: created_at, id, meta, model, parent_id, role, skills, status, updated_at
- GET /api/agents/tree - 200 - array, length 1 - first-item keys: children, created_at, id, meta, model, parent_id, role, skills, status, tasks, updated_at
- GET /api/tasks - 200 - array, length 7 - first-item keys: agent_id, attempts, created_at, error, finished_at, id, input, lease_until, output, parent_task_id, priority, skill, started_at, status, title, worker_id, workflow_id
- GET /api/workflows - 200 - array, length 1 - first-item keys: created_at, due_at, error, id, input, kind, lease_until, state, status, steps, updated_at, worker_id
- GET /api/proposals - 200 - object keys: items
- GET /api/profile - 200 - object keys: availability_hours_per_week, example, excluded_categories, experience, github, headline, id, links, locations, name, preferred_categories, preferred_technologies, rate_currency, rate_min, skills, summary, updated_at
- GET /api/notifications - 200 - array, length 0 - no items, so no first-item keys were observable live
- GET /api/matches - 200 - array, length 4 - first-item keys: opportunity_id, result, score, scored_at
- GET /api/sources - 200 - array, length 2 - first-item keys: config, created_at, enabled, id, items_seen, kind, last_created, last_duplicate, last_error, last_robots_status, last_run_at, last_status, name, schedule_minutes
- GET /api/submissions - 200 - array, length 0 - no items, so no first-item keys were observable live
- GET /api/approvals - 200 - array, length 0 - no items, so no first-item keys were observable live
- GET /api/challenges - 200 - array, length 0 - no items, so no first-item keys were observable live
- GET /api/gateway/config - 200 - object keys: allow_fallback, api_key_set, base_url, config_source, model, provider, streaming, structured_validation, timeout_seconds, token_usage, transport - api_key_set is a boolean flag only; no key value was recorded
## Write bodies

### Agents
- POST /api/agents: role, skills, model, parent_id, meta
- PATCH /api/agents/{agent_id}: skills, model, meta
- POST /api/agents/{agent_id}/spawn: role, skills, model, meta
- POST /api/agents/runtime/tick: rounds
- POST /api/tasks: title, skill, input, parent_task_id, agent_id, depends_on, workflow_id, priority
- POST /api/tasks/run: title, skill, input, role, model, priority, meta
- POST /api/tasks/{task_id}/delegate: title, skill, input, agent_id, depends_on
- POST /api/tasks/{task_id}/tools/{call_id}/reconcile: result, succeeded

### Profile
- PUT /api/profile: skills, experience, links, preferred_categories, preferred_technologies, excluded_categories, locations, availability_hours_per_week, rate_min
- POST /api/profile/portfolio: title, technologies
- PATCH /api/profile/portfolio/{item_id}: verified
- POST /api/profile/import-github: username
- POST /api/profile/import: path, data

## Platform coverage

- itviec: connector (radar/connectors/adapters/itviec.py, kind itviec) and submission adapter (radar/submissions/itviec_adapter.py, ItviecAdapter).
- topdev: connector only (radar/connectors/adapters/topdev.py, kind topdev); no submission adapter.
- jobsgo: connector only (radar/connectors/adapters/jobsgo.py, kind jobsgo); no submission adapter.
- vietnamworks: NOT IMPLEMENTED as connector or submission adapter; no radar/connectors/adapters/vietnamworks.py; only credential hosts, verify, eligibility and proposals source list mention it.
- linkedin: NOT IMPLEMENTED as connector or submission adapter; only a credential host entry and a linkedin URL field in ats_adapter.py and email_adapter.py.
- facebook: NOT IMPLEMENTED as connector or submission adapter; no adapter file or reference in radar connectors or submissions.
- Meta Threads: NOT IMPLEMENTED as connector or submission adapter; no adapter file or reference in radar connectors or submissions.
- HN threads are not Meta Threads: hn_freelance (radar/connectors/adapters/hn_freelance.py, kind hn_freelance) reads Hacker News monthly threads from news.ycombinator.com via Algolia, read-only, no posting.
- Ruxt: only radar/profile/ruxt_pull.py, which pulls owner CVs from a Ruxt cloud export (ruxt.cloud-export/1); not a client dependency.
- Real execute stays gated and is not 30 successes: RADAR_ALLOW_REAL_SUBMISSIONS defaults to False in radar/config.py and is checked in radar/submissions/service.py, ats_adapter.py, email_adapter.py and playwright_adapter.py; no source evidence of 30 successful real submissions.
