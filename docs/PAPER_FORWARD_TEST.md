# Paper forward ledger

Hamir Sniper now has a local SQLite paper-trade ledger. It records a candidate after the strategy and executable top-of-book checks pass, and advances existing records when later closed 15-minute candles arrive during subsequent scans.

## Lifecycle

- A record is uniquely keyed by symbol, direction, and signal-candle timestamp. Repeated scans of the same candle do not create duplicates.
- The recorded entry is the current executable ask for LONG or bid for SHORT. Structural SL and targets remain anchored to the setup's original price levels; the candidate is rejected if the refreshed quote makes those levels invalid or degrades net reward/risk.
- The first TP1, SL, or four-bar timeout closes the paper record. TP2 and TP3 remain stored as reference levels; this first version does not simulate partial exits.
- If SL and TP1 both fall inside the same candle, SL is assumed first (conservative OHLC ambiguity rule).
- A gap through SL is filled at the candle open, not the stop price.
- Net return subtracts 6 bps fee per side and 3 bps slippage per side. These are model assumptions, not guaranteed execution costs.
- TIME is reported separately from TP and SL. Its realized close return can be positive or negative.

## Storage and deployment boundary

Default database path: `data/hamir_paper.sqlite3`. Override with `HAMIR_PAPER_DB_PATH`.

SQLite WAL and a busy timeout are enabled. The database is durable only if the host's filesystem is durable and retained across restarts/redeploys. GitHub Actions runners are ephemeral: this ledger must not be treated as a continuous forward test when run in scheduled CI. A persistent bot worker needs a mounted durable volume (or a managed database) before collecting meaningful forward evidence.

The Telegram `/report` command and report button show paper totals to configured admins. No real orders are submitted, and the strategy/channel release gate remains closed. This is an initial forward-ledger implementation, not evidence that the strategy is profitable. Validate on a persistent deployment before using its report for release decisions.
