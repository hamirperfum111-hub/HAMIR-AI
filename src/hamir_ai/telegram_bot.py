"""Telegram control bot for Hamir Sniper.

The bot is read-only and never submits exchange orders. User-triggered scans
are admin-restricted. Channel publishing is separately gated by explicit
configuration and strategy approval; the default configuration keeps it off.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, Update, WebAppInfo
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.scanner import best_executable_quotes, orderbook_is_fresh
from hamir_ai.asset_selection import rank_contracts, rank_discovery_contracts
from hamir_ai.strategy import evaluate_adaptive_candidates_research, evaluate_hsltc, evaluate_regime_router_research
from hamir_ai.magic_cat_v2 import evaluate_magic_cat_v2_research
from hamir_ai.market_structure import analyze_structure, format_manual_structure
from hamir_ai.gold_strategy import evaluate_gold_15m, evaluate_gold_30m, evaluate_gold_breakout_retest_research, choose_gold_entry_instruction
from hamir_ai.paper_ledger import PaperLedger
from hamir_ai.gold_context import session_context
from hamir_ai.gold_macro import assess_gold_macro, fetch_gold_calendar
from hamir_ai.release_policy import engine_release_approved
from hamir_ai.super_risky_strategy import evaluate_super_risky_5m

log = logging.getLogger("hamir_ai.telegram")
MAX_SCAN_SYMBOLS = 60
PUBLISH_INTERVAL_SECONDS = 300
_published_signal_keys: set[str] = set()
_publisher_task: asyncio.Task | None = None


def _rebase_candidate_to_orderbook(candidate, bid: float | None, ask: float | None):
    """Validate a candidate against the live executable quote without moving structure levels."""
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        return None
    entry = ask if candidate.side == "LONG" else bid
    original_risk = (
        candidate.entry_reference - candidate.stop
        if candidate.side == "LONG"
        else candidate.stop - candidate.entry_reference
    )
    # Reject a stale/chased setup. Structural stop and targets must remain where
    # the price-action setup placed them; translating all levels with the quote
    # would silently manufacture a new setup.
    if original_risk <= 0 or abs(entry - candidate.entry_reference) > 0.20 * original_risk:
        return None
    stop = candidate.stop
    targets = candidate.targets
    if candidate.side == "LONG":
        valid = stop < entry < targets[0] < targets[1] < targets[2]
        risk = entry - stop
        rewards = [target - entry for target in targets]
    else:
        valid = stop > entry > targets[0] > targets[1] > targets[2]
        risk = stop - entry
        rewards = [entry - target for target in targets]
    if not valid or risk <= 0 or risk >= entry * 0.02:
        return None
    # Conservative estimated round-trip friction: 6 bps fees + 3 bps slippage
    # on each side. Reject if TP1 no longer offers at least 1.2 net R.
    # Include the full quoted spread for the round trip as well as
    # conservative fees and slippage on both sides.
    midpoint = (ask + bid) / 2
    spread_fraction = (ask - bid) / midpoint
    friction_pct = 2 * (6.0 + 3.0) / 10000 + spread_fraction
    risk_pct = risk / entry
    net_reward_pct = rewards[0] / entry - friction_pct
    # Round-trip fees and slippage apply to both profitable exits and stop-outs.
    # Include friction in the denominator as well as subtracting it from reward.
    effective_risk_pct = risk_pct + friction_pct
    if risk_pct <= 0 or net_reward_pct / effective_risk_pct < 1.2:
        return None
    return entry, stop, targets



def _crypto_targets_within_bands(entry: float, side: str, targets) -> bool:
    """Validate target direction/order only; market structure sets their distance."""
    if entry <= 0 or side not in {"LONG", "SHORT"} or len(targets) != 3:
        return False
    values = tuple(float(target) for target in targets)
    if side == "LONG":
        return entry < values[0] < values[1] < values[2]
    return entry > values[0] > values[1] > values[2]


def _promote_fallback_candidate(primary, magic_cat_v2_candidate, adaptive_candidates, diagnostics=None):
    """Promote a research candidate to the normal execution-validation path.

    This does not authorize publication: every returned candidate still passes
    executable quote, freshness, spread, target-order and engine release gates.
    """
    remaining = list(adaptive_candidates)
    if primary is not None:
        return primary, remaining
    selected = magic_cat_v2_candidate
    reason = "MAGIC_CAT_V2_PROMOTED_TO_PRIMARY_EXECUTION_VALIDATION"
    if selected is None and remaining:
        selected = remaining.pop(0)
        reason = "MAGIC_CAT_ADAPTIVE_FALLBACK_PROMOTED_TO_EXECUTION_VALIDATION"
    if selected is not None:
        remaining = [
            item for item in remaining
            if not (
                item.side == selected.side
                and item.setup_type == selected.setup_type
                and item.timeframe == selected.timeframe
                and item.entry_reference == selected.entry_reference
                and item.stop == selected.stop
                and tuple(item.targets) == tuple(selected.targets)
            )
        ]
        if diagnostics is not None:
            diagnostics.append(reason)
    return selected, remaining


def _strategy_approved() -> bool:
    """Separate release gate; defaults closed even if channel publishing is enabled."""
    return engine_release_approved("crypto")

def _gold_strategy_approved() -> bool:
    return engine_release_approved("gold")


def _shadow_router_enabled() -> bool:
    """Production scan quarantine: weak experimental routers run offline only."""
    return False


def _signal_engine(signal: str) -> str:
    lines = signal.splitlines()
    first = lines[0].split("|", 1) if lines else ["", ""]
    symbol = first[0].strip().upper()
    if symbol in {"XAUUSDT", "PAXGUSDT"}:
        return "gold"
    setup = next(
        (line.split(":", 1)[1].strip().upper() for line in lines[1:] if line.startswith("Setup:")),
        "",
    )
    if setup.startswith("M5_") or "SUPER_RISKY" in setup:
        return "super_risky"
    return "crypto"


def _channel_signal_approved(signal: str) -> bool:
    engine = _signal_engine(signal)
    if engine == "gold":
        return _gold_strategy_approved()
    if engine == "super_risky":
        return engine_release_approved("super_risky")
    return _strategy_approved()


def _channel_publishing_enabled() -> bool:
    return settings.telegram_publish_enabled and (
        _strategy_approved()
        or _gold_strategy_approved()
        or engine_release_approved("super_risky")
    )


def _admin_ids() -> set[int]:
    result: set[int] = set()
    for item in settings.telegram_admin_ids.split(","):
        item = item.strip()
        if item.isdigit():
            result.add(int(item))
    return result


def _is_admin(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in _admin_ids())


async def _start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show one clean entry point; the Mini App itself opens on the home dashboard."""
    if not update.message:
        return
    if settings.telegram_webapp_url:
        # A fresh /start must always open the dashboard root, never a stale
        # startapp/resume route or a previously selected analysis page.
        parsed = urlsplit(settings.telegram_webapp_url.strip())
        panel_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", "", ""))
        panel_url = panel_url if panel_url.endswith("/") else panel_url + "/"
        panel_keyboard = ReplyKeyboardMarkup(
            [[KeyboardButton(
                "🚀 ورود به پنل Hamir Sniper",
                web_app=WebAppInfo(url=panel_url),
            )]],
            resize_keyboard=True,
            is_persistent=True,
        )
        text = (
            "🚀 Hamir Sniper\n"
            "به پنل هوشمند تحلیل بازار خوش آمدی.\n"
            "برای ورود، دکمه زیر را بزن؛ هر بار صفحه اصلی پنل باز می‌شود."
        )
        hero_url = urljoin(panel_url, "welcome-hero.png")
        try:
            await update.message.reply_photo(
                photo=hero_url,
                caption=text,
                reply_markup=panel_keyboard,
            )
        except Exception as exc:
            log.warning("Welcome image could not be sent; falling back to text: %s", exc)
            await update.message.reply_text(text, reply_markup=panel_keyboard)
    else:
        await update.message.reply_text(
            "🚀 Hamir Sniper\n"
            "پنل هنوز به نشانی Mini App متصل نشده است. لطفاً تنظیم TELEGRAM_WEBAPP_URL را بررسی کنید."
        )


async def _status_text() -> str:
    crypto_channel = settings.telegram_publish_enabled and _strategy_approved()
    gold_channel = settings.telegram_publish_enabled and _gold_strategy_approved()
    return (
        "وضعیت Hamir Sniper\n"
        "• منبع داده: TheTrueTrade | فقط‌خواندنی\n"
        "• استراتژی اصلی: کت جادویی (Magic Cat) | 15m/30m با زمینه 1h\n"
        "• موتور طلا: مستقل | تحلیل 15m و 30m + فیلتر خبر و سشن\n"
        "• سوپرریسکی: موتور 5m با EMA200 | فقط تحقیق و تست کاغذی\n"
        f"• انتشار سیگنال کریپتو: {'فعال' if crypto_channel else 'قفل تا اعتبارسنجی'}\n"
        f"• انتشار سیگنال طلا: {'فعال' if gold_channel else 'قفل تا اعتبارسنجی'}\n"
        "• خبرهای رسمی طلا: اطلاع‌رسانی جداگانه، بدون تبدیل خودکار خبر به سیگنال\n"
        "• معامله خودکار: غیرفعال؛ هیچ سفارش صرافی ارسال نمی‌شود"
    )


async def _status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text(await _status_text())


def normalize_requested_symbols(symbols: list[str] | None) -> set[str] | None:
    """Validate an optional user-selected USDT universe; None means top-volume scan."""
    if symbols is None or symbols == []:
        return None
    if not isinstance(symbols, list) or len(symbols) > MAX_SCAN_SYMBOLS:
        raise ValueError("at most 60 selected symbols are allowed")
    normalized = {str(item).strip().upper() for item in symbols}
    if any(not re.fullmatch(r"[A-Z0-9]{2,16}USDT", item) for item in normalized):
        raise ValueError("selected symbols must be valid USDT perpetual symbols")
    return normalized


def _paper_entry_boundary(candles, interval_seconds: int = 900) -> int:
    """Return the close boundary for the last closed candle at its own timeframe."""
    if not candles or interval_seconds not in {900, 1800, 300}:
        raise ValueError("a valid closed candle series and timeframe are required")
    return int(candles[-1].timestamp) + interval_seconds


def _candidate_entry_boundary(candidate, candles_15m, candles_30m) -> int:
    """Anchor signal freshness and paper outcomes to the candidate's timeframe."""
    if candidate.timeframe == "30m":
        return _paper_entry_boundary(candles_30m, 1800)
    if candidate.timeframe == "5m":
        raise ValueError("5m candidates use the dedicated Super-Risky paper monitor")
    return _paper_entry_boundary(candles_15m, 900)


MAX_DECISION_CANDLE_AGE_SECONDS = 20 * 60


def _decision_candle_is_fresh(candles_15m, now: int,
                              max_age_seconds: int = MAX_DECISION_CANDLE_AGE_SECONDS) -> bool:
    """Reject delayed scans whose latest closed 15m decision candle is stale."""
    if max_age_seconds < 0:
        raise ValueError("max decision age cannot be negative")
    boundary = _paper_entry_boundary(candles_15m, 900)
    age = int(now) - boundary
    return 0 <= age <= max_age_seconds


def _signal_candle_label(timestamp: int) -> str:
    """Format the actual decision/entry boundary consistently for Telegram deduplication."""
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(timestamp)))


def _record_rejection_counts(counts: dict[str, int], diagnostics: list[str]) -> None:
    """Count every timeframe-specific reason instead of hiding the second one."""
    for reason in diagnostics or ["UNSPECIFIED_STRATEGY_REJECTION"]:
        counts[reason] = counts.get(reason, 0) + 1


def _scan_funnel_line(funnel: dict[str, int]) -> str:
    """Render deterministic scan-stage counts to explain where opportunities disappear."""
    order = (
        "contracts", "orderbooks_ok", "orderbook_errors", "quote_missing", "crossed_books",
        "price_or_volume_missing", "spread_too_wide", "backfill_candidates_checked",
        "backfill_eligible_added", "universe_selected", "spread_eligible", "history_ready", "symbols_evaluated", "smart_batches", "smart_fallback_expansions",
        "smart_candidates_considered", "strategy_candidates", "strategy_rejections",
        "shadow_regime_router_candidates", "shadow_regime_router_rejections", "shadow_paper_records",
        "adaptive_shadow_candidates", "adaptive_shadow_rejections", "adaptive_shadow_paper_records",
        "gold_shadow_router_candidates", "gold_shadow_router_rejections", "gold_shadow_paper_records",
        "stale_candles", "stale_final_orderbooks", "quote_refresh_failures", "quote_invalid",
        "wide_final_spread", "entry_rejections", "paper_records",
    )
    return " | ".join(f"{key}={funnel.get(key, 0)}" for key in order)


async def _evaluate_ranked_batches(candidates, evaluate, batch_size: int = 15):
    """Evaluate candidates in rank order, widening only when a batch has no valid setup.

    The first batch preserves normal latency. If it has no independently valid
    signal, the next ranked batch is examined, up to the complete eligible set.
    A valid signal stops expansion because all later candidates rank lower.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    results = []
    batches = 0
    for offset in range(0, len(candidates), batch_size):
        batch = candidates[offset:offset + batch_size]
        batch_results = await asyncio.gather(
            *(evaluate(candidate) for candidate in batch),
            return_exceptions=True,
        )
        results.extend(batch_results)
        batches += 1
        if any(isinstance(item, str) and item for item in batch_results):
            break
    return results, batches


def _unique_discovery_candidates(ranked_discovery):
    """Keep the strongest directional row per symbol in deterministic rank order."""
    best_by_symbol = {}
    for item in ranked_discovery:
        symbol = item.contract.market_symbol
        current = best_by_symbol.get(symbol)
        if current is None or item.score > current.score:
            best_by_symbol[symbol] = item
    return sorted(
        best_by_symbol.values(),
        key=lambda item: (-item.score, item.contract.market_symbol),
    )


def _discovery_components_line(ranked_discovery) -> str:
    """Expose component scores so correlated ranking inputs remain auditable."""
    top = _unique_discovery_candidates(ranked_discovery)[:5]
    if not top:
        return ""

    def value(number):
        return "NA" if number is None else f"{number:.1f}"

    items = []
    for item in top:
        parts = item.components
        items.append(
            f"{item.contract.market_symbol}:T{value(parts.get('trend_persistence'))}"
            f"/RS6{value(parts.get('relative_strength_6h'))}"
            f"/IMP15{value(parts.get('impulse_15m'))}"
            f"/MQ{value(parts.get('market_quality'))}/C{item.coverage:.0%}"
        )
    return (
        "\nاجزای امتیاز کشف (T=پایداری روند، RS6=قدرت نسبی ۶ساعته، "
        "IMP15=شتاب ۱۵دقیقه، MQ=کیفیت بازار): " + " | ".join(items)
    )


def _universe_priority_line(ranked_priority) -> str:
    """Persist shadow market-quality, basis and book-pressure diagnostics in reports."""
    top = ranked_priority[:10]
    if not top:
        return ""
    def value(number, digits=2):
        return "NA" if number is None else f"{number:.{digits}f}"
    items = []
    for item in top:
        contract = item.contract
        items.append(
            f"{contract.market_symbol}:Q{item.score:.1f}"
            f"/B{value(item.basis_rank_score, 1)}"
            f"/OB{value(contract.book_imbalance_5, 3)}"
            f"/MP{value(contract.microprice_delta_bps, 2)}bp"
        )
    return "\nاولویت بررسی (کیفیت/Basis/دفتر سفارش): " + " | ".join(items)


def _ranked_backfill_batch(ranked, enriched_symbols: set[str], batch_size: int = 6):
    """Return the next unique, highest-volume contracts not yet order-book checked."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    seen = set(enriched_symbols)
    batch = []
    for contract in ranked:
        symbol = contract.market_symbol
        if symbol in seen:
            continue
        seen.add(symbol)
        batch.append(contract)
        if len(batch) >= batch_size:
            break
    return batch


async def _scan_market(
    selected_symbols: list[str] | None = None, *, smart: bool = False,
    engine: str | None = None, discovery_only: bool = False,
    include_unapproved: bool = False,
) -> tuple[list[str], str]:
    # Reuse TCP/TLS connections for the complete scan; a new AsyncClient per
    # request multiplied handshake latency across the 60-symbol universe.
    limits = httpx.Limits(max_connections=12, max_keepalive_connections=12)
    async with httpx.AsyncClient(timeout=8.0, limits=limits) as http_client:
        return await _scan_market_with_http_client(
            selected_symbols, smart=smart, engine=engine,
            discovery_only=discovery_only, include_unapproved=include_unapproved,
            http_client=http_client,
        )


async def _scan_market_with_http_client(
    selected_symbols: list[str] | None = None, *, smart: bool = False,
    engine: str | None = None, discovery_only: bool = False,
    include_unapproved: bool = False, http_client,
) -> tuple[list[str], str]:
    client = TheTrueTradeClient(
        base_url=settings.t3_api_base_url,
        api_key=settings.t3_api_key,
        api_secret=settings.t3_api_secret,
        http_client=http_client,
        timeout=8.0,
        request_interval=0.08,
    )
    now = int(time.time())
    contracts = await client.get_contracts()
    funnel = {"contracts": len(contracts)}
    if engine not in {None, "crypto", "gold"}:
        raise ValueError("engine must be crypto, gold, or None")
    requested = normalize_requested_symbols(selected_symbols)
    missing_symbols: set[str] = set()
    if requested is not None:
        contracts = [c for c in contracts if c.market_symbol.upper() in requested]
    if engine == "crypto":
        contracts = [c for c in contracts if c.market_symbol not in {"XAUUSDT", "PAXGUSDT"}]
    elif engine == "gold":
        contracts = [c for c in contracts if c.market_symbol in {"XAUUSDT", "PAXGUSDT"}]
    if requested is not None:
        missing_symbols = requested - {c.market_symbol.upper() for c in contracts}
    if not contracts:
        return [], "هیچ‌یک از نمادهای انتخاب‌شده در بازار فیوچرز قابل‌دسترسی نیستند."
    ranked = sorted(
        (c for c in contracts if c.target_volume and c.target_volume > 0),
        key=lambda c: c.target_volume or 0,
        reverse=True,
    )
    # Gold-linked instruments are a dedicated universe and must not disappear
    # merely because their reported volume ranks below crypto contracts.
    gold_contracts = [c for c in contracts if c.market_symbol in {"XAUUSDT", "PAXGUSDT"}] if engine != "crypto" else []
    liquid_by_symbol = {c.market_symbol: c for c in ([*ranked, *gold_contracts] if requested is not None else [*ranked[:MAX_SCAN_SYMBOLS], *gold_contracts])}
    liquid = list(liquid_by_symbol.values())
    if requested is not None:
        liquid = [c for c in liquid if c.market_symbol.upper() in requested]
    # Rank by turnover first. Do not fetch 60 order books before knowing
    # whether any symbol has a valid setup; each candidate gets a fresh
    # executable book only after candle analysis. This preserves the final
    # spread/drift/freshness gate while removing dozens of wasted requests.
    turnover_candidates = liquid[:MAX_SCAN_SYMBOLS]
    selected_by_symbol = {
        item.market_symbol: item for item in turnover_candidates
        if item.last_price is not None and item.last_price > 0
    }
    for gold in gold_contracts:
        if gold.last_price is not None and gold.last_price > 0 and gold.target_volume and gold.target_volume > 0:
            selected_by_symbol.setdefault(gold.market_symbol, gold)
    selected = list(selected_by_symbol.values())
    # Smart discovery is a shortlist stage, not the full signal scan.
    if discovery_only:
        selected = sorted(
            selected,
            key=lambda item: (-(item.target_volume or 0.0), item.market_symbol),
        )[:12]
    semaphore = asyncio.Semaphore(12 if discovery_only else 6)
    funnel["price_or_volume_missing"] = sum(
        item.last_price is None or item.last_price <= 0 for item in turnover_candidates
    )
    funnel["orderbooks_ok"] = 0
    funnel["orderbook_errors"] = 0
    funnel["quote_missing"] = 0
    funnel["crossed_books"] = 0
    funnel["price_or_volume_missing"] = 0
    funnel["spread_too_wide"] = 0
    funnel["backfill_candidates_checked"] = 0
    funnel["backfill_eligible_added"] = 0
    funnel["universe_selected"] = len(selected)
    funnel["spread_eligible"] = 0



    # Reuse closed 15m/1h history for both discovery ranking and deep analysis.
    # This avoids an additional history request per symbol.
    history_cache: dict[str, tuple[list, list, list]] = {}

    async def fetch_one_history(symbol: str, resolution: str, seconds: int, countback: int = 221):
        async with semaphore:
            # One extra row allows the still-forming candle to be removed.
            return await client.get_candles(
                symbol, resolution, now - seconds * countback, now, countback
            )

    async def fetch_discovery_history(contract):
        if discovery_only:
            # Fast discovery: 20 closed 15m bars and 7 closed 1h bars are
            # enough for ranking. Full history is fetched only after selection.
            return await asyncio.gather(
                fetch_one_history(contract.market_symbol, "15", 15 * 60, 26),
                asyncio.sleep(0, result=[]),
                fetch_one_history(contract.market_symbol, "60", 60 * 60, 9),
                return_exceptions=True,
            )
        return await asyncio.gather(
            fetch_one_history(contract.market_symbol, "15", 15 * 60, 221),
            fetch_one_history(contract.market_symbol, "30", 30 * 60, 221),
            fetch_one_history(contract.market_symbol, "60", 60 * 60, 221),
            return_exceptions=True,
        )

    history_results = await asyncio.gather(
        *(fetch_discovery_history(contract) for contract in selected),
        return_exceptions=True,
    )
    discovery_histories = {}
    for contract, result in zip(selected, history_results):
        if isinstance(result, Exception):
            discovery_histories[contract.market_symbol] = (None, None)
            log.warning("Discovery history failed for %s: %s", contract.market_symbol, result)
            continue
        c15_raw, c30_raw, c60_raw = result
        if isinstance(c15_raw, Exception):
            discovery_histories[contract.market_symbol] = (None, None)
            log.warning("15m discovery history failed for %s: %s", contract.market_symbol, c15_raw)
            continue
        try:
            c15_closed = client.closed_candles(c15_raw, "15", now)
            min_15m_history = (
                20 if discovery_only else
                100 if contract.market_symbol in {"XAUUSDT", "PAXGUSDT"} else 220
            )
            client.validate_candle_series(c15_closed, "15", minimum=min_15m_history)
        except ValueError as exc:
            discovery_histories[contract.market_symbol] = (None, None)
            log.warning("Required 15m discovery history rejected for %s: %s", contract.market_symbol, exc)
            continue
        # 1h is context, not a mandatory universe gate. Preserve a valid 15m
        # candidate and let HSLTC route to 30m/15m if the 1h feed is missing,
        # malformed, or too short. Missing 1h is visible as lower score coverage.
        c60_closed = []
        c60_usable = not isinstance(c60_raw, Exception)
        if c60_usable:
            try:
                c60_closed = client.closed_candles(c60_raw, "60", now)
                min_1h_context = (
                    7 if discovery_only else
                    3 if contract.market_symbol in {"XAUUSDT", "PAXGUSDT"} else 200
                )
                client.validate_candle_series(c60_closed, "60", minimum=min_1h_context)
            except ValueError as exc:
                c60_usable = False
                c60_closed = []
                log.warning("Optional 1h context unavailable for %s: %s", contract.market_symbol, exc)
        else:
            log.warning("Optional 1h context fetch failed for %s: %s", contract.market_symbol, c60_raw)
        history_cache[contract.market_symbol] = (c15_raw, c30_raw, c60_raw if c60_usable else [])
        discovery_histories[contract.market_symbol] = (c15_closed, c60_closed if c60_usable else None)

    # Keep execution-quality ranking visible as a separate diagnostic.
    # Historical trend/relative-strength ranking controls analysis priority,
    # never contract eligibility and never signal approval.
    ranked_priority = rank_contracts(selected)
    if engine == "gold":
        # Gold keeps its dedicated engine; do not apply the crypto cross-section
        # ranking to XAU/PAXG.
        discovery_priority = []
        selected = [
            item.contract for item in ranked_priority
            if item.contract.market_symbol in history_cache
        ]
    else:
        discovery_priority = rank_discovery_contracts(selected, discovery_histories)
        # A symbol without contiguous 15m/1h history cannot enter deep analysis.
        # It remains visible in the discovery diagnostics with reduced coverage.
        selected = [
            item.contract for item in _unique_discovery_candidates(discovery_priority)
            if item.contract.market_symbol in history_cache
        ]
    funnel["history_ready"] = len(selected)
    if discovery_only:
        # Discovery is intentionally a separate, fast phase: rank the full
        # eligible universe, return one selected contract, and do not fetch
        # 30m entry candles, run setup engines, or request final quotes yet.
        ranked_candidates = [
            item for item in _unique_discovery_candidates(discovery_priority)
            if item.contract.market_symbol in history_cache
        ][:10]
        if ranked_candidates:
            best = ranked_candidates[0]
            summary = (
                "کشف هوشمند بازار تکمیل شد؛ نامزدها اکنون برای تأیید ساختار، قیمت اجرایی و هزینه ورود بررسی می‌شوند.\n"
                f"نامزد منتخب: {best.contract.market_symbol} | {best.direction} | "
                f"امتیاز اولویت {best.score:.1f}/100 | پوشش {best.coverage:.0%}\n"
                "رتبه‌بندی کشف روند (امتیاز/جهت/پوشش): "
                + " | ".join(
                    f"{item.contract.market_symbol}:{item.score:.1f}/{item.direction}/{item.coverage:.0%}"
                    for item in ranked_candidates
                )
            )
        else:
            summary = (
                "داده تاریخی کافی برای رتبه‌بندی مطمئن در این چرخه در دسترس نبود. "
                "ربات داده‌های ناقص را از مسیر بازیابی تکمیل می‌کند و پایش را ادامه می‌دهد."
            )
        summary += _discovery_components_line(ranked_candidates)
        summary += "\nمراحل کشف: " + _scan_funnel_line(funnel)
        return [], summary
    log.info(
        "Universe priority (shadow ranking, no exclusions): %s",
        ", ".join(
            f"{item.contract.market_symbol}:{item.score:.1f}/B{item.basis_rank_score if item.basis_rank_score is not None else 'NA'}/OB{item.contract.book_imbalance_5 if item.contract.book_imbalance_5 is not None else 'NA'}"
            for item in ranked_priority[:10]
        ),
    )
    gold_symbols = {c.market_symbol for c in selected} & {"XAUUSDT", "PAXGUSDT"}
    gold_calendar_events: list[dict] = []
    gold_calendar_failed = False
    if gold_symbols:
        try:
            gold_calendar_events = await fetch_gold_calendar()
            if not os.getenv("TRADING_ECONOMICS_API_KEY", "").strip():
                log.info("Using free official BLS/BEA/Federal Reserve calendar schedule for gold blackout checks")
        except Exception:
            log.exception("Gold macro calendar and official fallback unavailable; gold entries fail closed this scan")
            gold_calendar_failed = True

    rejection_counts: dict[str, int] = {}
    shadow_regime_rejections: dict[str, int] = {}
    shadow_regime_candidates: list[str] = []
    adaptive_shadow_rejections: dict[str, int] = {}
    adaptive_shadow_candidates: list[str] = []
    gold_shadow_rejections: dict[str, int] = {}
    gold_shadow_candidates: list[str] = []
    manual_structure_reports: dict[str, str] = {}

    async def evaluate(contract):
        paper_only_text = None
        funnel["symbols_evaluated"] = funnel.get("symbols_evaluated", 0) + 1
        cached_history = history_cache.get(contract.market_symbol)
        if cached_history is None:
            raise ValueError("15m/1h discovery history unavailable")
        c15_raw, c30_raw, c60_raw = cached_history
        c15 = client.closed_candles(c15_raw, "15", now)
        c60 = client.closed_candles(c60_raw, "60", now) if c60_raw else []
        c30 = []
        min_15m_history = 100 if contract.market_symbol in {"XAUUSDT", "PAXGUSDT"} else 220
        client.validate_candle_series(c15, "15", minimum=min_15m_history)
        min_30m_history = 100 if contract.market_symbol in {"XAUUSDT", "PAXGUSDT"} else 220
        if not isinstance(c30_raw, Exception):
            try:
                c30 = client.closed_candles(c30_raw, "30", now)
                client.validate_candle_series(c30, "30", minimum=min_30m_history)
            except ValueError:
                c30 = []
        if c60:
            # Gold's technical sweep engine uses 1h only as validated context,
            # not as a 200-period directional veto. Macro surprise confirmation
            # independently enforces its own 200-hour history requirement.
            hourly_minimum = 3 if contract.market_symbol in {"XAUUSDT", "PAXGUSDT"} else 200
            client.validate_candle_series(c60, "60", minimum=hourly_minimum)
        is_gold = contract.market_symbol in {"XAUUSDT", "PAXGUSDT"}
        # A manually selected coin gets an explicit structure map before setup
        # arbitration: confirmed swing levels, recent range extremes and
        # multi-timeframe HH/HL or LH/LL context.
        if requested is not None and not is_gold:
            snapshots = [
                snapshot for snapshot in (
                    analyze_structure(c15, "15m"),
                    analyze_structure(c30, "30m") if c30 else None,
                    analyze_structure(c60, "1h") if c60 else None,
                ) if snapshot is not None
            ]
            if snapshots:
                manual_structure_reports[contract.market_symbol] = format_manual_structure(
                    contract.market_symbol, snapshots,
                )
        if not _decision_candle_is_fresh(c15, now):
            funnel["stale_candles"] = funnel.get("stale_candles", 0) + 1
            rejection_counts["STALE_15M_DECISION_CANDLE"] = rejection_counts.get(
                "STALE_15M_DECISION_CANDLE", 0
            ) + 1
            return None
        # Advance prior paper positions only with closed 15m candles.
        ledger = PaperLedger(os.getenv("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3"))
        # Each paper record advances only on its own closed timeframe.
        ledger.process_candles(contract.market_symbol, c15, timeframe="15m")
        if c30:
            ledger.process_candles(contract.market_symbol, c30, timeframe="30m")
        diagnostics: list[str] = []
        macro = None
        if is_gold:
            if gold_calendar_failed:
                rejection_counts["GOLD_MACRO_CALENDAR_UNAVAILABLE"] = rejection_counts.get("GOLD_MACRO_CALENDAR_UNAVAILABLE", 0) + 1
                return None
            macro = assess_gold_macro(gold_calendar_events, c15, c60)
            if macro.status not in {"NO_FRESH_HIGH_IMPACT_RELEASE", "NEWS_AND_PRICE_CONFIRMED", "NO_MEASURABLE_SURPRISE"}:
                rejection_counts[f"GOLD_{macro.status}"] = rejection_counts.get(f"GOLD_{macro.status}", 0) + 1
                return None
        # Gold uses independent 15m and 30m sweep/reclaim candidates; crypto
        # HSLTC rules are never reused. Keep both candidates until live quote
        # validation so a stale 15m entry cannot suppress a valid 30m entry.
        gold_candidates = []
        gold_diagnostics: list[str] = []
        if is_gold:
            for gold_candidate in (
                evaluate_gold_15m(c15, c60, diagnostics=gold_diagnostics),
                evaluate_gold_30m(c30, c60, diagnostics=gold_diagnostics),
            ):
                if gold_candidate is None:
                    continue
                if macro is not None and macro.status == "NEWS_AND_PRICE_CONFIRMED" and gold_candidate.side != macro.bias:
                    rejection_counts["GOLD_MACRO_TECHNICAL_DIRECTION_CONFLICT"] = rejection_counts.get("GOLD_MACRO_TECHNICAL_DIRECTION_CONFLICT", 0) + 1
                    continue
                gold_candidates.append(gold_candidate)
            if not gold_candidates:
                breakout_diagnostics: list[str] = []
                breakout_candidate = evaluate_gold_breakout_retest_research(
                    c15, c30, diagnostics=breakout_diagnostics,
                )
                if breakout_candidate is not None:
                    if macro is not None and macro.status == "NEWS_AND_PRICE_CONFIRMED" and breakout_candidate.side != macro.bias:
                        rejection_counts["GOLD_BREAKOUT_MACRO_DIRECTION_CONFLICT"] = rejection_counts.get("GOLD_BREAKOUT_MACRO_DIRECTION_CONFLICT", 0) + 1
                    else:
                        gold_candidates.append(breakout_candidate)
                _record_rejection_counts(rejection_counts, gold_diagnostics)
                _record_rejection_counts(rejection_counts, breakout_diagnostics)
            candidate = gold_candidates[0] if gold_candidates else None
        else:
            candidate = evaluate_hsltc(c15, c30, c60, diagnostics=diagnostics)
        # Evaluate independent Magic Cat families on every crypto symbol, not
        # only when the primary engine returns None. They remain research-only
        # unless their own release approval is explicitly enabled.
        adaptive_diagnostics: list[str] = []
        adaptive_candidates = (
            [] if is_gold else evaluate_adaptive_candidates_research(
                c15, c30, c60, diagnostics=adaptive_diagnostics,
            )
        )
        # Add the Magic Cat V2 research selector to the real Telegram scan
        # candidate pool. It is still subject to the same live quote, freshness,
        # spread, net-RR and engine release gates below; this does not approve
        # live publishing or turn a paper candidate into a live signal.
        magic_cat_v2_diagnostics: list[str] = []
        magic_cat_v2_candidate = (
            None if is_gold else evaluate_magic_cat_v2_research(
                c15, c30, c60, diagnostics=magic_cat_v2_diagnostics,
            )
        )
        if magic_cat_v2_candidate is not None:
            v2_key = (
                magic_cat_v2_candidate.side,
                magic_cat_v2_candidate.setup_type,
                magic_cat_v2_candidate.timeframe,
                magic_cat_v2_candidate.entry_reference,
                magic_cat_v2_candidate.stop,
                tuple(magic_cat_v2_candidate.targets),
            )
            existing_keys = {
                (item.side, item.setup_type, item.timeframe, item.entry_reference, item.stop, tuple(item.targets))
                for item in adaptive_candidates
            }
            if v2_key not in existing_keys:
                adaptive_candidates.append(magic_cat_v2_candidate)
        _record_rejection_counts(rejection_counts, magic_cat_v2_diagnostics)
        adaptive_candidates = sorted(
            adaptive_candidates,
            key=lambda item: (float(item.score), 1 if item.timeframe == "15m" else 0, item.setup_type),
            reverse=True,
        )
        # Critical fallback: the previous flow returned early whenever the
        # primary HSLTC evaluator found nothing, so valid independent Magic Cat
        # candidates never reached executable quote validation. Promote the V2
        # selector's candidate first, then the remaining adaptive candidates.
        candidate, adaptive_candidates = _promote_fallback_candidate(
            candidate, magic_cat_v2_candidate, adaptive_candidates,
            diagnostics=adaptive_diagnostics,
        )
        if candidate is None:
            funnel["strategy_rejections"] = funnel.get("strategy_rejections", 0) + 1
            _record_rejection_counts(rejection_counts, diagnostics)
            # Shadow-test the alternative Magic Cat regime router on the same
            # closed TheTrueTrade candles. A candidate is stored only in the
            # isolated MAGIC_CAT_SHADOW paper bucket after fresh-quote checks;
            # it never changes the primary candidate or reaches the publisher.
            if is_gold:
                # Gold has a separate shadow fallback family so the dedicated
                # sweep/reclaim engine can be compared with trend/range regimes
                # without silently promoting an unvalidated strategy.
                shadow_diagnostics: list[str] = []
                if _shadow_router_enabled():
                    shadow_candidate = evaluate_regime_router_research(
                        c15, c30, c60, diagnostics=shadow_diagnostics,
                    )
                else:
                    shadow_candidate = None
                    shadow_diagnostics.append("SHADOW_ROUTER_QUARANTINED_AFTER_NEGATIVE_HISTORICAL_EXPECTANCY")
                if shadow_candidate is not None and macro is not None and macro.status == "NEWS_AND_PRICE_CONFIRMED" and shadow_candidate.side != macro.bias:
                    gold_shadow_rejections["GOLD_SHADOW_MACRO_DIRECTION_CONFLICT"] = gold_shadow_rejections.get("GOLD_SHADOW_MACRO_DIRECTION_CONFLICT", 0) + 1
                    shadow_candidate = None
                if shadow_candidate is not None:
                    funnel["gold_shadow_router_candidates"] = funnel.get("gold_shadow_router_candidates", 0) + 1
                    gold_shadow_candidates.append(
                        f"{contract.market_symbol}:{shadow_candidate.side}/{shadow_candidate.setup_type}/{shadow_candidate.timeframe}"
                        f"/ref={shadow_candidate.entry_reference:.8g}/SL={shadow_candidate.stop:.8g}"
                        f"/TP1={shadow_candidate.targets[0]:.8g}"
                    )
                    try:
                        shadow_entry_time = _candidate_entry_boundary(shadow_candidate, c15, c30)
                        shadow_max_age = 20 * 60 if shadow_candidate.timeframe == "15m" else 35 * 60
                        if not 0 <= int(now) - shadow_entry_time <= shadow_max_age:
                            raise ValueError("gold shadow candidate timeframe candle is stale")
                        shadow_book = await client.get_orderbook(contract.market_symbol)
                        if not orderbook_is_fresh(shadow_book, now=time.time(), max_age_seconds=15):
                            raise ValueError("gold shadow order book stale or untimestamped")
                        shadow_bid, shadow_ask = best_executable_quotes(shadow_book)
                        shadow_levels = _rebase_candidate_to_orderbook(shadow_candidate, shadow_bid, shadow_ask)
                        if shadow_levels is None:
                            raise ValueError("gold shadow candidate failed executable-entry or net-RR validation")
                        shadow_entry, shadow_stop, shadow_targets = shadow_levels
                        inserted = ledger.record_signal(
                            symbol=contract.market_symbol, side=shadow_candidate.side,
                            setup_type=f"GOLD_SHADOW_{shadow_candidate.setup_type}_{shadow_candidate.timeframe.upper()}",
                            signal_time=shadow_entry_time, entry=shadow_entry,
                            stop=shadow_stop, targets=shadow_targets,
                            timeframe=shadow_candidate.timeframe,
                        )
                        if inserted:
                            funnel["gold_shadow_paper_records"] = funnel.get("gold_shadow_paper_records", 0) + 1
                    except Exception as exc:
                        reason = f"GOLD_SHADOW_PAPER_ENTRY_REJECTED:{str(exc)[:120]}"
                        gold_shadow_rejections[reason] = gold_shadow_rejections.get(reason, 0) + 1
                else:
                    funnel["gold_shadow_router_rejections"] = funnel.get("gold_shadow_router_rejections", 0) + 1
                    _record_rejection_counts(gold_shadow_rejections, shadow_diagnostics)
            else:
                # Independently evaluate Sweep-Reclaim, Momentum Breakout and
                # SP2L as a paper-only research family. This deliberately does
                # not replace the live HSLTC candidate or bypass release gates.
                if adaptive_candidates:
                    # Keep every independent family in priority order. A failed
                    # executable entry for the first setup must not hide a
                    # different valid setup on the same asset.
                    adaptive_candidate = adaptive_candidates[0]
                    funnel["adaptive_shadow_candidates"] = funnel.get("adaptive_shadow_candidates", 0) + 1
                    adaptive_shadow_candidates.append(
                        f"{contract.market_symbol}:{adaptive_candidate.side}/"
                        f"{adaptive_candidate.setup_type}/{adaptive_candidate.timeframe}"
                    )
                    try:
                        adaptive_entry_time = _candidate_entry_boundary(adaptive_candidate, c15, c30)
                        adaptive_max_age = 20 * 60 if adaptive_candidate.timeframe == "15m" else 35 * 60
                        if not 0 <= int(now) - adaptive_entry_time <= adaptive_max_age:
                            raise ValueError("adaptive shadow candidate timeframe candle is stale")
                        adaptive_book = await client.get_orderbook(contract.market_symbol)
                        if not orderbook_is_fresh(
                            adaptive_book, now=time.time(), max_age_seconds=15,
                        ):
                            raise ValueError("adaptive shadow order book stale or untimestamped")
                        adaptive_bid, adaptive_ask = best_executable_quotes(adaptive_book)
                        if adaptive_bid is None or adaptive_ask is None:
                            raise ValueError("adaptive shadow order book has no executable two-sided quote")
                        adaptive_mid = (adaptive_bid + adaptive_ask) / 2
                        adaptive_spread = (adaptive_ask - adaptive_bid) / adaptive_mid * 100
                        if adaptive_spread > settings.scanner_max_spread_pct:
                            raise ValueError("adaptive shadow spread exceeds configured safety ceiling")
                        adaptive_levels = _rebase_candidate_to_orderbook(
                            adaptive_candidate, adaptive_bid, adaptive_ask,
                        )
                        if adaptive_levels is None:
                            raise ValueError("adaptive shadow candidate failed executable-entry or net-RR validation")
                        adaptive_entry, adaptive_stop, adaptive_targets = adaptive_levels
                        inserted = ledger.record_signal(
                            symbol=contract.market_symbol,
                            side=adaptive_candidate.side,
                            setup_type=(
                                f"MAGIC_CAT_SHADOW_ADAPTIVE_{adaptive_candidate.setup_type}_"
                                f"{adaptive_candidate.timeframe.upper()}"
                            ),
                            signal_time=adaptive_entry_time,
                            entry=adaptive_entry,
                            stop=adaptive_stop,
                            targets=adaptive_targets,
                            timeframe=adaptive_candidate.timeframe,
                        )
                        if inserted:
                            funnel["adaptive_shadow_paper_records"] = (
                                funnel.get("adaptive_shadow_paper_records", 0) + 1
                            )
                        paper_only_text = (
                            "🧪 PAPER ONLY — نامزد پژوهشی؛ تأیید انتشار زنده ندارد\n"
                            "این مورد فقط برای مشاهده و ارزیابی در پنل است و نباید معامله شود.\n\n"
                            f"{contract.market_symbol} | {adaptive_candidate.side}\n"
                            f"Entry (order book): {adaptive_entry:.8g}\n"
                            f"SL: {adaptive_stop:.8g}\n"
                            f"TP1/2/3: " + " / ".join(f"{p:.8g}" for p in adaptive_targets) + "\n"
                            f"Setup: {adaptive_candidate.setup_type} | TF: {adaptive_candidate.timeframe}\n"
                            f"Signal candle: {_signal_candle_label(adaptive_entry_time)}"
                        )
                    except Exception as exc:
                        reason = f"ADAPTIVE_SHADOW_PAPER_ENTRY_REJECTED:{str(exc)[:120]}"
                        adaptive_shadow_rejections[reason] = adaptive_shadow_rejections.get(reason, 0) + 1
                else:
                    funnel["adaptive_shadow_rejections"] = funnel.get("adaptive_shadow_rejections", 0) + 1
                    _record_rejection_counts(adaptive_shadow_rejections, adaptive_diagnostics)

                shadow_diagnostics: list[str] = []
                if _shadow_router_enabled():
                    shadow_candidate = evaluate_regime_router_research(
                        c15, c30, c60, diagnostics=shadow_diagnostics,
                    )
                else:
                    shadow_candidate = None
                    shadow_diagnostics.append("SHADOW_ROUTER_QUARANTINED_AFTER_NEGATIVE_HISTORICAL_EXPECTANCY")
                if shadow_candidate is not None:
                    funnel["shadow_regime_router_candidates"] = (
                        funnel.get("shadow_regime_router_candidates", 0) + 1
                    )
                    shadow_regime_candidates.append(
                        f"{contract.market_symbol}:{shadow_candidate.side}/"
                        f"{shadow_candidate.setup_type}/{shadow_candidate.timeframe}"
                        f"/ref={shadow_candidate.entry_reference:.8g}/SL={shadow_candidate.stop:.8g}"
                        f"/TP1={shadow_candidate.targets[0]:.8g}"
                    )
                    # A fallback is not useful unless its outcomes can be
                    # measured. Record it in the isolated shadow engine bucket
                    # only after the same fresh-quote and friction checks used
                    # by the primary path. It never reaches the publisher.
                    try:
                        shadow_entry_time = _candidate_entry_boundary(shadow_candidate, c15, c30)
                        shadow_max_age = 20 * 60 if shadow_candidate.timeframe == "15m" else 35 * 60
                        if not 0 <= int(now) - shadow_entry_time <= shadow_max_age:
                            raise ValueError("shadow candidate timeframe candle is stale")
                        shadow_book = await client.get_orderbook(contract.market_symbol)
                        if not orderbook_is_fresh(
                            shadow_book, now=time.time(), max_age_seconds=15,
                        ):
                            raise ValueError("shadow order book stale or untimestamped")
                        shadow_bid, shadow_ask = best_executable_quotes(shadow_book)
                        if shadow_bid is None or shadow_ask is None:
                            raise ValueError("shadow order book has no executable two-sided quote")
                        shadow_mid = (shadow_bid + shadow_ask) / 2
                        shadow_spread = (shadow_ask - shadow_bid) / shadow_mid * 100
                        if shadow_spread > settings.scanner_max_spread_pct:
                            raise ValueError("shadow spread exceeds configured safety ceiling")
                        shadow_levels = _rebase_candidate_to_orderbook(
                            shadow_candidate, shadow_bid, shadow_ask,
                        )
                        if shadow_levels is None:
                            raise ValueError("shadow candidate failed executable-entry or net-RR validation")
                        shadow_entry, shadow_stop, shadow_targets = shadow_levels
                        inserted = ledger.record_signal(
                            symbol=contract.market_symbol,
                            side=shadow_candidate.side,
                            setup_type=f"MAGIC_CAT_SHADOW_{shadow_candidate.setup_type}_{shadow_candidate.timeframe.upper()}",
                            signal_time=shadow_entry_time,
                            entry=shadow_entry,
                            stop=shadow_stop,
                            targets=shadow_targets,
                            timeframe=shadow_candidate.timeframe,
                        )
                        if inserted:
                            funnel["shadow_paper_records"] = (
                                funnel.get("shadow_paper_records", 0) + 1
                            )
                    except Exception as exc:
                        reason = f"SHADOW_PAPER_ENTRY_REJECTED:{str(exc)[:120]}"
                        shadow_regime_rejections[reason] = shadow_regime_rejections.get(reason, 0) + 1
                else:
                    funnel["shadow_regime_router_rejections"] = (
                        funnel.get("shadow_regime_router_rejections", 0) + 1
                    )
                    _record_rejection_counts(shadow_regime_rejections, shadow_diagnostics)
            return paper_only_text if include_unapproved else None
        funnel["strategy_candidates"] = funnel.get("strategy_candidates", 0) + 1
        # Gold macro direction was applied independently to every timeframe
        # candidate above; a conflicting 15m candidate does not veto a valid 30m one.
        # Refresh the quote after candle analysis; the earlier quote was only
        # for universe screening and may be stale by signal-construction time.
        try:
            fresh_book = await client.get_orderbook(contract.market_symbol)
            funnel["orderbooks_ok"] = funnel.get("orderbooks_ok", 0) + 1
            if not orderbook_is_fresh(fresh_book, now=time.time(), max_age_seconds=15):
                funnel["stale_final_orderbooks"] = funnel.get("stale_final_orderbooks", 0) + 1
                rejection_counts["FINAL_ORDERBOOK_STALE_OR_UNTIMESTAMPED"] = rejection_counts.get(
                    "FINAL_ORDERBOOK_STALE_OR_UNTIMESTAMPED", 0
                ) + 1
                return None
            fresh_bid, fresh_ask = best_executable_quotes(fresh_book)
        except Exception:
            funnel["orderbook_errors"] = funnel.get("orderbook_errors", 0) + 1
            funnel["quote_refresh_failures"] = funnel.get("quote_refresh_failures", 0) + 1
            rejection_counts["FINAL_ORDERBOOK_REFRESH_FAILED"] = rejection_counts.get("FINAL_ORDERBOOK_REFRESH_FAILED", 0) + 1
            return None
        if fresh_bid is None or fresh_ask is None:
            funnel["quote_missing"] = funnel.get("quote_missing", 0) + 1
        if fresh_bid is not None and fresh_ask is not None and fresh_bid > 0 and fresh_ask <= fresh_bid:
            funnel["crossed_books"] = funnel.get("crossed_books", 0) + 1
        if fresh_bid is None or fresh_ask is None or fresh_bid <= 0 or fresh_ask <= fresh_bid:
            funnel["quote_invalid"] = funnel.get("quote_invalid", 0) + 1
            rejection_counts["FINAL_ORDERBOOK_INVALID"] = rejection_counts.get("FINAL_ORDERBOOK_INVALID", 0) + 1
            return None
        fresh_mid = (fresh_bid + fresh_ask) / 2
        fresh_spread_pct = (fresh_ask - fresh_bid) / fresh_mid * 100
        if fresh_spread_pct > settings.scanner_max_spread_pct:
            funnel["spread_too_wide"] = funnel.get("spread_too_wide", 0) + 1
            funnel["wide_final_spread"] = funnel.get("wide_final_spread", 0) + 1
            rejection_counts["FINAL_SPREAD_TOO_WIDE"] = rejection_counts.get("FINAL_SPREAD_TOO_WIDE", 0) + 1
            return None
        funnel["spread_eligible"] = funnel.get("spread_eligible", 0) + 1
        candidate_options = (
            gold_candidates if is_gold else
            ([candidate] if candidate is not None else []) + adaptive_candidates
        )
        rebased = None
        selected_candidate = None
        entry_time = None
        for candidate_option in candidate_options:
            trial = _rebase_candidate_to_orderbook(candidate_option, fresh_bid, fresh_ask)
            if trial is None:
                continue
            trial_entry_time = _candidate_entry_boundary(candidate_option, c15, c30)
            trial_max_age = 20 * 60 if candidate_option.timeframe == "15m" else 35 * 60
            if not 0 <= int(now) - trial_entry_time <= trial_max_age:
                rejection_counts["STALE_CANDIDATE_TIMEFRAME_CANDLE"] = rejection_counts.get(
                    "STALE_CANDIDATE_TIMEFRAME_CANDLE", 0
                ) + 1
                continue
            trial_entry, _, trial_targets = trial
            if not is_gold and not _crypto_targets_within_bands(
                trial_entry, candidate_option.side, trial_targets,
            ):
                rejection_counts["FINAL_EXECUTABLE_TARGET_ORDER_INVALID"] = rejection_counts.get(
                    "FINAL_EXECUTABLE_TARGET_ORDER_INVALID", 0
                ) + 1
                continue
            selected_candidate = candidate_option
            rebased = trial
            entry_time = trial_entry_time
            break
        if rebased is None or selected_candidate is None:
            funnel["entry_rejections"] = funnel.get("entry_rejections", 0) + 1
            rejection_counts["ALL_CANDIDATE_OPTIONS_FAILED_EXECUTABLE_VALIDATION"] = (
                rejection_counts.get("ALL_CANDIDATE_OPTIONS_FAILED_EXECUTABLE_VALIDATION", 0) + 1
            )
            return None
        candidate = selected_candidate
        entry, stop, targets = rebased
        if not is_gold and not _crypto_targets_within_bands(entry, candidate.side, targets):
            funnel["entry_rejections"] = funnel.get("entry_rejections", 0) + 1
            rejection_counts["FINAL_EXECUTABLE_TARGET_ORDER_INVALID"] = rejection_counts.get(
                "FINAL_EXECUTABLE_TARGET_ORDER_INVALID", 0
            ) + 1
            return None
        gold_order_type = None
        gold_spread_bps = None
        if is_gold:
            instruction = choose_gold_entry_instruction(candidate.side, fresh_bid, fresh_ask)
            if instruction is None:
                funnel["entry_rejections"] = funnel.get("entry_rejections", 0) + 1
                rejection_counts["GOLD_ENTRY_INSTRUCTION_INVALID"] = rejection_counts.get("GOLD_ENTRY_INSTRUCTION_INVALID", 0) + 1
                return None
            gold_order_type, instructed_price, gold_spread_bps = instruction
            # The instruction price must match the executable quote used by
            # paper validation. LIMIT means a marketable, price-capped limit.
            if abs(instructed_price - entry) > max(1e-12, entry * 1e-9):
                rejection_counts["GOLD_ENTRY_INSTRUCTION_PRICE_MISMATCH"] = rejection_counts.get("GOLD_ENTRY_INSTRUCTION_PRICE_MISMATCH", 0) + 1
                return None
        # Anchor paper evaluation after the latest closed 15m candle used by
        # the live decision, even when the underlying setup is 30m.
        paper_entry_time = entry_time if entry_time is not None else _candidate_entry_boundary(candidate, c15, c30)
        signal_candle_time = _signal_candle_label(paper_entry_time)
        inserted = ledger.record_signal(
            symbol=contract.market_symbol,
            side=candidate.side,
            setup_type=(f"{candidate.setup_type}_{candidate.timeframe.upper()}_{gold_order_type}" if is_gold else f"{candidate.setup_type}_{candidate.timeframe.upper()}"),
            signal_time=paper_entry_time,
            entry=entry,
            stop=stop,
            targets=targets,
            timeframe=candidate.timeframe,
        )
        if inserted:
            funnel["paper_records"] = funnel.get("paper_records", 0) + 1
        signal_text = (
            f"{contract.market_symbol} | {candidate.side}\n"
            f"Entry (order book): {entry:.8g}\n"
            + (f"Entry order: {gold_order_type} | spread: {gold_spread_bps:.2f} bps"
               + (" | price-capped marketable limit" if gold_order_type == "LIMIT" else " | immediate market")
               + f" | price: {entry:.8g}\n" if is_gold else "")
            + f"SL: {stop:.8g}\n"
            f"TP1/2/3: " + " / ".join(f"{p:.8g}" for p in targets) + "\n"
            f"Setup: {candidate.setup_type} | TF: {candidate.timeframe}\n"
            + (f"Gold session (Tehran): {session_context(now)['active_label']}\n" if is_gold else "")
            + (f"Gold macro: {macro.bias} | {macro.status} | {macro.event_name}\n" if macro is not None else "")
            + f"Signal candle: {signal_candle_time}"
        )
        # Keep unvalidated candidates in the private paper ledger, but do not
        # expose them as actionable panel results or channel signals.
        if _channel_signal_approved(signal_text):
            return signal_text
        if include_unapproved:
            return (
                "🧪 PAPER ONLY — نامزد تأییدنشده؛ انتشار زنده قفل است.\n"
                "این مورد صرفاً برای بررسی در پنل است و توصیه ورود نیست.\n\n"
                + signal_text
            )
        return None

    if smart:
        results, smart_batches = await _evaluate_ranked_batches(selected, evaluate, batch_size=15)
        funnel["smart_batches"] = smart_batches
        funnel["smart_fallback_expansions"] = max(0, smart_batches - 1)
        funnel["smart_candidates_considered"] = len(results)
    else:
        results = await asyncio.gather(*(evaluate(c) for c in selected), return_exceptions=True)
    # Candidate.score is a legacy constant, not a calibrated or discriminating
    # measure. Preserve the already-ranked market-quality order instead of
    # pretending every setup has a distinct 90/100 signal-strength score.
    signals = [
        item for item in results
        if isinstance(item, str)
    ]
    if smart:
        # Discovery order is the candidate priority. Return only the highest
        # ranked symbol that also passes the full independent setup/entry checks.
        signals = signals[:1]
    evaluation_failures = [
        (contract.market_symbol, str(result)[:180])
        for contract, result in zip(selected, results)
        if isinstance(result, Exception)
    ]
    errors = len(evaluation_failures)
    for symbol, error in evaluation_failures:
        log.error("Market analysis failed for %s: %s", symbol, error)
    if smart and signals:
        summary = "بهترین ارزِ واجد ستاپ از میان نامزدهای رتبه‌بندی‌شده (یک نتیجه؛ رتبه کشف به‌تنهایی سیگنال نیست):\n\n" + "\n\n".join(signals)
    elif not signals:
        if errors:
            summary = (
                f"اسکن کامل و قابل نتیجه‌گیری نبود: {errors} نماد با خطای داده/تحلیل مواجه شد.\n"
                "این چرخه به‌عنوان «بدون سیگنال» ثبت نمی‌شود؛ نمادهای خطادار باید در چرخه بعد دوباره بررسی شوند."
            )
        elif funnel.get("paper_records", 0):
            summary = (
                f"اسکن {len(selected)} نماد انجام شد؛ {funnel['paper_records']} نامزد فقط در دفتر Paper ثبت شد.\n"
                "نامزدها تا عبور از اعتبارسنجی مستقل در حالت آزمایشی می‌مانند و هنوز مجوز انتشار زنده ندارند."
            )
        else:
            summary = (
                f"اسکن {len(selected)} نماد واجد شرایط با داده سالم انجام شد؛ در این چرخه ستاپی که تمام شروط ساختار، ورود و هزینه را پاس کند تأیید نشد.\n"
                "این نتیجه خطای نرم‌افزاری نیست؛ پایش در چرخه بعد ادامه می‌یابد."
            )
    else:
        summary = "نتیجه اسکن آزمایشی (بدون انتشار):\n\n" + "\n\n".join(signals)
    if missing_symbols:
        summary += "\nنمادهای در دسترس نبودند: " + ", ".join(sorted(missing_symbols))
    if rejection_counts:
        top_reasons = sorted(rejection_counts.items(), key=lambda item: (-item[1], item[0]))[:10]
        summary += "\nدلایل اصلی رد سیگنال: " + " | ".join(
            f"{reason}={count}" for reason, count in top_reasons
        )
    if adaptive_shadow_candidates:
        summary += "\nنامزدهای چندموتوره کت جادویی (Paper-only؛ بدون انتشار): " + " | ".join(adaptive_shadow_candidates[:12])
    if adaptive_shadow_rejections:
        top_adaptive = sorted(adaptive_shadow_rejections.items(), key=lambda item: (-item[1], item[0]))[:6]
        summary += "\nدلایل رد موتور چندموتوره آزمایشی: " + " | ".join(
            f"{reason}={count}" for reason, count in top_adaptive
        )
    if shadow_regime_candidates:
        summary += "\nنامزدهای سایه کت جادویی (فقط تحقیق؛ بدون انتشار): " + " | ".join(shadow_regime_candidates[:12])
    if shadow_regime_rejections:
        top_shadow = sorted(shadow_regime_rejections.items(), key=lambda item: (-item[1], item[0]))[:6]
        summary += "\nدلایل رد یا عدم ثبت Paper موتور جایگزین: " + " | ".join(
            f"{reason}={count}" for reason, count in top_shadow
        )
    if gold_shadow_candidates:
        summary += "\nنامزدهای جایگزین طلا (فقط تحقیق؛ بدون انتشار): " + " | ".join(gold_shadow_candidates[:8])
    if gold_shadow_rejections:
        top_gold_shadow = sorted(gold_shadow_rejections.items(), key=lambda item: (-item[1], item[0]))[:6]
        summary += "\nدلایل رد/عدم ثبت موتور جایگزین طلا: " + " | ".join(
            f"{reason}={count}" for reason, count in top_gold_shadow
        )
    summary += _universe_priority_line(ranked_priority)
    if discovery_priority:
        summary += "\nرتبه‌بندی کشف روند (امتیاز/جهت/پوشش): " + " | ".join(
            f"{item.contract.market_symbol}:{item.score:.1f}/{item.direction}/{item.coverage:.0%}"
            for item in _unique_discovery_candidates(discovery_priority)[:10]
        )
        summary += _discovery_components_line(discovery_priority)
    summary += "\nمراحل اسکن: " + _scan_funnel_line(funnel)
    summary += (
        f"\n\nنمادهای بررسی‌شده: {len(selected)}"
        f" | خطاهای دفتر سفارش نهایی: {funnel.get('orderbook_errors', 0)}"
        f" | خطاهای کندل/تحلیل: {errors}"
        "\nدفتر سفارش فقط پس از کشف ستاپ واقعی و برای اعتبارسنجی قیمت اجرایی دریافت شد."
    )
    if manual_structure_reports:
        summary += "\n\n" + "\n\n".join(
            manual_structure_reports[symbol] for symbol in sorted(manual_structure_reports)
        )
    if evaluation_failures:
        summary += "\nخطای تحلیل: " + " | ".join(
            f"{symbol}: {error}" for symbol, error in evaluation_failures[:3]
        )
    return signals, summary


async def _scan(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        if update.effective_message:
            await update.effective_message.reply_text("این بخش فقط برای مدیر ربات فعال است.")
        return
    message = update.effective_message
    if not message:
        return
    await message.reply_text("در حال دریافت داده‌های بازار و بررسی ستاپ‌ها...")
    try:
        _, summary = await _scan_market()
        await message.reply_text(summary[:4000])
    except Exception:
        log.exception("Telegram market scan failed")
        await message.reply_text("اسکن ناموفق بود؛ داده صرافی یا اتصال را بررسی کنید. جزئیات در لاگ سرور ثبت شد.")


def _paper_report_text(report: dict) -> str:
    mean = report["mean_net_return_pct"]
    mean_text = "هنوز داده بسته‌شده‌ای نیست" if mean is None else f"{mean:+.4f}%"
    by_symbol = report.get("by_symbol", {})
    gold_lines = []
    for symbol in ("XAUUSDT", "PAXGUSDT"):
        item = by_symbol.get(symbol)
        if item:
            avg = "—" if item["mean_net_return_pct"] is None else f"{item['mean_net_return_pct']:+.4f}%"
            gold_lines.append(
                f"{symbol}: باز {item['open']} | TP {item['tp']} | SL {item['sl']} | میانگین {avg}"
            )
    gold_section = "\n".join(gold_lines) if gold_lines else "هنوز معامله آزمایشی برای طلا ثبت نشده است."
    stop_lines = [
        f"{reason}: {item['count']} | MFE میانگین {item['avg_mfe_r']:.2f}R | MAE میانگین {item['avg_mae_r']:.2f}R"
        for reason, item in report.get("stop_diagnostics", {}).items()
    ]
    stop_section = "\n".join(stop_lines) if stop_lines else "هنوز استاپی برای تحلیل ثبت نشده است."
    engine_labels = (
        ("live", "کت جادویی"),
        ("gold", "طلا"),
        ("gold_shadow", "طلا · موتور جایگزین پژوهشی"),
        ("super_risky", "سوپرریسکی 🔥"),
        ("magic_cat_shadow", "کت جادویی · موتور جایگزین پژوهشی"),
    )
    engine_lines = []
    for key, label in engine_labels:
        item = report.get("by_strategy", {}).get(key)
        if not item:
            continue
        average = item.get("mean_net_return_pct")
        average_text = "—" if average is None else f"{average:+.4f}%"
        engine_lines.append(
            f"{label}: باز {item['open']} | TP {item['tp']} | SL {item['sl']} | "
            f"بسته {item['closed']} | میانگین {average_text}"
        )
    engine_section = "\n".join(engine_lines) if engine_lines else "هنوز معامله‌ای برای موتورهای مستقل ثبت نشده است."
    return (
        "📊 گزارش معاملات آزمایشی Hamir Sniper\n"
        f"باز: {report['open']} | TP: {report['tp']} | SL: {report['sl']}\n"
        f"خروج مثبت: {report['net_positive']} | خروج منفی: {report['net_negative']}\n"
        f"میانگین بازده خالص معاملات بسته‌شده: {mean_text}\n"
        f"گپ استاپ: {report['stop_gaps']} | برخورد هم‌زمان SL/TP: {report['same_bar_collisions']}\n"
        "تفکیک عملکرد موتورها:\n" + engine_section + "\n"
        "علت‌یابی استاپ و MFE/MAE:\n" + stop_section + "\n"
        "🥇 گزارش اختصاصی طلا:\n" + gold_section + "\n"
        "این گزارش paper است؛ سفارش واقعی ارسال نمی‌شود."
    )

async def _report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_admin(update):
        if update.effective_message:
            await update.effective_message.reply_text("این گزارش فقط برای مدیر ربات فعال است.")
        return
    if update.effective_message:
        report = PaperLedger(os.getenv("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3")).report()
        await update.effective_message.reply_text(_paper_report_text(report))


async def _button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()
    if query.data == "status":
        await query.message.reply_text(await _status_text())
    elif query.data == "report":
        if not _is_admin(update):
            await query.message.reply_text("این گزارش فقط برای مدیر ربات فعال است.")
            return
        report = PaperLedger(os.getenv("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3")).report()
        await query.message.reply_text(_paper_report_text(report))
    elif query.data == "scan":
        if not _is_admin(update):
            await query.message.reply_text("این بخش فقط برای مدیر ربات فعال است.")
            return
        await query.message.reply_text("اسکن شروع شد...")
        try:
            _, summary = await _scan_market()
            await query.message.reply_text(summary[:4000])
        except Exception:
            log.exception("Telegram callback scan failed")
            await query.message.reply_text("اسکن ناموفق بود؛ لاگ سرور را بررسی کنید.")




async def _webapp_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle commands sent by the Telegram Mini App; admin-check every privileged action."""
    message = update.effective_message
    if not message or not message.web_app_data:
        return
    if not _is_admin(update):
        await message.reply_text("این بخش فقط برای مدیر ربات فعال است.")
        return
    try:
        payload = json.loads(message.web_app_data.data)
    except (TypeError, ValueError):
        await message.reply_text("درخواست پنل معتبر نیست.")
        return
    action = payload.get("action") if isinstance(payload, dict) else None
    if action == "status":
        await message.reply_text(await _status_text())
    elif action == "report":
        await _report(update, context)
    elif action == "scan":
        symbols = payload.get("symbols")
        if symbols is not None and (not isinstance(symbols, list) or not all(isinstance(x, str) for x in symbols)):
            await message.reply_text("فهرست نمادهای پنل معتبر نیست.")
            return
        await message.reply_text("درخواست اسکن از پنل دریافت شد؛ در حال بررسی بازار...")
        try:
            smart_scan = payload.get("mode") == "smart"
            _, summary = await _scan_market(
                symbols, smart=smart_scan, engine="crypto" if smart_scan else None,
                include_unapproved=True,
            )
            await message.reply_text(summary[:4000])
        except Exception:
            log.exception("Telegram Mini App scan failed")
            await message.reply_text("اسکن ناموفق بود؛ داده صرافی یا اتصال را بررسی کنید.")
    elif action == "gold_scan":
        await message.reply_text("موتور اختصاصی طلا و بررسی خبرهای اقتصادی در حال اجراست...")
        try:
            _, summary = await _scan_market(["XAUUSDT", "PAXGUSDT"])
            await message.reply_text(summary[:4000])
        except Exception:
            log.exception("Telegram Mini App gold scan failed")
            await message.reply_text("اسکن طلا ناموفق بود؛ اتصال داده یا تقویم خبری را بررسی کنید.")
    elif action == "super_risky_scan":
        await message.reply_text(
            "موتور سوپرریسکی در حال حاضر فقط در مرحله تحقیق و تست کاغذی است؛ "
            "تا تکمیل داده ۵دقیقه‌ای، تأیید مارجین نگهداری صرافی و بک‌تست مستقل، "
            "سیگنال یا لوریج ۳۰ تا ۵۰ صادر نمی‌کند."
        )
    else:
        await message.reply_text("این عملیات در نسخه فعلی پنل پشتیبانی نمی‌شود.")


async def _scan_super_risky_market(selected_symbols: list[str] | None = None) -> tuple[list[str], str]:
    """Run isolated 5m research; validate order books only after a setup appears."""
    limits = httpx.Limits(max_connections=12, max_keepalive_connections=12)
    async with httpx.AsyncClient(timeout=8.0, limits=limits) as http_client:
        return await _scan_super_risky_market_with_http_client(
            selected_symbols, http_client=http_client,
        )


async def _scan_super_risky_market_with_http_client(
    selected_symbols: list[str] | None = None, *, http_client,
) -> tuple[list[str], str]:
    client = TheTrueTradeClient(
        base_url=settings.t3_api_base_url,
        api_key=settings.t3_api_key,
        api_secret=settings.t3_api_secret,
        http_client=http_client,
        timeout=8.0,
        request_interval=0.10,
    )
    now = int(time.time())
    contracts = await client.get_contracts()
    requested = normalize_requested_symbols(selected_symbols)
    contracts = [
        item for item in contracts
        if item.market_symbol not in {"XAUUSDT", "PAXGUSDT"}
        and (requested is None or item.market_symbol.upper() in requested)
    ]
    # Candle patterns are inexpensive to evaluate. Fetch a fresh executable
    # book only for a symbol that actually forms a valid 5m candidate.
    universe = sorted(
        (item for item in contracts if item.last_price and item.last_price > 0
         and item.target_volume and item.target_volume > 0),
        key=lambda item: item.target_volume or 0,
        reverse=True,
    )[:MAX_SCAN_SYMBOLS]
    semaphore = asyncio.Semaphore(6)
    ledger = PaperLedger(os.getenv("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3"))
    signals: list[str] = []
    rejected: dict[str, int] = {}

    def reject(reason: str) -> None:
        rejected[reason] = rejected.get(reason, 0) + 1

    async def evaluate(contract) -> str | None:
        async with semaphore:
            try:
                raw = await client.get_candles(
                    contract.market_symbol, "5", now - 5 * 60 * 260, now, 260
                )
                candles = client.closed_candles(raw, "5", now)
                client.validate_candle_series(candles, "5", minimum=220)
                # Advance already-open 5m paper positions before looking for a new setup.
                ledger.process_candles(
                    contract.market_symbol, candles, timeframe="5m",
                    no_follow_through_bars=3, no_follow_through_mfe_r=0.25,
                    protect_profit_after_r=0.75,
                )
                candidate = evaluate_super_risky_5m(
                    candles,
                    asof_timestamp=now,
                    maintenance_margin_rate=contract.maintenance_margin_rate,
                    contract_max_leverage=contract.max_leverage,
                    round_trip_cost_bps=10.0,
                )
                if candidate is None:
                    reject("NO_VALID_5M_SWEEP_RECLAIM")
                    return None
                book = await client.get_orderbook(contract.market_symbol)
                if not orderbook_is_fresh(book, now=time.time(), max_age_seconds=15):
                    reject("STALE_OR_UNTIMESTAMPED_ORDERBOOK")
                    return None
                bid, ask = best_executable_quotes(book)
                if bid is None or ask is None:
                    reject("NO_EXECUTABLE_TWO_SIDED_QUOTE")
                    return None
                entry = ask if candidate.side == "LONG" else bid
                original_risk = (
                    candidate.entry_reference - candidate.stop
                    if candidate.side == "LONG"
                    else candidate.stop - candidate.entry_reference
                )
                if original_risk <= 0 or abs(entry - candidate.entry_reference) > 0.20 * original_risk:
                    reject("ENTRY_DRIFT_EXCEEDED")
                    return None
                stop, target = candidate.stop, candidate.target
                valid = stop < entry < target if candidate.side == "LONG" else stop > entry > target
                risk = abs(entry - stop)
                reward = abs(target - entry)
                if not valid or risk <= 0 or risk >= entry * 0.02:
                    reject("INVALID_EXECUTABLE_LEVELS")
                    return None
                midpoint = (ask + bid) / 2
                live_spread_pct = (ask - bid) / midpoint * 100
                if live_spread_pct > settings.scanner_max_spread_pct:
                    reject("LIVE_SPREAD_ABOVE_CONFIGURED_LIMIT")
                    return None
                friction = (ask - bid) / midpoint + 10.0 / 10000
                net_rr = (reward / entry - friction) / (risk / entry + friction)
                if net_rr < 1.0:
                    reject("NET_RR_BELOW_1R_AFTER_SPREAD_AND_COSTS")
                    return None
                signal_time = int(candles[-1].timestamp) + 300
                inserted = ledger.record_signal(
                    symbol=contract.market_symbol,
                    side=candidate.side,
                    setup_type=candidate.setup_type,
                    signal_time=signal_time,
                    entry=entry,
                    stop=stop,
                    targets=(target, target, target),
                    timeframe="5m",
                )
                if not inserted:
                    reject("DUPLICATE_PAPER_SIGNAL")
                    return None
                leverage = f"\nاهرم محاسباتی محافظه‌کارانه: {candidate.leverage}x" if candidate.leverage else "\nاهرم: اعلام نمی‌شود؛ داده معتبر MMR/حداکثر اهرم کافی نیست."
                return (
                    f"{contract.market_symbol} | {candidate.side}\n"
                    f"Entry (order book): {entry:.10g}\n"
                    f"SL: {stop:.10g}\n"
                    f"TP1/2/3: {target:.10g} / {target:.10g} / {target:.10g}\n"
                    f"Setup: {candidate.setup_type} | TF: 5m\n"
                    f"Signal candle: {_signal_candle_label(signal_time)}\n"
                    f"Net RR after spread and costs: {net_rr:.2f}R\n"
                    f"{leverage}\nشناسه: {contract.market_symbol}:{candidate.side}:{signal_time}:5m"
                )
            except Exception as exc:
                reject(f"DATA_OR_VALIDATION_ERROR:{type(exc).__name__}")
                log.warning("Super-Risky 5m candidate rejected for %s: %s", contract.market_symbol, str(exc)[:180])
                return None

    results = await asyncio.gather(*(evaluate(item) for item in universe))
    signals = [item for item in results if item]
    summary = (
        f"موتور مستقل ۵ دقیقه‌ای بررسی شد. قراردادهای واجد شرایط: {len(universe)} | "
        f"ستاپ‌های ثبت‌شده آزمایشی: {len(signals)} | "
        "انتشار عمومی و معامله واقعی غیرفعال است.\n"
        "دلایل رد: " + (", ".join(f"{key}={value}" for key, value in sorted(rejected.items())) or "بدون رد")
    )
    return signals, summary


def _strategy_display_name(setup: str, symbol: str) -> str:
    """Return a short user-facing engine label without exposing research internals."""
    normalized = str(setup or "").upper()
    asset = str(symbol or "").upper()
    if asset in {"XAUUSDT", "PAXGUSDT"} or normalized.startswith("GOLD_"):
        return "طلا"
    if "SP2L" in normalized:
        return "SP2L"
    if normalized.startswith("M5_") or "SUPER_RISKY" in normalized:
        return "سوپرریسکی"
    return "کت جادویی"


def _format_channel_signal(signal: str) -> str:
    lines = signal.splitlines()
    first = lines[0].split("|", 1) if lines else ["UNKNOWN", "UNKNOWN"]
    symbol = first[0].strip().upper()
    side = first[1].strip().upper() if len(first) > 1 else "UNKNOWN"
    values: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            values[key.strip()] = value.strip()
    strategy_name = _strategy_display_name(values.get("Setup", ""), symbol)
    if symbol not in {"XAUUSDT", "PAXGUSDT"}:
        strategy_line = f"Strategy: {strategy_name}\n"
        if "Setup:" in signal:
            signal = signal.replace("Setup:", strategy_line + "Setup:", 1)
        else:
            signal = signal + "\n" + strategy_line.rstrip()
        return "🎯 Hamir Sniper | سیگنال ارز دیجیتال\n\n" + signal
    instrument = "انس طلا (XAUUSDT)" if symbol == "XAUUSDT" else "طلای پشتوانه‌دار PAXG (PAXGUSDT)"
    direction = "خرید (LONG)" if side == "LONG" else "فروش (SHORT)"
    return (
        "🟡 HAMIR SNIPER | سیگنال تخصصی طلا\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🥇 نماد: {instrument}\n"
        f"📍 جهت: {direction}\n"
        f"⏱ استراتژی: {strategy_name} · ستاپ: {values.get('Setup', 'نامشخص')}\n"
        f"🌍 سشن بازار (تهران): {values.get('Gold session (Tehran)', 'نامشخص')}\n"
        f"🧭 ارزیابی خبر: {values.get('Gold macro', 'تقویم خبری تأییدشده در دسترس نیست')}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🎯 ورود معتبر در لحظه صدور: {values.get('Entry (order book)', 'نامشخص')}\n"
        f"🛑 حد ضرر: {values.get('SL', 'نامشخص')}\n"
        f"🏁 تارگت‌ها: {values.get('TP1/2/3', 'نامشخص')}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🕒 زمان کندل سیگنال: {values.get('Signal candle', 'نامشخص')}\n"
        "⚠️ ورود فقط تا زمانی معتبر است که قیمت اجرایی، اسپرد و ساختار بازار تغییر نکرده باشند.\n"
        "این پیام توصیه مالی یا تضمین اجرای سفارش نیست."
    )


async def _channel_publisher(app: Application) -> None:
    """Periodic publisher; disabled by default and deduplicated per closed 15m bar."""
    if not _channel_publishing_enabled() or not settings.telegram_channel_id:
        log.warning("Telegram channel publishing locked: master flag, channel ID, and at least one approved engine are required")
        return
    log.info("Telegram channel publisher started")
    while True:
        try:
            signals, _ = await _scan_market()
            if engine_release_approved("super_risky"):
                risky_signals, _ = await _scan_super_risky_market()
                signals.extend(risky_signals)
            for signal in signals:
                if not _channel_signal_approved(signal):
                    continue
                lines = signal.splitlines()
                symbol_side = lines[0].strip() if lines else signal[:80]
                candle_line = next((line for line in lines if line.startswith("Signal candle:")), "")
                key = f"{symbol_side}|{candle_line}"
                if key in _published_signal_keys:
                    continue
                await app.bot.send_message(
                    chat_id=settings.telegram_channel_id,
                    text=_format_channel_signal(signal),
                    disable_web_page_preview=True,
                )
                _published_signal_keys.add(key)
                if len(_published_signal_keys) > 5000:
                    _published_signal_keys.clear()
                    _published_signal_keys.add(key)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Channel scan/publish cycle failed")
        await asyncio.sleep(PUBLISH_INTERVAL_SECONDS)


async def _post_init(app: Application) -> None:
    global _publisher_task
    if _channel_publishing_enabled() and settings.telegram_channel_id:
        _publisher_task = asyncio.create_task(_channel_publisher(app))
    else:
        log.info("Channel publisher remains locked; requires master flag, channel ID, and an approved engine-specific gate")


async def _post_shutdown(app: Application) -> None:
    global _publisher_task
    if _publisher_task is not None:
        _publisher_task.cancel()
        try:
            await _publisher_task
        except asyncio.CancelledError:
            pass
        _publisher_task = None


def build_application() -> Application:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to run the Telegram bot")
    app = (Application.builder().token(settings.telegram_bot_token)
           .post_init(_post_init).post_shutdown(_post_shutdown).build())
    app.add_handler(CommandHandler("start", _start))
    app.add_handler(CommandHandler("status", _status))
    app.add_handler(CommandHandler("scan", _scan))
    app.add_handler(CommandHandler("report", _report))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, _webapp_data))
    app.add_handler(CallbackQueryHandler(_button))
    return app


def main() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    build_application().run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
