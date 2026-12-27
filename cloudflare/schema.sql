CREATE TABLE IF NOT EXISTS telegram_updates (
  update_id INTEGER PRIMARY KEY,
  status TEXT NOT NULL CHECK (status IN ('processing', 'done', 'failed')),
  received_at INTEGER NOT NULL,
  completed_at INTEGER,
  error TEXT
);

CREATE INDEX IF NOT EXISTS idx_telegram_updates_received_at
  ON telegram_updates(received_at);


CREATE TABLE IF NOT EXISTS paper_signals (
  signal_id TEXT PRIMARY KEY,
  symbol TEXT NOT NULL,
  side TEXT NOT NULL CHECK(side IN ('LONG','SHORT')),
  setup_type TEXT NOT NULL,
  signal_time INTEGER NOT NULL,
  entry REAL NOT NULL,
  stop REAL NOT NULL,
  tp1 REAL NOT NULL,
  tp2 REAL NOT NULL,
  tp3 REAL NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('OPEN','TP','SL','TIME')),
  exit_time INTEGER,
  exit_price REAL,
  net_return_pct REAL,
  bars_held INTEGER NOT NULL DEFAULT 0,
  last_processed_time INTEGER NOT NULL DEFAULT 0,
  stop_gap INTEGER NOT NULL DEFAULT 0,
  same_bar_collision INTEGER NOT NULL DEFAULT 0,
  target_stage INTEGER NOT NULL DEFAULT 0,
  target_stage_time INTEGER,
  updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_paper_signals_status_time
  ON paper_signals(status, signal_time DESC);
CREATE INDEX IF NOT EXISTS idx_paper_signals_exit_time
  ON paper_signals(exit_time DESC);


CREATE TABLE IF NOT EXISTS panel_users (
  user_id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL,
  username TEXT,
  first_name TEXT,
  last_name TEXT,
  language_code TEXT,
  first_seen INTEGER NOT NULL,
  last_seen INTEGER NOT NULL,
  blocked INTEGER NOT NULL DEFAULT 0 CHECK(blocked IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_panel_users_last_seen ON panel_users(last_seen DESC);


CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_at INTEGER NOT NULL
);


CREATE TABLE IF NOT EXISTS panel_scan_limits (
  user_id TEXT PRIMARY KEY,
  last_scan_at INTEGER NOT NULL
);


CREATE TABLE IF NOT EXISTS panel_scan_requests (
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
CREATE INDEX IF NOT EXISTS idx_panel_scan_requests_user_created
  ON panel_scan_requests(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS telegram_channel_events (
  event_id TEXT PRIMARY KEY,
  event_type TEXT NOT NULL CHECK(event_type IN ('signal','news','test')),
  status TEXT NOT NULL CHECK(status IN ('sent','failed')),
  created_at INTEGER NOT NULL,
  message_id TEXT,
  signal_key TEXT,
  symbol TEXT,
  side TEXT,
  error TEXT,
  details_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_telegram_channel_events_created
  ON telegram_channel_events(created_at DESC);
