"""Persistent local paper-trade ledger for forward strategy validation.

This module never submits exchange orders. Use a durable host volume for db_path;
ephemeral CI filesystems are not a forward-test store.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('LONG','SHORT')),
    setup_type TEXT NOT NULL,
    signal_time INTEGER NOT NULL,
    entry REAL NOT NULL,
    stop REAL NOT NULL,
    tp1 REAL NOT NULL,
    tp2 REAL NOT NULL,
    tp3 REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','TP','SL','TIME')),
    exit_time INTEGER,
    exit_price REAL,
    net_return_pct REAL,
    bars_held INTEGER NOT NULL DEFAULT 0,
    last_processed_time INTEGER NOT NULL DEFAULT 0,
    stop_gap INTEGER NOT NULL DEFAULT 0,
    same_bar_collision INTEGER NOT NULL DEFAULT 0,
    UNIQUE(symbol, side, signal_time)
);
CREATE INDEX IF NOT EXISTS idx_paper_status_symbol
ON paper_trades(status, symbol);
"""


class PaperLedger:
    def __init__(self, db_path: str | Path = "data/hamir_paper.sqlite3") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def record_signal(self, *, symbol: str, side: str, setup_type: str,
                      signal_time: int, entry: float, stop: float,
                      targets: tuple[float, float, float]) -> bool:
        if side not in {"LONG", "SHORT"} or entry <= 0 or stop <= 0:
            raise ValueError("invalid paper signal levels")
        if side == "LONG" and not stop < entry < targets[0] < targets[1] < targets[2]:
            raise ValueError("invalid LONG level ordering")
        if side == "SHORT" and not stop > entry > targets[0] > targets[1] > targets[2]:
            raise ValueError("invalid SHORT level ordering")
        with self._connect() as db:
            cur = db.execute(
                """INSERT OR IGNORE INTO paper_trades
                (symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,last_processed_time)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (symbol, side, setup_type, int(signal_time), entry, stop,
                 *targets, int(signal_time) - 1),
            )
            return cur.rowcount == 1

    def process_candles(self, symbol: str, candles: Iterable[object], *,
                        max_hold_bars: int = 4, fee_bps_per_side: float = 6.0,
                        slippage_bps_per_side: float = 3.0) -> int:
        """Advance open records once per closed candle; stop wins same-bar collisions."""
        updated = 0
        ordered = sorted(candles, key=lambda c: int(c.timestamp))
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM paper_trades WHERE symbol=? AND status='OPEN'", (symbol,)
            ).fetchall()
            for trade in rows:
                for bar in ordered:
                    ts = int(bar.timestamp)
                    if ts <= trade["last_processed_time"]:
                        continue
                    side = trade["side"]
                    stop_hit = bar.low <= trade["stop"] if side == "LONG" else bar.high >= trade["stop"]
                    target_hit = bar.high >= trade["tp1"] if side == "LONG" else bar.low <= trade["tp1"]
                    status = None
                    exit_price = None
                    gap = False
                    collision = bool(stop_hit and target_hit)
                    if stop_hit:
                        gap = bar.open < trade["stop"] if side == "LONG" else bar.open > trade["stop"]
                        exit_price = min(trade["stop"], bar.open) if side == "LONG" else max(trade["stop"], bar.open)
                        status = "SL"
                    elif target_hit:
                        exit_price, status = trade["tp1"], "TP"
                    bars_held = trade["bars_held"] + 1
                    if status is None and bars_held >= max_hold_bars:
                        exit_price, status = bar.close, "TIME"
                    if status is None:
                        db.execute(
                            "UPDATE paper_trades SET bars_held=?,last_processed_time=? WHERE id=?",
                            (bars_held, ts, trade["id"]),
                        )
                        trade = dict(trade)
                        trade["bars_held"] = bars_held
                        trade["last_processed_time"] = ts
                        continue
                    direction = 1 if side == "LONG" else -1
                    fill = exit_price * (1 - slippage_bps_per_side / 10000 if side == "LONG"
                                         else 1 + slippage_bps_per_side / 10000)
                    net = direction * (fill - trade["entry"]) / trade["entry"] * 100
                    net -= 2 * fee_bps_per_side / 100
                    db.execute(
                        """UPDATE paper_trades SET status=?,exit_time=?,exit_price=?,
                        net_return_pct=?,bars_held=?,last_processed_time=?,stop_gap=?,
                        same_bar_collision=? WHERE id=?""",
                        (status, ts, exit_price, net, bars_held, ts, int(gap),
                         int(collision), trade["id"]),
                    )
                    updated += 1
                    break
        return updated

    def report(self) -> dict:
        with self._connect() as db:
            rows = db.execute(
                "SELECT status, COUNT(*) AS n FROM paper_trades GROUP BY status"
            ).fetchall()
            totals = {row["status"]: row["n"] for row in rows}
            closed = db.execute(
                "SELECT net_return_pct FROM paper_trades WHERE status!='OPEN'"
            ).fetchall()
            returns = [float(row["net_return_pct"]) for row in closed]
            stop_meta = db.execute(
                "SELECT SUM(stop_gap) AS gaps, SUM(same_bar_collision) AS collisions "
                "FROM paper_trades WHERE status='SL'"
            ).fetchone()
            grouped = db.execute(
                """SELECT symbol,
                   SUM(CASE WHEN status='OPEN' THEN 1 ELSE 0 END) AS open,
                   SUM(CASE WHEN status='TP' THEN 1 ELSE 0 END) AS tp,
                   SUM(CASE WHEN status='SL' THEN 1 ELSE 0 END) AS sl,
                   SUM(CASE WHEN status='TIME' THEN 1 ELSE 0 END) AS time,
                   COUNT(CASE WHEN status!='OPEN' THEN 1 END) AS closed,
                   AVG(CASE WHEN status!='OPEN' THEN net_return_pct END) AS mean_net_return_pct
                   FROM paper_trades GROUP BY symbol ORDER BY symbol"""
            ).fetchall()
        by_symbol = {
            row["symbol"]: {
                "open": int(row["open"] or 0), "tp": int(row["tp"] or 0),
                "sl": int(row["sl"] or 0), "time": int(row["time"] or 0),
                "closed": int(row["closed"] or 0),
                "mean_net_return_pct": round(float(row["mean_net_return_pct"]), 4)
                if row["mean_net_return_pct"] is not None else None,
            } for row in grouped
        }
        return {
            "open": totals.get("OPEN", 0), "tp": totals.get("TP", 0),
            "sl": totals.get("SL", 0), "time": totals.get("TIME", 0),
            "closed": len(returns),
            "net_positive": sum(x > 0 for x in returns),
            "net_negative": sum(x < 0 for x in returns),
            "mean_net_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
            "stop_gaps": int(stop_meta["gaps"] or 0),
            "same_bar_collisions": int(stop_meta["collisions"] or 0),
            "by_symbol": by_symbol,
        }
