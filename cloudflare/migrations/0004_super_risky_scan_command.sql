-- Rebuild the request table so authenticated Mini App requests can use every supported engine.
-- Idempotent: the deploy workflow may apply this file on every Worker deployment.
DROP TABLE IF EXISTS panel_scan_requests_new;
CREATE TABLE panel_scan_requests_new (
  request_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  command TEXT NOT NULL CHECK(command IN ('scan','gold_scan','discover','super_risky_scan')),
  status TEXT NOT NULL CHECK(status IN ('queued','completed','failed')),
  summary TEXT,
  signals_json TEXT,
  error TEXT,
  created_at INTEGER NOT NULL,
  completed_at INTEGER
);
INSERT INTO panel_scan_requests_new
  (request_id,user_id,command,status,summary,signals_json,error,created_at,completed_at)
SELECT request_id,user_id,command,status,summary,signals_json,error,created_at,completed_at
FROM panel_scan_requests;
DROP TABLE panel_scan_requests;
ALTER TABLE panel_scan_requests_new RENAME TO panel_scan_requests;
CREATE INDEX IF NOT EXISTS idx_panel_scan_requests_user_created
  ON panel_scan_requests(user_id, created_at DESC);
INSERT OR IGNORE INTO schema_migrations(version, applied_at)
VALUES (4, CAST(strftime('%s','now') AS INTEGER) * 1000);
