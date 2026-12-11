-- 0025_gateway_accounting.sql
-- Persisted unknown-usage/cost provenance for model_traces.
-- Legacy numeric columns stay NOT NULL DEFAULT 0: raw 0 is a sentinel
-- for unknown, never a measured zero. The read API normalizes it to
-- None when the metadata below says unavailable.
ALTER TABLE model_traces ADD COLUMN usage_available INTEGER;
ALTER TABLE model_traces ADD COLUMN usage_source TEXT;
ALTER TABLE model_traces ADD COLUMN cost_available INTEGER;
