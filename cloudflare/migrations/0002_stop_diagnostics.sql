ALTER TABLE paper_signals ADD COLUMN max_favorable_r REAL NOT NULL DEFAULT 0;
ALTER TABLE paper_signals ADD COLUMN max_adverse_r REAL NOT NULL DEFAULT 0;
ALTER TABLE paper_signals ADD COLUMN stop_reason TEXT;
INSERT INTO schema_migrations(version, applied_at)
VALUES (2, CAST(strftime('%s','now') AS INTEGER) * 1000);
