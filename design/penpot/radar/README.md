# Project Radar Penpot sheets

Status: imported into Penpot (self-hosted at bourbon, project 'Project Radar', file 'Project Radar mockups', one page per sheet R00-R15, persisted after a reload on 2026-12-07). SVG imports are shapes, not library-bound components; no Penpot shared library created yet.

16 sheets, R00 to R15, each generated as an SVG plus a PNG preview in this folder. The design gate passes 16 of 16, exit 0.

## Direction

Project Radar is a quiet triage console for project leads. Its own world is a radar sweep and a signal: concentric rings, one sweep wedge, a blip. That sweep is the one bright element per screen. Everything around it is quiet chrome in tinted neutrals. No gradients, glows, emoji, or purple-default palette.

## Sheets

- R00-Foundations.svg - build_r00_foundations.py
- R01-Overview.svg - build_r01_overview.py
- R02-Opportunity-Explorer.svg - build_r02_explorer.py
- R03-Opportunity-Detail.svg - build_r03_detail.py
- R04-Profile-Portfolio.svg - build_r04_profile.py
- R05-Proposal-Workshop.svg - build_r05_proposal.py
- R06-Agent-Control-Center.svg - build_r06_agents.py
- R07-Agent-Hierarchy.svg - build_r07_hierarchy.py
- R08-Tasks-Workflows.svg - build_r08_tasks.py
- R09-Submissions-Verification.svg - build_r09_submissions.py
- R10-Automation-Policies.svg - build_r10_policies.py
- R11-Source-Connectors.svg - build_r11_sources.py
- R12-Model-Gateway.svg - build_r12_gateway.py
- R13-MLOps-Analytics.svg - build_r13_analytics.py
- R14-Settings-States.svg - build_r14_states.py
- R15-Light-Theme.svg - build_r15_light.py

## Files

- renderkit.py - Canvas and sheet tokens used by every builder: DARK and LIGHT colours, FONT Noto Sans, MONO JetBrains Mono, SIZES 11, 12, 13, 14, 16, 20, 24, 32.
- radarkit.py - shared shell, panel, stat, button, input, select, table, status and other components.
- build_r*.py - one builder per sheet, writes its R*.svg and R*.png.
- build.py - runs every build_r*.py in sorted order, prints ok NAME or FAIL NAME with the last stderr line, exits 1 if any builder fails.
- check.py - design gate. Runs build.py, then validates every R*.svg. Exits 0 only when every sheet passes.
- tokens.json, TOKENS.md - brand tokens and their CSS and Penpot library names.
- brand/ - logo, logo-mark, favicon, wordmark SVGs.
- icons/ - icon SVGs, using currentColor with fill none.

## Build and check

From this folder, with the repo venv:

- ../../../.venv/bin/python build.py
- ../../../.venv/bin/python check.py
- Single sheet: ../../../.venv/bin/python build_r01_overview.py

check.py validates: colours only from the renderkit tokens, plus none and currentColor; fonts only Noto Sans and JetBrains Mono; font sizes only from the set above; no linearGradient, radialGradient, filter or image elements; text inside the viewBox; no emoji, no exclamation marks, no banned words; all-caps words only from the allowlist: API, URL, RSS, CSV, JSON, HTTP, MLOps, DISCOVER_ONLY, ASSISTED, AUTONOMOUS, CAPTCHA, MFA; URLs only on example.com, example.org or example.net.

## Next step: shared library

1. In Penpot, create one library page named Radar Design System.
2. Recreate the tokens from tokens.json as Penpot color, typography, and spacing styles, using the Penpot library names in TOKENS.md. Dark graphite: bg #111213, surface #17181A, raised #1E1F22, border #2A2B2E, text #E8E7E3, secondary #B0AFAA, muted #7A7974, accent #E0A43A, accent ink #1A1406. Light graphite: bg #F5F5F2, surface #FFFFFF, raised #EEEEEA, border #DEDDD8, text #1B1B1A, secondary #4F4E4A, muted #7A7974, accent #9A6510, accent fill #E0A43A. Fonts: Noto Sans, JetBrains Mono.
3. Import the four brand SVGs as components on that page: logo, logo-mark, favicon, wordmark.
4. Check the imported mark against the current renderkit tokens above before using it in any screen.
5. Only then replace any placeholder brand in the frontend with radar/web/assets/brand/logo-mark.svg and favicon.svg.

## Verification

- tokens.json parses: python3 -c 'import json; json.load(open("design/penpot/radar/tokens.json"))' from the repo root.
- Each brand SVG parses and is under 4 KB, has a viewBox, has no embedded raster image, and uses currentColor where sensible.
- The wordmark uses the system font stack with a fallback note; it is live text, not paths.
- check.py passes 16 of 16 sheets, exit 0.
