# Project Radar - Linux packaging

Native Rust Rune app only. No web app, no external deployment, no sudo.

App: package `project-radar` 0.1.0, window title `Project Radar`, 1024x640
(`clients/radar-app/Cargo.toml`, `clients/radar-app/src/main.rs`).
Icon follows `design/penpot/radar/brand/logo-mark.svg` and
`design/penpot/radar/TOKENS.md`: dark bg `#0f172a`, accent `#2563eb`,
muted rings `#64748b`, flat, no gradient, no emoji.

## Files

- `project-radar.desktop` - desktop entry, launches `project-radar` from PATH (`~/.local/bin/project-radar`)
- `project-radar.svg` - app icon
- `install.sh` - builds release locally, installs user-local files
- `uninstall.sh` - removes the user-local install

## Install

```sh
cd clients/radar-app/packaging
sh install.sh
```

Requires `cargo` in PATH. Installs to:

- `~/.local/bin/project-radar`
- `~/.local/share/applications/project-radar.desktop`
- `~/.local/share/icons/hicolor/scalable/apps/project-radar.svg`

## Launch

From the app menu as Project Radar, or run `project-radar`
(`~/.local/bin` must be in PATH for the bare name).

## Offline

Offline means data has not been loaded. The app shows Offline and no
records are shown; no zero counts or fabricated records are invented.

## Uninstall

```sh
sh uninstall.sh
```

Removes only the three installed files listed above; it does not touch the repo, the build tree, or any user data.

## Status

Release build not claimed by this step. Checked 2026-12-09:
`clients/radar-app/target/release/project-radar` was absent;
`clients/radar-app/target/debug/project-radar` was present.
`install.sh` builds the release binary on demand when run.
