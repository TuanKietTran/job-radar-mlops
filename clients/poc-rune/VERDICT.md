# Rune PoC — Verdict

Date: 2026-12-09
Scope: `clients/poc-rune/` only (`Cargo.toml`, `src/main.rs`).
No tests were run for this verdict.

Amendment 2026-12-09 06:12 UTC: after the headless evidence below was recorded, the shell worker changed this PoC to fetch through `radar-client` (see `Code change after the headless evidence`). The change was preserved, not reverted. The headless evidence below belongs to the earlier code only; it does not prove the current build at runtime.

Amendment 2026-12-09 07:03 UTC: the current radar-client code was re-run headlessly (see Headless evidence on the current radar-client code). The split is closed: runtime evidence now exists for the current code. The earlier-code sections below are retained as history.

## Pinned revision

- Rune: `git = "https://github.com/anomalyco/rune"`, `rev = "3c2b1047f5585b0d93c00d0d59e32ab7fa55f115"`
- Same rev is pinned in `Cargo.toml` `[patch.crates-io]` for: `winit`, `sctk-adwaita`, `parley_engine`, `wgpu-hal`, `naga`, `accesskit_windows`, `accesskit_macos`, `accesskit_atspi_common`, `accesskit_unix`.
- `Cargo.lock`: `rune 0.0.1`, `source = "git+https://github.com/anomalyco/rune?rev=3c2b1047f5585b0d93c00d0d59e32ab7fa55f115#3c2b1047f5585b0d93c00d0d59e32ab7fa55f115"`.
- Other dependencies (current `Cargo.toml`, after the change): `radar-client = { path = "../radar-client" }`, `serde_json 1.0`. No direct `reqwest` dependency remains in `clients/poc-rune/` (grep for `reqwest`/`Duration` in `src/main.rs` and `Cargo.toml` found none; only `RadarClient`/`routes` references). At the time of the headless runs, `Cargo.toml` instead had `reqwest 0.12` (`blocking`, `rustls-tls`, `json`). `Cargo.lock` now also lists `radar-client` and `keyring`.
- PoC crate: `poc-rune 0.1.0`, edition 2021.

## License

- Rune workspace license, per the checked-out source at `~/.cargo/git/checkouts/rune-c9b805e9ed8a3730/3c2b104/Cargo.toml:213`: `license = "MIT"`.
- Rune `LICENSE` file in that checkout begins: `MIT License`, `Copyright (c) 2026 Anomaly`.
- Exception observed in the same checkout: `crates/rune-highlights/Cargo.toml` declares `license = "MIT AND Apache-2.0"`.
- The PoC itself (`clients/poc-rune/Cargo.toml`) declares no `license` field. No license is claimed for `poc-rune` here.

## Exact Linux build

- Host: `Linux rustkammer 7.3.0-11-1-ARCH #1 SMP PREEMPT_DYNAMIC Sun, 06 Dec 2026 11:31:30 +0000 aarch64 GNU/Linux`
- `rustc 1.100.0 (0ef1bc386 2026-11-09)`
- `cargo 1.100.0 (3acc79c0c 2026-11-05)`
- Command: `cd clients/poc-rune && CARGO_BUILD_JOBS=2 cargo check`
- Result: `Finished \`dev\` profile [unoptimized + debuginfo] target(s) in 1m 06s`, no errors reported.
- `cargo run -q` also succeeded for the headless runs below (it built and ran the binary) — that run used the earlier code only. No other build command was run on the earlier code.
- Later check (current code): `cargo check --manifest-path clients/poc-rune/Cargo.toml` finished `dev` profile in 0.17s in this chat (cached; the change-time check in the shell-worker chat finished in 2.34s, adding `keyring v3.6.3` and `radar-client v0.1.0`). Re-checked 2026-12-09 07:03 UTC in 0.88s, no errors. Headless runs on the current code are recorded in the new section below.

## Headless evidence (all `--realtime`, `--at 5`)

Server: default base URL `http://127.0.0.1:8814` (code in `src/main.rs`; `RADAR_URL` overrides it). Live server data, no mock rows. The server reported `version: 0.1.0` via `/api/health`.

### Scenes

- `cargo run -q -- --list-scenes` printed: `agents`, `refused`. The default (initial) screen is Health; it is not a named scene.
- `--help` lists, among others: `--snap OUT.png`, `--scene NAME`, `--list-scenes`, `--at SECONDS`, `--tree OUT.json`, `--tree-at`, `--html`, `--realtime`.

### Health (default size 800.0 x 560.0 per `AppSpec` in `src/main.rs`)

- Command: `cargo run -q -- --realtime --snap /tmp/poc-health.png --tree /tmp/poc-health.json --at 5`
- Output: `rune: 301 frames at 60 fps, gpu init 268.5 ms, first frame 40.52 ms, frame cpu mean 1.443 ms p50 1.349 p95 2.158 max 40.520, 118 instances`; `frame cpu p99 3.219 ms, over budget 0 of 300 frames after the first (16.67 ms a frame at 60 fps)`; `animating frames 0, at-rest frames 300, layout nodes 15, glyphs 114`.
- Files: `/tmp/poc-health.png` 40471 bytes, `/tmp/poc-health.json` 11720 bytes, both 2026-12-09 13:05.
- Tree text (grepped from the JSON, PNG pixels not visually inspected): `Radar PoC`, `status: ok, version: 0.1.0`, `authenticated: true, auth enabled: false`, `tasks: 7`.

### Agents scene

- Command: `cargo run -q -- --realtime --snap /tmp/poc-agents.png --tree /tmp/poc-agents.json --scene agents --at 5`
- Output: `frame cpu p99 4.167 ms, over budget 0 of 300 frames after the first`, `layout nodes 14, glyphs 106`.
- Files: `/tmp/poc-agents.png` 40327 bytes, `/tmp/poc-agents.json` 10827 bytes, both 2026-12-09 13:06.
- Tree text: `agents: 7`, `first: acquire.fanout`.

### Refused scene (base URL `http://127.0.0.1:1`)

- Command: `cargo run -q -- --realtime --snap /tmp/poc-refused.png --tree /tmp/poc-refused.json --scene refused --at 5`
- Output: `frame cpu p99 2.956 ms, over budget 0 of 300 frames after the first`, `layout nodes 14, glyphs 102`.
- Files: `/tmp/poc-refused.png` 39733 bytes, `/tmp/poc-refused.json` 10820 bytes, both 2026-12-09 13:06.
- Tree text: `Error: GET /api/health failed`.

### Small size 480 x 360

- First attempt failed: `--size 480,360` printed `--size is WxH, both above 0: 480,360`, exit code 2, and wrote no PNG/JSON. (The `ls clients/poc-rune/` in that same command also failed because the working directory was already `clients/poc-rune`.)
- Corrected command: `cargo run -q -- --realtime --snap /tmp/poc-small.png --tree /tmp/poc-small.json --size 480x360 --at 5`
- Output: `frame cpu p99 4.357 ms, over budget 0 of 300 frames after the first`, `layout nodes 15, glyphs 114`.
- Files: `/tmp/poc-small.png` 34854 bytes, `/tmp/poc-small.json` 11720 bytes, both 2026-12-09 13:06.
- Tree text: `status: ok, version: 0.1.0`.

## Code change after the headless evidence

- What changed (observed in the current files): `Cargo.toml` drops direct `reqwest` for `radar-client = { path = "../radar-client" }`; `src/main.rs` `fetch_all` now does `RadarClient::new(base.trim())`, then `client.get_json(routes::HEALTH)`, `client.session()`, `client.list_agents()`, `client.list_tasks()`, mapping errors to `GET <route>: <error>` strings. Current `Payload` format strings: `status: {}, version: {}`, `authenticated: {}, auth enabled: {}`, `agents: {}, first: {}`, `tasks: {}`.
- What did not change in this directory: the Rune pinned rev, the scenes, the view, and the earlier sections of this file (except the dependency/build notes above).
- Superseded 2026-12-09 07:03 UTC: the current radar-client code has now been run headlessly (see Headless evidence on the current radar-client code). The earlier runs above remain evidence for the earlier code only; runtime evidence for the current code is in the new section, with matching live data (7 tasks, 7 agents, first acquire.fanout) and the refused error text differing as noted there.

## Headless evidence on the current radar-client code (2026-12-09 07:03 UTC, all --realtime, --at 5)

Server: default base URL http://127.0.0.1:8814, live server data, no mock rows. All four runs exit 0, 301 frames at 60 fps each. Commands were `cargo run -q --` from `clients/poc-rune` with `CARGO_BUILD_JOBS=2`.

### Health (current code, default 800 x 560)

- Command: `--realtime --snap /tmp/poc-r2-health.png --tree /tmp/poc-r2-health.json --at 5`
- Output: `rune: 301 frames at 60 fps, gpu init 259.9 ms, first frame 28.14 ms, frame cpu mean 1.059 ms p50 1.024 p95 1.597 max 28.138, 118 instances`; `frame cpu p99 3.366 ms, over budget 0 of 300 frames after the first`; `animating frames 0, at-rest frames 300, layout nodes 15, glyphs 114`.
- Files: `/tmp/poc-r2-health.png` 40471 bytes, `/tmp/poc-r2-health.json` 11720 bytes, both 2026-12-09 14:02.
- Tree text: `status: ok, version: 0.1.0`, `authenticated: true, auth enabled: false`, `tasks: 7`.

### Agents scene (current code)

- Command: `--realtime --snap /tmp/poc-r2-agents.png --tree /tmp/poc-r2-agents.json --scene agents --at 5`
- Output: `gpu init 205.0 ms, first frame 25.68 ms, frame cpu mean 0.991 ms p50 0.961 p95 1.306 max 25.682, 110 instances`; `frame cpu p99 2.175 ms, over budget 0 of 300 frames after the first`; `layout nodes 14, glyphs 106`.
- Files: `/tmp/poc-r2-agents.png` 40327 bytes, `/tmp/poc-r2-agents.json` 10827 bytes, both 2026-12-09 14:02.
- Tree text: `agents: 7`, `first: acquire.fanout`.

### Refused scene (current code, base URL http://127.0.0.1:1)

- Command: `--realtime --snap /tmp/poc-r2-refused.png --tree /tmp/poc-r2-refused.json --scene refused --at 5`
- Output: `gpu init 206.6 ms, first frame 24.27 ms, frame cpu mean 1.451 ms p50 1.174 p95 2.540 max 24.272, 120 instances`; `frame cpu p99 4.082 ms, over budget 0 of 300 frames after the first`; `layout nodes 14, glyphs 116`.
- Files: `/tmp/poc-r2-refused.png` 41971 bytes, `/tmp/poc-r2-refused.json` 10853 bytes, both 2026-12-09 14:02.
- Tree text: `Error: GET /api/health: error sending request`. This differs from the earlier code, which printed `Error: GET /api/health failed`; the difference is the radar-client error formatting, and the visible error is present in both.

### Small size 480 x 360 (current code)

- Command: `--realtime --snap /tmp/poc-r2-small.png --tree /tmp/poc-r2-small.json --size 480x360 --at 5`
- Output: `gpu init 203.1 ms, first frame 25.05 ms, frame cpu mean 1.394 ms p50 1.106 p95 2.545 max 25.045, 118 instances`; `frame cpu p99 3.827 ms, over budget 0 of 300 frames after the first`; `layout nodes 15, glyphs 114`.
- Files: `/tmp/poc-r2-small.png` 34854 bytes, `/tmp/poc-r2-small.json` 11720 bytes, both 2026-12-09 14:03.
- Tree text: `status: ok, version: 0.1.0`, `tasks: 7`.

## Limitations — not verified

- **Login unverified.** `POST /api/auth/login` is not exercised: no password is supplied, and the server reported auth disabled (`auth enabled: false`). The PoC stores no token or password. No login flow, token handling, or auth-enabled server was tested.
- **Interactive keyboard unverified.** No live window run was observed; all runs were headless (`--realtime --snap --tree`). No keyboard input, text editing in the Base URL field, submit, focus navigation, or shortcut was tested. The `text_input`, Refresh button, and nav buttons exist in code only as far as this verdict is concerned.
- **Interactive resize unverified.** No window drag/resize event was tested. Only static headless snaps at the default 800 x 560 and at 480 x 360 were observed. `min_size = Some((480.0, 360.0))` is set in code; live resizing to, from, or between sizes was not tested.
- **No windowed run observed.** No interactive window, mouse click, or visual inspection of the PNG pixels was performed; verification was by grepping the `--tree` JSON text and the rune frame statistics.
- **Server-dependent.** Health/Agents results depend on the live server at `127.0.0.1:8814` at the time of the runs (7 tasks, 7 agents). No other server state, version, or failure mode beyond the refused scene was observed.
- **PoC scope.** Two screens only (Health, Agents). No submissions: `fetch_all` only performs GETs on `/api/health`, `/api/auth/session`, `/api/agents`, `/api/tasks`, and the code rejects a non-loopback base URL.

## Unbuilt platforms

- Only Linux aarch64 was built and run (see Exact Linux build above).
- No Windows, macOS, x86_64, or any other target was built, cross-compiled, or run. No installer or package was produced.

## Verdict

DONE: the current radar-client code builds (cargo check 0.88s) and renders headlessly on Linux aarch64 at the pinned Rune revision, with live data (status ok, version 0.1.0, authenticated true, auth enabled false, 7 tasks, 7 agents, first acquire.fanout) and a visible refused-URL error. The live-data, login, keyboard, resize, and platform limits above still apply.
