# Radar tokens

Direction: quiet triage console for project leads. A radar sweep and signal carry the character; chrome stays quiet. One accent, tinted neutrals, no gradients, glows, or emoji.

Source of truth: tokens.json in this folder. CSS variables below are the ones in radar/web/assets/app.css; where app.css has no variable yet, the Proposed column names one to add.

## Color: neutral scale

| Token | CSS variable | Penpot library name | Light / dark value |
| --- | --- | --- | --- |
| neutral-50 | --bg | Radar/Color/Neutral/50 | #f8fafc |
| neutral-100 | --surface-muted | Radar/Color/Neutral/100 | #f1f5f9 |
| neutral-200 | --border | Radar/Color/Neutral/200 | #e2e8f0 |
| neutral-300 | --border-strong (proposed) | Radar/Color/Neutral/300 | #cbd5e1 |
| neutral-400 | --muted | Radar/Color/Neutral/400 | #94a3b8 |
| neutral-500 | --muted | Radar/Color/Neutral/500 | #64748b |
| neutral-600 | --text-muted (proposed) | Radar/Color/Neutral/600 | #475569 |
| neutral-700 | --border (dark) | Radar/Color/Neutral/700 | #334155 |
| neutral-800 | --surface (dark) | Radar/Color/Neutral/800 | #1e293b |
| neutral-900 | --bg (dark) / --text | Radar/Color/Neutral/900 | #0f172a |

Light theme: bg #f8fafc, surface #ffffff, surface-muted #f1f5f9, text #0f172a, muted #64748b, border #e2e8f0. Dark theme: bg #0f172a, surface #1e293b, surface-muted #334155, text #f1f5f9, muted #94a3b8, border #334155.

## Color: accent (one only)

| Token | CSS variable | Penpot library name | Light / dark value |
| --- | --- | --- | --- |
| accent-600 | --accent | Radar/Color/Accent/600 | #2563eb |
| accent-700 | --accent-dark | Radar/Color/Accent/700 | #1d4ed8 |
| accent-400 | --accent (dark) | Radar/Color/Accent/400 | #60a5fa |
| accent-300 | --accent-dark (dark) | Radar/Color/Accent/300 | #93c5fd |
| accent-soft-light | --accent-soft (proposed) | Radar/Color/Accent/Soft-Light | #dbeafe |
| accent-soft-dark | --accent-soft (proposed) | Radar/Color/Accent/Soft-Dark | #1e3a5f |

The accent is the radar sweep, the active nav state, links, and the single bright element per screen. Nothing else carries color.

## Color: semantic

| Token | CSS variable | Penpot library name | Light / dark value |
| --- | --- | --- | --- |
| success | --ok | Radar/Color/Semantic/Success | #15803d / #4ade80 |
| warning | --warning (proposed) | Radar/Color/Semantic/Warning | #b45309 / #fbbf24 |
| danger | --danger | Radar/Color/Semantic/Danger | #dc2626 / #f87171 |
| info | --info (proposed) | Radar/Color/Semantic/Info | #0369a1 / #38bdf8 |

Warning and info have no variable in app.css yet; add --warning and --info when first used, do not reuse the accent for status.

## Type

| Token | CSS variable | Penpot library name | Value |
| --- | --- | --- | --- |
| font-family | --font-family (proposed) | Radar/Type/Family | system-ui, -apple-system, Segoe UI, Roboto, sans-serif |
| font-mono | --font-mono (proposed) | Radar/Type/Mono | ui-monospace, SFMono-Regular, Menlo, Consolas, monospace |
| size-xs | --text-xs (proposed) | Radar/Type/XS | 12px |
| size-sm | --text-sm (proposed) | Radar/Type/SM | 13px |
| size-base | body | Radar/Type/Base | 14px |
| size-lg | --text-lg (proposed) | Radar/Type/LG | 16px |
| size-xl | h1 | Radar/Type/XL | 20px |
| size-display | --text-display (proposed) | Radar/Type/Display | 24px |

Line height: tight 1.25, base 1.5. Weights: regular 400, semibold 600, bold 700. No uppercase tracked labels, no italic, no negative tracking on small text.

## Spacing, radii, shadows, motion

| Token | CSS variable | Penpot library name | Value |
| --- | --- | --- | --- |
| space-0 to space-12 | --space-* (proposed) | Radar/Spacing/* | 0, 4, 8, 12, 16, 24, 32, 48 on the 4px scale |
| radius-control | --radius-control (proposed) | Radar/Radius/Control | 6px |
| radius-card | --radius-card (proposed) | Radar/Radius/Card | 8px |
| radius-pill | --radius-pill (proposed) | Radar/Radius/Pill | 999px |
| shadow-subtle | --shadow-subtle (proposed) | Radar/Shadow/Subtle | 0 1px 2px rgba(15, 23, 42, 0.06) |
| shadow-raised | --shadow-raised (proposed) | Radar/Shadow/Raised | 0 4px 12px rgba(15, 23, 42, 0.08) |
| duration-fast | --duration-fast (proposed) | Radar/Motion/Fast | 120ms |
| duration-base | --duration-base (proposed) | Radar/Motion/Base | 200ms |
| easing | --easing (proposed) | Radar/Motion/Easing | cubic-bezier(0.2, 0, 0, 1) |

app.css already uses the concrete values: card radius 8px, control radius 6px, page padding 24px, card padding 16px, gaps 16px. Proposed variables only name what is already there.
