# HAMIR AI

Professional crypto futures signal analysis and Telegram channel automation bot.

## Current scope — Version 1

HAMIR AI is being built as a **signal-only** system. It analyzes futures markets and publishes approved signals to a Telegram channel. It does not place trades.

### Initial architecture

- Python 3.11+
- Typed configuration via environment variables
- The True Trade public market-data adapter
- Futures contract discovery and basic spread/liquidity screening
- Separate modules for strategy, risk, signal lifecycle, Telegram publishing, and reporting

### Current implementation

- [x] Project scaffold and environment template
- [x] Documented public contracts endpoint adapter
- [x] Documented public order-book endpoint adapter
- [x] Initial contract scanner and unit tests
- [ ] Validate live exchange payloads and symbol conventions
- [ ] Verify documented candle/trade endpoints before implementing indicators
- [ ] Multi-timeframe strategy and backtesting
- [ ] Signal scoring, entry, TP and SL engine
- [ ] Telegram channel publishing and status updates
- [ ] Monitoring and weekly performance reports

## Setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
```

Run the initial public-market scanner:

```bash
PYTHONPATH=src python -m hamir_ai.main
```

The scanner currently uses only the documented public contracts endpoint. Candle, trade, and mark-price endpoints are intentionally not guessed; they must be verified against official API documentation or the user's read-only API specification first.

## Secrets

Never commit `.env`, Telegram bot tokens, exchange API keys, or other credentials. Use environment variables or a secure deployment secret store.

## Future version

A Telegram user panel using `/start` is intentionally deferred. The architecture keeps the market engine and channel publisher separate so a user interface can be added later without rewriting the core.

See [the roadmap](docs/ROADMAP.md).
