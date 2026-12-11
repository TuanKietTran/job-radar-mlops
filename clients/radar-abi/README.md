# radar-abi

Versioned native C ABI for Project Radar, app side only.

## What this is, and what it is not

This crate exposes a small, versioned C ABI (ABI version 1) for four areas only:
health, session, agents, and tasks. It is an app-side adapter over the
existing `radar-client` Rust client. Every call below goes through
`radar-client`, which does blocking HTTP to the already-running Project
Radar server (GET /api/health, GET /api/auth/session, GET /api/agents,
GET /api/tasks, and the matching item and agent lifecycle paths).

This is NOT a server-side ABI. It does not access any database, it does
not implement another backend, it does not add any server, route, or
storage, and it does not speak any server protocol other than the
existing `radar-client` HTTP transport. If the server is not running,
these calls fail with a classified code (see below): a refused or
unreachable server is 5 (offline), a timeout is 6.

## Scope limits

- Health, session, agents, tasks only. No opportunities, proposals,
  workflows, matches, submissions, or any other area.
- No submission execute, preview, or any submission call at all.
- No token is ever returned to a caller and no token appears in any
  output, error, or log. Login returns only the expiry string; the
  token is held inside `radar-client` and persisted by it to the OS
  keyring, exactly as `RadarClient::login_token` already does.
- No password is stored or logged. The password is passed only to
  `login_token` for that one call.
- No user-facing server fields are added: JSON results are the server
  JSON (health is re-serialised from its typed fields) passed through
  unchanged, with no extra server fields invented here.
- Agent calls are list, get, tree, pause, resume, cancel only. No
  create and no spawn. Task calls are list and get only.

## Versioning

- `radar_abi_version()` returns 1. `radar_abi_version_string()`
  returns the crate version string.
- Additive functions may be added without bumping the ABI version.
  Changing a signature, a struct layout, or the meaning of a return
  code requires a new ABI version.

## Ownership and errors

- Handles: `radar_client_new`, `radar_client_new_with_token`, and
  `radar_client_from_keyring` return a handle, or NULL on error.
  Free it with `radar_client_free`. NULL is safe to free.
- JSON and expiry strings are heap-allocated by this crate. Free
  each one exactly once with `radar_string_free`. NULL is safe.
- Return codes: 0 ok, 1 NULL pointer argument, 2 invalid UTF-8,
  3 client or transport error, 4 invalid (empty) argument,
  5 offline (connect failure, server not running or unreachable),
  6 timeout, 7 unauthorized (401), 8 forbidden (403),
  9 not found (404), 10 server error (5xx), 11 keyring error.
  Every call returns its code directly; `radar_last_error_code()`
  returns the same code for the last call on that thread, including
  the NULL-returning constructors. On any non-zero return,
  `radar_last_error()` gives a short message for that thread; it
  never contains a token or a password.
- All pointers are NULL-checked. Empty base URLs, tokens, passwords,
  and ids are rejected. Base URL rules are those of `radar-client`:
  absolute http(s), no credentials, no query or fragment, plain http
  only for 127.0.0.1 or ::1.

## Build and test

Run from this directory: cargo test, then cargo build. The library
builds as cdylib and rlib. The C header is include/radar_abi.h.
