"""CLI smoke test for exchange connectivity and normalized market data."""

import asyncio
import logging
import time

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.scanner import ScannerConfig, eligible_contracts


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
        selected = eligible_contracts(
            contracts,
            ScannerConfig(
                max_spread_pct=settings.scanner_max_spread_pct,
                require_two_sided_book=settings.scanner_require_two_sided_book,
            ),
        )
        logger.info("%d markets passed conservative data-quality checks", len(selected))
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
            candles = await client.get_candles(
                symbol=symbol, resolution="15", start=now - 86400, end=now, countback=96
            )
            logger.info(
                "15m candle endpoint OK for %s: %d candles%s",
                symbol,
                len(candles),
                " (fewer than requested)" if len(candles) < 96 else "",
            )
            if len(candles) < 2:
                logger.warning("Not enough 15m candles for indicator warm-up; no analysis will run")
        else:
            logger.warning("No market passed data-quality checks; candle probe skipped")
    except Exception:
        logger.exception("Exchange market-data smoke test failed")
        raise


if __name__ == "__main__":
    asyncio.run(run())
