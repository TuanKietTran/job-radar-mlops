# Radar icons

One consistent family for the quiet triage console for project leads. 24x24 viewBox, 1.75 stroke, round caps and joins, stroke currentColor, fill none, hand-written paths, no emoji, no gradients, no glows. Each file is under 1.5 KB. The same files are copied to radar/web/assets/icons/, and radar/web/assets/icons/sprite.svg holds all 27 as symbols.

Direction: quiet chrome, one bright element per screen is the content, never the icon. Icons inherit the text colour of their context; size them with width and height, do not recolour individual paths.

## Usage

Inline, one icon at a time:

<svg width='24' height='24'><use href='assets/icons/sprite.svg#i-overview'/></svg>

Or as a standalone file:

<img src='assets/icons/overview.svg' width='24' height='24' alt=''>

## Nav icons (15)

- overview: four tiles, the dashboard home
- opportunities: radar sweep, the list of found work
- opportunity: one document, a single opportunity
- profile: person, the professional profile
- proposals: document with lines, a proposal draft
- agents: robot head, an agent
- hierarchy: org tree, agent hierarchy
- tasks: checklist rows, tasks and workflows
- submissions: paper plane, a submission sent out
- policies: shield with check, an autonomy policy
- sources: RSS arcs, a source feed
- gateway: arch, the model gateway
- mlops: line chart with points, training and model ops
- analytics: bar chart, analytics
- settings: gear, settings

## Status and action icons (12)

- running: circular arrow, work in progress
- paused: two bars, paused work (same glyph as pause)
- done: check in a circle, finished
- failed: warning triangle, failed
- waiting-human: clock, waiting for a human
- blocked: circle with slash, blocked
- approve: check, approve
- reject: cross, reject
- play: triangle, start
- pause: two bars, pause
- cancel: cross in a circle, cancel
- external-link: box with arrow out, open outside Radar

## Notes for the later Penpot pass

These SVGs are the source of truth for the Penpot icon pass. Keep one stroke width and one family; add a new icon by copying the nearest one and changing only its paths, then add its symbol to sprite.svg and a line here. Do not edit pages to adopt the sprite; model-web1 and model-web2 may do that later.
