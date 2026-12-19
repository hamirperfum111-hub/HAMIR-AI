# Telegram Gold News Setup

Hamir Sniper can publish official gold-relevant macro headlines independently from its trading-signal approval gate.

## What is published

- Federal Reserve monetary-policy headlines from the official Fed RSS feed.
- Relevant BLS releases (CPI, employment/payrolls, unemployment, PPI and wages) from the official BLS latest-releases RSS feed.
- Each item is deduplicated and displays its publication time converted to Iran time (`Asia/Tehran`), source, title and official link.
- Messages are informational and explicitly are not LONG/SHORT signals.

The workflow polls every 15 minutes. GitHub scheduled workflows can be delayed, so this is not a real-time breaking-news service.

## Required GitHub Actions secrets

In the repository, open **Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret | Value |
|---|---|
| `TELEGRAM_NEWS_ENABLED` | `true` |

The existing `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHANNEL_ID` must also be present. The bot must have permission to post in the channel.

## Optional calendar enrichment

To also send upcoming high-impact event reminders and actual/forecast/previous values, add:

| Secret | Value |
|---|---|
| `TRADING_ECONOMICS_API_KEY` | Licensed Trading Economics API credential |

This provider's API access is subscription/plan dependent. Do not purchase a subscription automatically; official RSS headline delivery does not require this key. However, the automated Actual-vs-Forecast surprise analysis and post-release gold-direction gate require this key. Without it, the bot can publish official headlines and use technical analysis, but it must not claim to have computed a news-derived directional bias.

## Independence from trading signals

- `TELEGRAM_NEWS_ENABLED` controls informational news.
- `TELEGRAM_PUBLISH_ENABLED` controls signal-publisher enablement.
- `TELEGRAM_STRATEGY_APPROVED` remains a separate release lock for trading signals.

News can be enabled while `TELEGRAM_STRATEGY_APPROVED` remains false. This does not authorize or enable trading signals.
