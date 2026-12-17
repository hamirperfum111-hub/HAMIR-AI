"""CLI smoke test for exchange connectivity and normalized market data."""

import asyncio
import logging
import time

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.scanner import ScannerConfig, eligible_contracts
from hamir_ai.indicators import calculate_indicators


async def run() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("hamir_ai")
    client = TheTrueTradeClient(
        base_url=settings.t3_api_base_url,
        api_key=settings.t3_api_key,
        api_secret=settings.t3_api_secret,
    )
    try:
        contracts = await client.get_contracts()
        logger.info("Exchange returned %d futures markets", len(contracts))
        if contracts:
            sample = contracts[0]
            logger.info(
                "Market schema diagnostic: symbol=%s normalized(last=%s,bid=%s,ask=%s,quote_volume=%s); extra_fields=%s",
                sample.market_symbol, sample.last_price, sample.bid, sample.ask,
                sample.target_volume,
                sorted(sample.model_extra.keys()) if sample.model_extra else [],
            )
        # The exchange ticker response has no top-of-book quotes. Fetch the
        # order book for the 20 highest quote-volume markets before screening.
        candidates = sorted(
            (item for item in contracts if item.target_volume and item.target_volume > 0),
            key=lambda item: item.target_volume or 0,
            reverse=True,
        )[:20]
        semaphore = asyncio.Semaphore(5)

        async def enrich_with_book(contract):
            async with semaphore:
                book = await client.get_orderbook(contract.market_symbol)
            if not book.bids or not book.asks:
                return contract
            best_bid = max(level[0] for level in book.bids)
            best_ask = min(level[0] for level in book.asks)
            return contract.model_copy(update={"bid": best_bid, "ask": best_ask})

        results = await asyncio.gather(
            *(enrich_with_book(item) for item in candidates),
            return_exceptions=True,
        )
        enriched = []
        for original, result in zip(candidates, results):
            if isinstance(result, Exception):
                logger.warning("Order book unavailable for %s: %s", original.market_symbol, result)
                enriched.append(original)
            else:
                enriched.append(result)
        selected = eligible_contracts(
            enriched,
            ScannerConfig(
                max_spread_pct=settings.scanner_max_spread_pct,
                require_two_sided_book=settings.scanner_require_two_sided_book,
            ),
        )
        logger.info(
            "%d/%d top-volume markets passed order-book and spread checks",
            len(selected), len(candidates),
        )
        for contract in selected[:10]:
            logger.info(
                "%s | last=%s | bid=%s | ask=%s | quote_volume=%s | OI_USD=%s",
                contract.market_symbol,
                contract.last_price,
                contract.bid,
                contract.ask,
                contract.target_volume,
                contract.open_interest_usd,
            )

        if selected:
            symbol = selected[0].market_symbol
            now = int(time.time())
            for resolution in ("15", "30", "60"):
                interval_seconds = int(resolution) * 60
                requested = 250
                candles = await client.get_candles(
                    symbol=symbol,
                    resolution=resolution,
                    start=now - interval_seconds * requested * 2,
                    end=now,
                    countback=requested,
                )
                closed = client.closed_candles(candles, resolution, now=now)
                logger.info(
                    "%sm candle probe for %s: received=%d closed=%d requested=%d",
                    resolution, symbol, len(candles), len(closed), requested,
                )
                if closed:
                    logger.info(
                        "%sm history coverage: first=%s latest_closed=%s",
                        resolution, closed[0].timestamp, closed[-1].timestamp,
                    )
                required_bars = 200 if resolution in ("15", "60") else 50
                try:
                    client.validate_candle_series(closed, resolution, minimum=required_bars)
                    if len(closed) >= 200:
                        snapshot = calculate_indicators(closed)
                        logger.info(
                            "%sm indicators OK: EMA20=%.8g EMA50=%.8g EMA200=%.8g "
                            "RSI14=%.2f MACD_H=%.8g ATR14=%.8g ADX14=%.2f VWAP=%.8g",
                            resolution, snapshot.ema20, snapshot.ema50, snapshot.ema200,
                            snapshot.rsi14, snapshot.macd_histogram, snapshot.atr14,
                            snapshot.adx14, snapshot.vwap,
                        )
                    else:
                        logger.info(
                            "%sm candle structure OK; %d bars available (indicator snapshot needs 200)",
                            resolution, len(closed),
                        )
                except ValueError as exc:
                    logger.warning("%sm candle history rejected for analysis: %s", resolution, exc)
                if resolution == "15" and len(closed) < 200:
                    logger.warning(
                        "15m history has %d closed bars; EMA200 warm-up needs at least 200. "
                        "Signal engine remains disabled.",
                        len(closed),
                    )
        else:
            logger.warning("No market passed data-quality checks; candle probe skipped")
    except Exception:
        logger.exception("Exchange market-data smoke test failed")
        raise


if __name__ == "__main__":
    asyncio.run(run())
