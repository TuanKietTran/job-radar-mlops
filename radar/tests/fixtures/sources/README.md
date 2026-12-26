# Recorded fixtures for model-sources adapters

These fixtures are hand-written, recorded samples for offline tests only.
All organizations, people, budgets, and URLs are fictional
(`example.com` / `example.org`); nothing here was fetched from a live
service and none of it represents a real opportunity.

`index.json` maps each URL a test requests through `FixtureHttp` to the
file served for it. A URL absent from `index.json` returns `(404, '')`.
