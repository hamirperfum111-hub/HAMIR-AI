"""Persistent local paper-trade ledger for forward strategy validation.

This module never submits exchange orders. Use a durable host volume for db_path;
ephemeral CI filesystems are not a forward-test store.
"""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path
from typing import Iterable


SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK(side IN ('LONG','SHORT')),
    setup_type TEXT NOT NULL,
    timeframe TEXT NOT NULL DEFAULT '15m',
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
    max_favorable_r REAL NOT NULL DEFAULT 0,
    max_adverse_r REAL NOT NULL DEFAULT 0,
    stop_reason TEXT,
    target_stage INTEGER NOT NULL DEFAULT 0,
    target_stage_time INTEGER,
    UNIQUE(symbol, side, signal_time, timeframe)
);
CREATE INDEX IF NOT EXISTS idx_paper_status_symbol
ON paper_trades(status, symbol);
"""


def _valid_trade_levels(side: str, entry: float, stop: float, targets: tuple[float, float, float], setup_type: str, timeframe: str) -> bool:
    """Validate ordinary multi-target trades and the isolated 5m single-target engine."""
    single_target = (
        timeframe == "5m"
        and setup_type.upper().startswith("M5_")
        and targets[0] == targets[1] == targets[2]
    )
    if side == "LONG":
        return stop < entry < targets[0] and (single_target or targets[0] < targets[1] < targets[2])
    if side == "SHORT":
        return stop > entry > targets[0] and (single_target or targets[0] > targets[1] > targets[2])
    return False


class PaperLedger:
    def __init__(self, db_path: str | Path = "data/hamir_paper.sqlite3") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)
            existing = {row["name"] for row in db.execute("PRAGMA table_info(paper_trades)")}
            migrations = {
                "max_favorable_r": "ALTER TABLE paper_trades ADD COLUMN max_favorable_r REAL NOT NULL DEFAULT 0",
                "max_adverse_r": "ALTER TABLE paper_trades ADD COLUMN max_adverse_r REAL NOT NULL DEFAULT 0",
                "stop_reason": "ALTER TABLE paper_trades ADD COLUMN stop_reason TEXT",
                "timeframe": "ALTER TABLE paper_trades ADD COLUMN timeframe TEXT NOT NULL DEFAULT '15m'",
                "target_stage": "ALTER TABLE paper_trades ADD COLUMN target_stage INTEGER NOT NULL DEFAULT 0",
                "target_stage_time": "ALTER TABLE paper_trades ADD COLUMN target_stage_time INTEGER",
            }
            for column, statement in migrations.items():
                if column not in existing:
                    db.execute(statement)
            # Reopen legacy fixed-bar time exits; the new lifecycle has no pre-TP1 timeout.
            db.execute("UPDATE paper_trades SET status='OPEN',exit_time=NULL,exit_price=NULL,net_return_pct=NULL,target_stage=0,target_stage_time=NULL WHERE status='TIME' AND stop_reason IS NULL")
            # Recover timeframe for previously persisted candidates whose setup
            # labels already carried the explicit timeframe suffix.
            db.execute(
                """UPDATE paper_trades
                   SET timeframe='30m', status='OPEN', exit_time=NULL,
                       exit_price=NULL, net_return_pct=NULL, bars_held=0,
                       last_processed_time=signal_time-1, stop_gap=0,
                       same_bar_collision=0, max_favorable_r=0,
                       max_adverse_r=0, stop_reason=NULL
                   WHERE upper(setup_type) LIKE '%30M%' AND timeframe='15m'"""
            )
            # The legacy unique key omitted timeframe, which could collapse
            # simultaneous 15m and 30m signals for the same symbol/direction.
            unique_indexes = db.execute("PRAGMA index_list(paper_trades)").fetchall()
            legacy_unique = None
            for index in unique_indexes:
                if int(index["unique"]):
                    columns = [
                        row["name"] for row in db.execute(
                            "PRAGMA index_info('" + index["name"] + "')"
                        ).fetchall()
                    ]
                    if columns != ["symbol", "side", "signal_time", "timeframe"]:
                        legacy_unique = index["name"]
                        break
            if legacy_unique is not None:
                db.execute("""
                    CREATE TABLE paper_trades_new (
                        id INTEGER PRIMARY KEY,
                        symbol TEXT NOT NULL,
                        side TEXT NOT NULL CHECK(side IN ('LONG','SHORT')),
                        setup_type TEXT NOT NULL,
                        timeframe TEXT NOT NULL DEFAULT '15m',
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
                        max_favorable_r REAL NOT NULL DEFAULT 0,
                        max_adverse_r REAL NOT NULL DEFAULT 0,
                        stop_reason TEXT,
                        target_stage INTEGER NOT NULL DEFAULT 0,
                        target_stage_time INTEGER,
                        UNIQUE(symbol, side, signal_time, timeframe)
                    )
                """)
                columns = (
                    "id,symbol,side,setup_type,timeframe,signal_time,entry,stop,tp1,tp2,tp3,"
                    "status,exit_time,exit_price,net_return_pct,bars_held,last_processed_time,"
                    "stop_gap,same_bar_collision,max_favorable_r,max_adverse_r,stop_reason,target_stage,target_stage_time"
                )
                db.execute(
                    "INSERT INTO paper_trades_new (" + columns + ") SELECT " +
                    columns + " FROM paper_trades"
                )
                db.execute("DROP TABLE paper_trades")
                db.execute("ALTER TABLE paper_trades_new RENAME TO paper_trades")
                db.execute(
                    "CREATE INDEX IF NOT EXISTS idx_paper_status_symbol "
                    "ON paper_trades(status, symbol)"
                )

    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def record_signal(self, *, symbol: str, side: str, setup_type: str,
                      signal_time: int, entry: float, stop: float,
                      targets: tuple[float, float, float],
                      timeframe: str = "15m") -> bool:
        if timeframe not in {"5m", "15m", "30m"}:
            raise ValueError("unsupported paper timeframe")
        if side not in {"LONG", "SHORT"} or entry <= 0 or stop <= 0:
            raise ValueError("invalid paper signal levels")
        if not _valid_trade_levels(side, entry, stop, targets, setup_type, timeframe):
            raise ValueError("invalid trade level ordering for engine/timeframe")
        with self._connect() as db:
            cur = db.execute(
                """INSERT OR IGNORE INTO paper_trades
                (symbol,side,setup_type,timeframe,signal_time,entry,stop,tp1,tp2,tp3,last_processed_time)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (symbol, side, setup_type, timeframe, int(signal_time), entry, stop,
                 *targets, int(signal_time) - 1),
            )
            return cur.rowcount == 1

    def process_candles(self, symbol: str, candles: Iterable[object], *,
                        timeframe: str = "15m",
                        fee_bps_per_side: float = 6.0,
                        slippage_bps_per_side: float = 3.0,
                        no_follow_through_bars: int = 0,
                        no_follow_through_mfe_r: float = 0.25,
                        protect_profit_after_r: float | None = None) -> int:
        """Track targets and optional paper-only M5 stop-management experiments.

        TP2 has two hours after TP1; TP3 has two hours after TP2. Optional
        early-failure and break-even protection are disabled by default and
        must be explicitly enabled by a research caller. Stop wins same-bar
        collisions; a newly tightened stop applies only to later candles.
        """
        if timeframe not in {"5m", "15m", "30m"}:
            raise ValueError("unsupported paper timeframe")
        if no_follow_through_bars < 0 or no_follow_through_mfe_r < 0:
            raise ValueError("invalid no-follow-through policy")
        if protect_profit_after_r is not None and protect_profit_after_r <= 0:
            raise ValueError("profit-protection trigger must be positive")
        updated = 0
        ordered = sorted(candles, key=lambda c: int(c.timestamp))
        with self._connect() as db:
            rows = db.execute("SELECT * FROM paper_trades WHERE symbol=? AND timeframe=? AND status='OPEN'", (symbol, timeframe)).fetchall()
            for row in rows:
                trade = dict(row)
                stage = int(trade.get("target_stage") or 0)
                stage_time = trade.get("target_stage_time")
                single_target = (timeframe == "5m" and str(trade["setup_type"]).upper().startswith("M5_")
                                 and float(trade["tp1"]) == float(trade["tp2"]) == float(trade["tp3"]))
                for bar in ordered:
                    ts = int(bar.timestamp)
                    if ts <= int(trade["last_processed_time"]):
                        continue
                    side = trade["side"]
                    entry, stop = float(trade["entry"]), float(trade["stop"])
                    risk = abs(entry - stop)
                    if risk <= 0:
                        continue
                    if side == "LONG":
                        favorable_r = (float(bar.high) - entry) / risk
                        adverse_r = (entry - float(bar.low)) / risk
                        stop_hit = float(bar.low) <= stop
                        target = float(trade[f"tp{stage + 1}"]) if stage < 3 else None
                        target_hit = target is not None and float(bar.high) >= target
                    else:
                        favorable_r = (entry - float(bar.low)) / risk
                        adverse_r = (float(bar.high) - entry) / risk
                        stop_hit = float(bar.high) >= stop
                        target = float(trade[f"tp{stage + 1}"]) if stage < 3 else None
                        target_hit = target is not None and float(bar.low) <= target
                    mfe = max(float(trade.get("max_favorable_r") or 0), favorable_r, 0.0)
                    mae = max(float(trade.get("max_adverse_r") or 0), adverse_r, 0.0)
                    bars_held = int(trade["bars_held"]) + 1
                    status = None
                    exit_price = None
                    gap = False
                    collision = bool(stop_hit and target_hit)
                    if stop_hit:
                        gap = float(bar.open) < stop if side == "LONG" else float(bar.open) > stop
                        exit_price = min(stop, float(bar.open)) if side == "LONG" else max(stop, float(bar.open))
                        status = "SL"
                    elif not single_target and stage in (1, 2) and stage_time is not None and ts - int(stage_time) >= 7200:
                        # The next target must be reached within its own two-hour window.
                        # A late touch is not allowed to overwrite the already-earned stage.
                        status, exit_price = "TP", float(trade[f"tp{stage}"])
                    elif target_hit:
                        if single_target:
                            stage, stage_time = 1, ts
                            status, exit_price = "TP", float(trade["tp1"])
                        else:
                            stage += 1
                            stage_time = ts
                            if stage == 3:
                                status, exit_price = "TP", float(trade["tp3"])
                    if (status is None and no_follow_through_bars
                            and bars_held >= no_follow_through_bars and stage == 0
                            and mfe < no_follow_through_mfe_r):
                        status, exit_price = "TIME", float(bar.close)
                    if status is None:
                        next_stop = stop
                        if protect_profit_after_r is not None:
                            favorable_close_r = (
                                (float(bar.close) - entry) / risk if side == "LONG"
                                else (entry - float(bar.close)) / risk
                            )
                            if favorable_close_r >= protect_profit_after_r:
                                cost_buffer = (2 * fee_bps_per_side + 2 * slippage_bps_per_side) / 10000
                                protected = entry * (1 + cost_buffer if side == "LONG" else 1 - cost_buffer)
                                if side == "LONG" and protected < float(bar.close):
                                    next_stop = max(stop, protected)
                                elif side == "SHORT" and protected > float(bar.close):
                                    next_stop = min(stop, protected)
                        db.execute("""UPDATE paper_trades SET stop=?,bars_held=?,last_processed_time=?,
                            max_favorable_r=?,max_adverse_r=?,target_stage=?,target_stage_time=? WHERE id=?""",
                            (next_stop, bars_held, ts, mfe, mae, stage, stage_time, trade["id"]))
                        trade.update(stop=next_stop, bars_held=bars_held, last_processed_time=ts,
                                     max_favorable_r=mfe, max_adverse_r=mae,
                                     target_stage=stage, target_stage_time=stage_time)
                        continue
                    direction = 1 if side == "LONG" else -1
                    fill = exit_price * (1 - slippage_bps_per_side / 10000 if side == "LONG" else 1 + slippage_bps_per_side / 10000)
                    net = direction * (fill - entry) / entry * 100 - 2 * fee_bps_per_side / 100
                    stop_reason = ("NO_FOLLOW_THROUGH_EARLY_EXIT" if status == "TIME" and no_follow_through_bars else
                        "STOP_GAP" if gap else "SAME_BAR_AMBIGUITY" if collision else
                        "IMMEDIATE_ADVERSE_INVALIDATION" if status == "SL" and bars_held <= 1 and mfe < 0.25 else
                        "FAVORABLE_THEN_REVERSAL" if status == "SL" and mfe >= 0.5 else
                        "NO_FOLLOW_THROUGH" if status == "SL" else None)
                    db.execute("""UPDATE paper_trades SET status=?,exit_time=?,exit_price=?,net_return_pct=?,
                        bars_held=?,last_processed_time=?,stop_gap=?,same_bar_collision=?,max_favorable_r=?,
                        max_adverse_r=?,stop_reason=?,target_stage=?,target_stage_time=? WHERE id=?""",
                        (status, ts, exit_price, net, bars_held, ts, int(gap), int(collision),
                         mfe, mae, stop_reason, stage, stage_time, trade["id"]))
                    updated += 1
                    break
        return updated

    def open_trades(self, *, limit: int = 500) -> list[dict]:
        """Return open trades in deterministic order for scheduled live monitoring."""
        if limit < 1 or limit > 5000:
            raise ValueError("open-trade limit must be between 1 and 5000")
        with self._connect() as db:
            rows = db.execute(
                """SELECT id,symbol,side,setup_type,timeframe,signal_time,entry,stop,
                   tp1,tp2,tp3,status,last_processed_time,target_stage,target_stage_time,
                   max_favorable_r,max_adverse_r
                   FROM paper_trades WHERE status='OPEN'
                   ORDER BY signal_time ASC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
    def export_records(self, *, limit: int = 5000) -> list[dict]:
        """Return a bounded, JSON-safe snapshot for the authenticated panel sync."""
        if limit < 1 or limit > 10000:
            raise ValueError("export limit must be between 1 and 10000")
        with self._connect() as db:
            rows = db.execute(
                """SELECT id, symbol, side, setup_type, timeframe, signal_time, entry, stop,
                   tp1, tp2, tp3, status, exit_time, exit_price, net_return_pct,
                   bars_held, last_processed_time, stop_gap, same_bar_collision, max_favorable_r,
                   max_adverse_r, stop_reason,target_stage,target_stage_time
                   FROM paper_trades ORDER BY signal_time DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [
            {
                "signal_id": (
                    f"{row['symbol']}:{row['side']}:{row['signal_time']}"
                    if row["timeframe"] == "15m"
                    else f"{row['symbol']}:{row['side']}:{row['signal_time']}:{row['timeframe']}"
                ),
                "symbol": row["symbol"], "side": row["side"],
                "setup_type": row["setup_type"], "timeframe": row["timeframe"],
                "signal_time": int(row["signal_time"]),
                "entry": float(row["entry"]), "stop": float(row["stop"]),
                "tp1": float(row["tp1"]), "tp2": float(row["tp2"]),
                "tp3": float(row["tp3"]), "status": row["status"],
                "exit_time": int(row["exit_time"]) if row["exit_time"] is not None else None,
                "exit_price": float(row["exit_price"]) if row["exit_price"] is not None else None,
                "net_return_pct": float(row["net_return_pct"]) if row["net_return_pct"] is not None else None,
                "bars_held": int(row["bars_held"]),
                "last_processed_time": int(row["last_processed_time"]),
                "stop_gap": int(row["stop_gap"]),
                "same_bar_collision": int(row["same_bar_collision"]),
                "max_favorable_r": float(row["max_favorable_r"]),
                "max_adverse_r": float(row["max_adverse_r"]),
                "stop_reason": row["stop_reason"],
                "target_stage": int(row["target_stage"] or 0),
                "target_stage_time": int(row["target_stage_time"]) if row["target_stage_time"] is not None else None,
            }
            for row in rows
        ]

    def import_records(self, records: Iterable[dict]) -> int:
        """Restore records from the authenticated durable panel ledger, idempotently."""
        imported = 0
        with self._connect() as db:
            for item in records:
                if not isinstance(item, dict):
                    continue
                try:
                    symbol = str(item["symbol"]).strip()
                    side = str(item["side"]).upper()
                    setup_type = str(item.get("setup_type") or "UNKNOWN")
                    raw_timeframe = item.get("timeframe")
                    signal_id = str(item.get("signal_id") or "").lower()
                    has_timeframe_identity = signal_id.endswith((":30m", ":5m"))
                    legacy_timeframe = raw_timeframe is None and not has_timeframe_identity
                    timeframe = str(raw_timeframe or (
                        "30m" if signal_id.endswith(":30m") or "30M" in setup_type.upper() else
                        "5m" if signal_id.endswith(":5m") or "5M" in setup_type.upper() else "15m"
                    )).lower()
                    if timeframe not in {"5m", "15m", "30m"}:
                        continue
                    signal_time = int(item["signal_time"])
                    entry = float(item["entry"])
                    stop = float(item["stop"])
                    targets = (float(item["tp1"]), float(item["tp2"]), float(item["tp3"]))
                    status = str(item["status"]).upper()
                    target_stage = max(0, min(3, int(item.get("target_stage") or 0)))
                    target_stage_time = item.get("target_stage_time")
                    target_stage_time = int(target_stage_time) if target_stage_time is not None else None
                    bars_held = max(0, int(item.get("bars_held") or 0))
                    last_processed_time = int(item.get("last_processed_time") or 0)
                    exit_time = item.get("exit_time")
                    exit_time = int(exit_time) if exit_time is not None else None
                    exit_price = item.get("exit_price")
                    exit_price = float(exit_price) if exit_price is not None else None
                    net_return = item.get("net_return_pct")
                    net_return = float(net_return) if net_return is not None else None
                    stop_gap = int(bool(item.get("stop_gap")))
                    collision = int(bool(item.get("same_bar_collision")))
                    max_favorable_r = float(item.get("max_favorable_r") or 0)
                    max_adverse_r = float(item.get("max_adverse_r") or 0)
                    stop_reason = item.get("stop_reason")
                    if stop_reason is not None:
                        stop_reason = str(stop_reason)
                    numbers = (entry, stop, *targets, max_favorable_r, max_adverse_r)
                    if any(not math.isfinite(value) for value in numbers):
                        continue
                    if net_return is not None and not math.isfinite(net_return):
                        continue
                    if status == "TIME":
                        status, exit_time, exit_price, net_return = "OPEN", None, None, None
                        target_stage, target_stage_time = 0, None
                    if exit_price is not None and not math.isfinite(exit_price):
                        continue
                    if not symbol or len(symbol) > 32 or side not in {"LONG", "SHORT"}:
                        continue
                    if status not in {"OPEN", "TP", "SL"} or signal_time <= 0:
                        continue
                    if entry <= 0 or stop <= 0:
                        continue
                    if not _valid_trade_levels(side, entry, stop, targets, setup_type, timeframe):
                        continue
                    # Legacy D1 rows predate this column. Reconstruct their last
                    # processed 15m bar from the persisted bars_held counter.
                    if legacy_timeframe and timeframe == "30m":
                        # Legacy 30m rows were previously advanced on 15m bars.
                        # Reopen and replay them on the correct timeframe.
                        status = "OPEN"
                        bars_held = 0
                        last_processed_time = signal_time - 1
                        exit_time = None
                        exit_price = None
                        net_return = None
                        stop_gap = 0
                        collision = 0
                        max_favorable_r = 0.0
                        max_adverse_r = 0.0
                        stop_reason = None
                    elif last_processed_time <= 0:
                        interval = 1800 if timeframe == "30m" else 300 if timeframe == "5m" else 900
                        last_processed_time = (
                            signal_time + (bars_held - 1) * interval if bars_held else signal_time - 1
                        )
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                cur = db.execute(
                    """INSERT INTO paper_trades
                    (symbol,side,setup_type,timeframe,signal_time,entry,stop,tp1,tp2,tp3,status,
                     exit_time,exit_price,net_return_pct,bars_held,last_processed_time,
                     stop_gap,same_bar_collision,max_favorable_r,max_adverse_r,stop_reason,target_stage,target_stage_time)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(symbol,side,signal_time,timeframe) DO UPDATE SET
                      setup_type=excluded.setup_type, timeframe=excluded.timeframe,
                      entry=excluded.entry, stop=excluded.stop,
                      tp1=excluded.tp1, tp2=excluded.tp2, tp3=excluded.tp3,
                      status=excluded.status, exit_time=excluded.exit_time,
                      exit_price=excluded.exit_price, net_return_pct=excluded.net_return_pct,
                      bars_held=excluded.bars_held, last_processed_time=excluded.last_processed_time,
                      stop_gap=excluded.stop_gap, same_bar_collision=excluded.same_bar_collision,
                      max_favorable_r=excluded.max_favorable_r, max_adverse_r=excluded.max_adverse_r,
                      stop_reason=excluded.stop_reason,target_stage=excluded.target_stage,
                      target_stage_time=excluded.target_stage_time
                    WHERE excluded.last_processed_time > paper_trades.last_processed_time
                       OR (excluded.status != 'OPEN' AND paper_trades.status = 'OPEN')""",
                    (symbol, side, setup_type, timeframe, signal_time, entry, stop, *targets, status,
                     exit_time, exit_price, net_return, bars_held, last_processed_time,
                     stop_gap, collision, max_favorable_r, max_adverse_r, stop_reason,target_stage,target_stage_time),
                )
                imported += int(cur.rowcount == 1)
        return imported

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
            stop_groups = db.execute(
                """SELECT COALESCE(stop_reason, 'UNKNOWN') AS reason, COUNT(*) AS count,
                   AVG(max_favorable_r) AS avg_mfe_r, AVG(max_adverse_r) AS avg_mae_r,
                   SUM(stop_gap) AS gaps, SUM(same_bar_collision) AS collisions
                   FROM paper_trades WHERE status='SL' GROUP BY COALESCE(stop_reason, 'UNKNOWN')
                   ORDER BY count DESC"""
            ).fetchall()
            stop_rows = db.execute(
                """SELECT id,symbol,side,setup_type,timeframe,signal_time,entry,stop,
                   exit_time,exit_price,net_return_pct,bars_held,stop_gap,
                   same_bar_collision,max_favorable_r,max_adverse_r,stop_reason
                   FROM paper_trades WHERE status='SL' ORDER BY exit_time DESC"""
            ).fetchall()
            setup_health_rows = db.execute(
                """SELECT setup_type,COUNT(*) AS closed,
                   SUM(CASE WHEN status='SL' THEN 1 ELSE 0 END) AS stops,
                   SUM(CASE WHEN status='TP' THEN 1 ELSE 0 END) AS targets,
                   AVG(net_return_pct) AS expectancy
                   FROM paper_trades WHERE status!='OPEN'
                   GROUP BY setup_type ORDER BY setup_type"""
            ).fetchall()
            grouped = db.execute(
                """SELECT symbol,
                   SUM(CASE WHEN status='OPEN' THEN 1 ELSE 0 END) AS open,
                   SUM(CASE WHEN status='TP' THEN 1 ELSE 0 END) AS tp,
                   SUM(CASE WHEN status='SL' THEN 1 ELSE 0 END) AS sl,
                   COUNT(CASE WHEN status!='OPEN' THEN 1 END) AS closed,
                   AVG(CASE WHEN status!='OPEN' THEN net_return_pct END) AS mean_net_return_pct
                   FROM paper_trades GROUP BY symbol ORDER BY symbol"""
            ).fetchall()
            strategy_rows = db.execute(
                """SELECT setup_type,
                   SUM(CASE WHEN status='OPEN' THEN 1 ELSE 0 END) AS open,
                   SUM(CASE WHEN status='TP' THEN 1 ELSE 0 END) AS tp,
                   SUM(CASE WHEN status='SL' THEN 1 ELSE 0 END) AS sl,
                   COUNT(CASE WHEN status!='OPEN' THEN 1 END) AS closed,
                   AVG(CASE WHEN status!='OPEN' THEN net_return_pct END) AS mean_net_return_pct
                   FROM paper_trades GROUP BY setup_type ORDER BY setup_type"""
            ).fetchall()
        by_symbol = {
            row["symbol"]: {
                "open": int(row["open"] or 0), "tp": int(row["tp"] or 0),
                "sl": int(row["sl"] or 0),
                "closed": int(row["closed"] or 0),
                "mean_net_return_pct": round(float(row["mean_net_return_pct"]), 4)
                if row["mean_net_return_pct"] is not None else None,
            } for row in grouped
        }
        by_strategy: dict[str, dict] = {}
        for row in strategy_rows:
            setup = str(row["setup_type"] or "").lower()
            engine = (
                "magic_cat_shadow" if "magic_cat_shadow" in setup or setup.startswith("shadow_")
                else "gold_shadow" if "gold_shadow" in setup
                else "gold" if "gold" in setup or "xau" in setup or "paxg" in setup
                else "super_risky" if "super" in setup or "risky" in setup or setup.startswith("m5_")
                else "live"
            )
            bucket = by_strategy.setdefault(engine, {
                "open": 0, "tp": 0, "sl": 0, "closed": 0,
                "mean_net_return_pct": None, "setup_types": {},
                "_returns_sum": 0.0, "_returns_count": 0,
            })
            for key in ("open", "tp", "sl", "closed"):
                bucket[key] += int(row[key] or 0)
            if row["mean_net_return_pct"] is not None and row["closed"]:
                bucket["_returns_sum"] += float(row["mean_net_return_pct"]) * int(row["closed"])
                bucket["_returns_count"] += int(row["closed"])
            bucket["setup_types"][str(row["setup_type"])] = {
                "open": int(row["open"] or 0), "tp": int(row["tp"] or 0),
                "sl": int(row["sl"] or 0),
                "closed": int(row["closed"] or 0),
            }
        for bucket in by_strategy.values():
            if bucket["_returns_count"]:
                bucket["mean_net_return_pct"] = round(
                    bucket["_returns_sum"] / bucket["_returns_count"], 4
                )
            del bucket["_returns_sum"]
            del bucket["_returns_count"]
        stop_cases = []
        for row in stop_rows:
            risk = abs(float(row["entry"]) - float(row["stop"]))
            mfe_r = float(row["max_favorable_r"] or 0)
            mae_r = float(row["max_adverse_r"] or 0)
            reason = str(row["stop_reason"] or "UNKNOWN")
            recommendations = {
                "NO_FOLLOW_THROUGH": "ورود زودهنگام/تأیید ناکافی: کندل شکست، تثبیت، بازآزمایی و هم‌جهتی تایم‌فریم بالاتر بررسی شود؛ حد ضرر بزرگ‌تر نشود.",
                "FAVORABLE_THEN_REVERSAL": "حرکت مطلوب پیش از برگشت: مدیریت سود شناور و قاعده محافظت از نقطه ورود پس از پیشروی کافی در Paper مقایسه شود.",
                "STOP_GAP": "گپ اجرایی: نقدشوندگی، خبر، اسپرد و قیمت بازشدن کندل بررسی شود؛ ریسک/حجم کاهش یابد.",
                "IMMEDIATE_ADVERSE_INVALIDATION": "ابطال فوری: زمان ورود، کندل محرک و فاصله ورود تا قیمت اجرایی بررسی شود.",
                "SAME_BAR_AMBIGUITY": "ترتیب برخورد درون کندل نامشخص است؛ داده ریزتر لازم است و برخورد محافظه‌کارانه ثبت می‌شود.",
            }
            stop_cases.append({
                "signal_id": f"{row['symbol']}:{row['side']}:{row['signal_time']}:{row['timeframe']}",
                "symbol": row["symbol"], "side": row["side"],
                "setup_type": row["setup_type"], "timeframe": row["timeframe"],
                "signal_time": int(row["signal_time"]),
                "exit_time": int(row["exit_time"]) if row["exit_time"] is not None else None,
                "entry": float(row["entry"]), "original_stop": float(row["stop"]),
                "exit_price": float(row["exit_price"]) if row["exit_price"] is not None else None,
                "net_return_pct": float(row["net_return_pct"] or 0),
                "bars_held": int(row["bars_held"]),
                "stop_reason": reason, "mfe_r": round(mfe_r, 4),
                "mae_r": round(mae_r, 4),
                "stop_gap": bool(row["stop_gap"]),
                "same_bar_collision": bool(row["same_bar_collision"]),
                "evidence_status": "OBSERVED_PER_TRADE_METRICS_NO_TICK_LEVEL_CAUSAL_CLAIM",
                "recommended_review": recommendations.get(reason, "بررسی دستی داده قیمت و علت ثبت‌شده لازم است."),
            })
        strategy_health_actions = []
        for row in setup_health_rows:
            closed_count = int(row["closed"] or 0)
            expectancy = float(row["expectancy"] or 0)
            stops = int(row["stops"] or 0)
            targets = int(row["targets"] or 0)
            # A setup with at least 10 closed trades, zero targets and
            # negative net expectancy is already showing a repeatable failure
            # pattern. Do not hide it behind the generic 30-trade sample rule.
            if expectancy < 0 and (
                closed_count >= 30 or (closed_count >= 10 and targets == 0 and stops == closed_count)
            ):
                action = "HOLD_OUT_OF_LIVE_RELEASE_NEGATIVE_EXPECTANCY"
            elif closed_count < 30:
                action = "KEEP_PAPER_INSUFFICIENT_SAMPLE"
            else:
                action = "ELIGIBLE_FOR_FURTHER_OOS_REVIEW_NOT_AUTO_PROMOTED"
            strategy_health_actions.append({
                "setup_type": row["setup_type"], "closed": closed_count,
                "stops": stops,
                "targets": targets,
                "net_expectancy_pct_per_trade": round(expectancy, 5),
                "automatic_release_action": action,
            })
        return {
            "open": totals.get("OPEN", 0), "tp": totals.get("TP", 0),
            "sl": totals.get("SL", 0),
            "closed": len(returns),
            "net_positive": sum(x > 0 for x in returns),
            "net_negative": sum(x < 0 for x in returns),
            "mean_net_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
            "stop_gaps": int(stop_meta["gaps"] or 0),
            "same_bar_collisions": int(stop_meta["collisions"] or 0),
            "stop_cases": stop_cases,
            "strategy_health_actions": strategy_health_actions,
            "stop_diagnostics": {
                row["reason"]: {
                    "count": int(row["count"]),
                    "avg_mfe_r": round(float(row["avg_mfe_r"] or 0), 4),
                    "avg_mae_r": round(float(row["avg_mae_r"] or 0), 4),
                    "gaps": int(row["gaps"] or 0),
                    "collisions": int(row["collisions"] or 0),
                }
                for row in stop_groups
            },
            "by_symbol": by_symbol,
            "by_strategy": by_strategy,
        }
