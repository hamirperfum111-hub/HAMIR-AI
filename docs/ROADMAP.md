# HAMIR AI Roadmap

## Version 1 — channel signal publisher
- [x] Python project scaffold and configuration
- [x] The True Trade documented public contracts endpoint
- [x] The True Trade documented public order-book endpoint
- [x] Verify live API response shapes and symbol conventions
- [x] Confirm live 15m/30m/1h candle endpoint responses; 10m resolution returned HTTP 400 and remains unsupported
- [ ] Multi-timeframe strategy engine (15m/30m/1h; 10m only if a supported aggregation path is verified)
- [ ] Backtesting with fees, slippage and funding
- [ ] Signal scoring and risk rules
- [ ] Telegram channel publisher
- [ ] Signal lifecycle monitor and weekly statistics

## Version 2 — user panel (deferred)
- [ ] Telegram /start menu
- [ ] User profiles and access control
- [ ] Subscription/role management

The core strategy, exchange adapter, signal domain, and Telegram channel
publisher should remain independent of the future user interface.
