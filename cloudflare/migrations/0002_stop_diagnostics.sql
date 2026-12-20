-- Column additions are applied idempotently by deploy-cloudflare-webhook.yml.
INSERT OR IGNORE INTO schema_migrations(version, applied_at)
VALUES (2, CAST(strftime('%s','now') AS INTEGER) * 1000);
