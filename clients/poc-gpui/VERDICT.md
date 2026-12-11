# poc-gpui VERDICT

Pin: gpui-pre 0.3.16 exact, crates.io. Cargo.toml uses version =0.3.16 for gpui and gpui-platform. Cargo.lock resolves gpui-pre 0.3.16, source registry+https://github.com/rust-lang/crates.io-index, checksum 1187be100b89c72fde97a3cff45523ea097e8bce74e798d9395f96fdda0ff01c. No unpinned git branch dependency.

License: Apache-2.0, per gpui-pre 0.3.16 Cargo.toml.

Linux result: PASS on 2026-12-09. cargo check exit 0, no warnings in final state. cargo build exit 0 in 50.15s. Run: timeout 10 ./target/debug/poc-gpui exit 124, no output, no crash, app still running when killed by timeout. Display Wayland, WAYLAND_DISPLAY wayland-1, DISPLAY :0.

What ran: cargo check, cargo build, 10s run, curl GET /api/health 200, GET /api/auth/session 200, GET /api/agents and GET /api/tasks returning real rows. Server base http://127.0.0.1:8814 only, loopback HTTP only.

What failed: no compiler or linker failure in final state. Two earlier issues fixed before verdict: pin was a 0.3.12 range resolving to 0.3.16, corrected to exact =0.3.16; on_next and on_prev were dead code until wired with on_action for FocusNext and FocusPrev.

Features in src/main.rs: startup fetch before open_window, 800x600 window; GET /api/health, GET /api/auth/session, POST /api/auth/token with only issued flag and expires_at shown, token never written to a file; GET /api/agents and GET /api/tasks summarized as row counts plus first row, no mock rows; repeated refresh on r re-runs fetch and increments refreshes; two views Health and Agents on keys 1 and 2; keyboard focus via FocusHandle, track_focus, Tab and Shift-Tab focus next and prev, Ctrl-Q and Cmd-Q quit; size_full layout, resizes with window; refused URL http://127.0.0.1:9 shown as refused URL error (expected).

Limits: interactive key presses, tab switching, and resize were verified from code and key bindings plus the 10s run, not from a manual GUI interaction log.

Platforms not built: Windows, macOS, mobile, web. Not built, not claimed.
