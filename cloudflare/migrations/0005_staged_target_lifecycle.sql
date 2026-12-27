-- Persist the last achieved target and its two-hour follow-up window.
ALTER TABLE paper_signals ADD COLUMN target_stage INTEGER NOT NULL DEFAULT 0;
ALTER TABLE paper_signals ADD COLUMN target_stage_time INTEGER;
-- Legacy fixed-candle TIME exits are reopened; no timeout applies before TP1.
UPDATE paper_signals
SET status='OPEN', exit_time=NULL, exit_price=NULL, net_return_pct=NULL,
    target_stage=0, target_stage_time=NULL
WHERE status='TIME';
INSERT OR IGNORE INTO schema_migrations(version, applied_at)
VALUES (5, CAST(strftime('%s','now') AS INTEGER) * 1000);
