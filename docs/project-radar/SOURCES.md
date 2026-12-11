# Project Radar sources

Checked 2026-12-08. Live counts are from the lead brief and the live checks on that date.

## Live sources

| Source | Count | Notes |
| --- | --- | --- |
| GitHub | 250 fetched, 88 kept | 4 label queries |
| Hacker News | 188 + 0 | Freelance / hiring threads |
| Remote OK | 99 | Attribution required, link back to Remote OK |

## Excluded

- Remotive: excluded, robots.txt disallows automated access.
- Grants.gov: excluded, robots.txt disallows automated access.
- We Work Remotely: excluded, terms forbid this use for Radar.

  The RSS page invites feed use with attribution:
  'Anyone can use the feed, all we ask is that you attribute the links back to We Work Remotely.'
  Feed checked 2026-12-08: https://weworkremotely.com/remote-jobs.rss, 100 items, ttl 60.
  But the API terms forbid Radar's use:
  'do not use the API, or any We Work Remotely data, to build a job advertising or job search service'
  'Scraping, copying, saving, or storing our data is strictly prohibited'
  Radar stores opportunities and ranks them, so permission is unclear, not explicitly permitted.
  No adapter was written. Evidence: /tmp/claude-1000/s/223605237223/scratchpad/briefs/evidence-wwr.txt

## 2026-12-08 session 3

| Source | State | Robots / terms, checked 2026-12-08 |
| --- | --- | --- |
| ITviec | Live source | robots.txt allows all except /subscriptions/new; terms 2.2 allow retrieval insofar as necessary for reasonable personal use. Connector verified by independent re-check 2026-12-08. |
| VietnamWorks | Live source | robots.txt allows job pages, disallows profile/login/apply endpoints; usage agreement allows a personal copy, forbids commercial reuse or a competing platform. Radar is the owner's private, login-gated tool. No adapter file exists (no radar/connectors/adapters/vietnamworks.py), so not built. |
| TopDev | Excluded | topdev.vn resets connections from Radar's client; only a browser user agent got through, which would be impersonation. api.topdev.vn robots.txt disallows all. No live jobs retrieved. |
| TopCV | Excluded | Pages sit behind a Cloudflare "Just a moment" challenge for automated clients. No adapter was written.

## Session 4 (2026-12-08)

| Source | State | Robots / terms, checked 2026-12-08 |
| --- | --- | --- |
| Himalayas | Disabled on prod | API answers Radar's honest client with a Cloudflare 403 challenge; Radar never evades challenges. |
| Glints | Excluded | robots.txt disallows the job listing pages: 'disallow: */opportunities/jobs/explore?*'. |
| JobsGO | Adapter written, not yet seeded on prod | robots.txt allows: 'Allow: /'; disallows only /candidate*, /access/*, /site/phone, /blog/search*, /wp*, /*?ssid=. No challenge; detail pages carry JobPosting JSON-LD. Adapter: radar/connectors/adapters/jobsgo.py. |
| CareerLink | In progress | robots.txt allows listing/detail pages; disallows only featured-employers query, /*_rsc=, /jobseeker, /employer. Terms review and adapter in progress. |
| CareerViet | Excluded | robots.txt disallows /vi/jobs/* and /en/jobs/* for all agents. |
| Hacker News | Live source | Adapter now stores full link hrefs (HN shortens visible link text with '...'); re-discovery refreshes stored records. | |
