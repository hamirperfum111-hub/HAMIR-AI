"""Evidence-led, rule-based advice for open crypto and gold signals.

Advice is informational only: it never changes exchange orders or trade levels.
No numeric target-hit probabilities are emitted until they are calibrated on
a sufficiently large, untouched forward sample.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class TradeAdvice:
    code: str
    severity: str
    text: str
    fingerprint: str


def _aligned_momentum(candles, side: str) -> bool:
    if len(candles) < 4:
        return False
    closes = [float(item.close) for item in candles[-4:]]
    moves = [right - left for left, right in zip(closes, closes[1:])]
    aligned = sum(move > 0 for move in moves) if side == "LONG" else sum(move < 0 for move in moves)
    return aligned >= 2 and (closes[-1] > closes[0] if side == "LONG" else closes[-1] < closes[0])


def _structure_broken(candles, side: str) -> bool:
    if len(candles) < 7:
        return False
    recent = candles[-7:-1]
    last = candles[-1]
    if side == "LONG":
        return float(last.close) < min(float(bar.low) for bar in recent)
    return float(last.close) > max(float(bar.high) for bar in recent)



def _next_liquidity_level(candles, side: str, current_price: float) -> float | None:
    """Find the nearest confirmed two-sided swing level beyond the live price."""
    window = candles[-40:]
    levels = []
    for index in range(2, len(window) - 2):
        bar = window[index]
        if side == "LONG":
            level = float(bar.high)
            if (
                level > current_price
                and level > float(window[index - 1].high)
                and level > float(window[index - 2].high)
                and level > float(window[index + 1].high)
                and level > float(window[index + 2].high)
            ):
                levels.append(level)
        else:
            level = float(bar.low)
            if (
                level < current_price
                and level < float(window[index - 1].low)
                and level < float(window[index - 2].low)
                and level < float(window[index + 1].low)
                and level < float(window[index + 2].low)
            ):
                levels.append(level)
    if not levels:
        return None
    return min(levels) if side == "LONG" else max(levels)


def build_trade_advice(trade: dict, current_price: float, candles) -> TradeAdvice | None:
    """Return only material, price-triggered advice for one open signal."""
    side = str(trade.get("side", "")).upper()
    if side not in {"LONG", "SHORT"} or not isfinite(current_price) or current_price <= 0:
        return None
    try:
        entry = float(trade["entry"])
        stop = float(trade["stop"])
        targets = tuple(float(trade[f"tp{i}"]) for i in range(1, 4))
        stage = int(trade.get("target_stage") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if entry <= 0 or stop <= 0 or not candles:
        return None
    risk = entry - stop if side == "LONG" else stop - entry
    if risk <= 0:
        return None
    direction = 1.0 if side == "LONG" else -1.0
    target_r = tuple(direction * (target - entry) / risk for target in targets)
    if not all(isfinite(value) and value > 0 for value in target_r) or not (target_r[0] < target_r[1] < target_r[2]):
        return None
    progress_r = direction * (current_price - entry) / risk
    distance_to_stop_r = direction * (current_price - stop) / risk
    momentum = _aligned_momentum(candles, side)
    broken = _structure_broken(candles, side)
    symbol = str(trade.get("symbol", "نماد")).upper()
    market = "طلا" if symbol in {"XAUUSDT", "PAXGUSDT"} else "کریپتو"

    if distance_to_stop_r <= 0:
        code = "STOP_BREACHED"
        message = (
            f"🚨 هشدار ضروری {market} | {symbol}\n"
            f"قیمت اجرایی از حد ضرر ثبت‌شده عبور کرده است. قیمت فعلی: {current_price:.10g}\n"
            "سناریوی اولیه دیگر معتبر نیست؛ وضعیت خروج را فوراً بررسی کن. این هشدار سفارش خودکار ارسال نمی‌کند."
        )
        return TradeAdvice(code, "critical", message, f"{code}:{side}")

    touched = [
        index + 1 for index, target in enumerate(targets)
        if direction * (current_price - target) >= 0
    ]
    newly_touched = [level for level in touched if level > stage]
    if newly_touched:
        level = max(newly_touched)
        if level == 3 and momentum:
            next_level = _next_liquidity_level(candles, side, current_price)
            if next_level is not None and direction * (next_level - targets[2]) >= 0.25 * risk:
                code = "TP3_TOUCHED_EXTENSION_REVIEW"
                message = (
                    f"🎯 TP3 لمس شد؛ نقدینگی بعدی {symbol}: {next_level:.10g}\\n"
                    f"قیمت اجرایی: {current_price:.10g}. پیشنهاد مشروط: تمدید TP3 از "
                    f"{targets[2]:.10g} به {next_level:.10g}، فقط پس از تثبیت کندل و تأیید تو. "
                    "هیچ سطحی خودکار تغییر نمی‌کند."
                )
                return TradeAdvice(code, "info", message, f"{code}:{side}:{next_level:.8g}")
        code = f"TP{level}_TOUCHED_LIVE"
        message = (
            f"🎯 مشاهده زنده {symbol} | تارگت {level} لمس شد\\n"
            f"قیمت اجرایی فعلی: {current_price:.10g}. این لمس در پایش ۱۰ دقیقه‌ای دیده شد؛ "
            "برای ثبت نتیجه قطعی، بسته‌شدن کندل و تأیید دفتر نتایج دنبال می‌شود. "
            + (f"برای محافظت از سود، انتقال SL به نقطه ورود {entry:.10g} را بررسی کن." if level >= 1 else "حد ضرر را دورتر نبر.")
        )
        return TradeAdvice(code, "info", message, f"{code}:{side}")


    if broken:
        code = "STRUCTURE_INVALIDATED"
        message = (
            f"⚠️ تغییر مهم ساختار | {symbol}\n"
            "آخرین کندل بسته‌شده، ساختار کوتاه‌مدت هم‌جهت با سیگنال را نقض کرده است. "
            "ادامه مسیر تا تارگت‌ها دیگر تأیید قبلی را ندارد؛ حد ضرر و ادامه معامله را بازبینی کن."
        )
        return TradeAdvice(code, "warning", message, f"{code}:{side}")

    if stage >= 1 and progress_r >= target_r[1] * 0.70 and momentum:
        next_level = _next_liquidity_level(candles, side, current_price)
        extension = next_level is not None and direction * (next_level - targets[2]) >= 0.25 * risk
        code = "TP2_SCENARIO_STRENGTHENED"
        message = (
            f"🧭 مشاوره زنده {symbol}\\n"
            "قیمت پس از TP1 همچنان در جهت معامله حرکت می‌کند و مومنتوم کوتاه‌مدت هم‌جهت است؛ "
            "سناریوی رسیدن به TP2 تقویت شده است. "
            f"برای محافظت از سود، انتقال SL به نقطه ورود {entry:.10g} را بررسی کن. "
            + (f"سطح نقدینگی بعدی {next_level:.10g} است؛ می‌توان تمدید TP3 از {targets[2]:.10g} به آن را پس از تثبیت کندل بررسی کرد. " if extension else "")
            + "هیچ سطحی بدون تأیید تو تغییر نمی‌کند."
        )
        return TradeAdvice(code, "info", message, f"{code}:{stage}:momentum:{next_level or 0:.8g}")

    if stage == 0 and progress_r >= target_r[0] * 0.70 and momentum:
        code = "TP1_NEAR_CONTINUATION"
        message = (
            f"🧭 مشاوره زنده {symbol}\n"
            "قیمت به محدوده نزدیک TP1 رسیده و مومنتوم کوتاه‌مدت هنوز هم‌جهت است؛ "
            "ادامه حرکت به سمت TP1 و سپس TP2 فعلاً تأیید بهتری دارد. "
            "تارگت یا حد ضرر فعلاً بدون تغییر بماند و کندل بعدی بررسی شود."
        )
        return TradeAdvice(code, "info", message, f"{code}:{stage}:near-tp1")

    if distance_to_stop_r <= 0.35 or (progress_r <= -0.15 and not momentum):
        code = "RISK_RISING"
        message = (
            f"⚠️ ریسک معامله {symbol} افزایش یافته است\n"
            f"فاصله قیمت تا حد ضرر حدود {distance_to_stop_r:.2f}R است و مومنتوم ادامه حرکت ضعیف شده. "
            "حد ضرر را دورتر نکن؛ اعتبار ساختار و امکان خروج را بازبینی کن."
        )
        return TradeAdvice(code, "warning", message, f"{code}:{stage}:risk")

    return None
