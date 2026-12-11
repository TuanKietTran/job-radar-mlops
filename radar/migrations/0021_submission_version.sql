-- Bind every new application to the proposal text reviewed at request time.
ALTER TABLE submissions ADD COLUMN proposal_version INTEGER;
-- Historical rows with no stored snapshot need fresh review for real dispatch.
