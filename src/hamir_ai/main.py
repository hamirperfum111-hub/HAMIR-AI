"""CLI entry point: verify public API connectivity and list contracts."""

import asyncio
import logging

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.scanner import eligible_contracts


async def run() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("hamir_ai")

    client = TheTrueTradeClient(base_url=settings.t3_api_base_url)
    try:
        contracts = await client.get_contracts()
    except Exception:
        logger.exception("Could not retrieve futures contracts from The True Trade")
        raise

    selected = eligible_contracts(contracts)
    logger.info("Received %d contracts; %d passed basic checks", len(contracts), len(selected))

    for contract in selected[:20]:
        logger.info(
            "%s | last=%s | bid=%s | ask=%s | volume=%s | OI=%s",
            contract.ticker_id,
            contract.last_price,
            contract.bid,
            contract.ask,
            contract.target_volume,
            contract.open_interest_usd,
        )


if __name__ == "__main__":
    asyncio.run(run())
