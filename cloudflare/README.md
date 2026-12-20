# Free Cloudflare Telegram webhook for Hamir Sniper

This Worker replaces the unavailable always-on polling process for Telegram commands. It does **not** run the trading strategy itself and does not place exchange orders. Admin `/scan` and `/report` requests are dispatched to the existing GitHub Actions workflow; that workflow sends the result back to the private Telegram chat.

## Free-tier design

- Cloudflare Workers Free includes 100,000 requests/day and 10 ms CPU time per invocation. D1 Free includes 5 million rows read/day, 100,000 rows written/day, and 5 GB total storage. This webhook performs only authentication, routing, atomic update-ID claims and API dispatch.
- Cloudflare advertises a free Workers signup with no credit card required.
- Telegram signals remain blocked by `TELEGRAM_STRATEGY_APPROVED`; the Worker never changes that gate.
- No exchange trade, transfer or withdrawal permission is used.

Official references:
- https://www.cloudflare.com/products/workers/
- https://developers.cloudflare.com/workers/platform/pricing/
- https://core.telegram.org/bots/api#setwebhook

## Mobile-friendly deployment through GitHub Actions

If you are using a phone and do not have a terminal, use the repository workflows already available in `main`:

1. In Cloudflare, open **Workers & Pages → D1 SQL Database → Create database**, name it `hamir-sniper-updates`, and copy its database ID. The Free plan includes D1; no paid plan or card is required.
2. Create a Cloudflare API token scoped to this account with Workers Scripts **Edit** and D1 **Edit**.
3. In GitHub repository Settings → Secrets and variables → Actions, add:
   - `CLOUDFLARE_API_TOKEN`
   - `CLOUDFLARE_ACCOUNT_ID`
   - `CLOUDFLARE_D1_DATABASE_ID`
   - `GH_DISPATCH_TOKEN` (fine-grained token limited to this repository with Actions: Read and write)
   - `TELEGRAM_WEBHOOK_SECRET` (random 64-character hex value)
   Existing `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ADMIN_IDS` secrets are reused.
4. Open Actions → **Deploy free Cloudflare Telegram webhook** → Run workflow.
5. Copy the `workers.dev` URL from the deployment log, append `/webhook`, and save it as GitHub secret `TELEGRAM_WEBHOOK_URL`.
6. Open Actions → **Set Hamir Sniper Telegram webhook** → Run workflow.
7. Open the Telegram bot and send `/start`.

The deploy workflow uploads the four Worker secrets from GitHub Actions to Cloudflare in one operation. Secret values are not printed in logs.

## One-time setup

### 1. Create a Cloudflare account

Use the Free plan. No paid Worker plan is needed.

### 2. Create the update-deduplication D1 database

From this directory:

```bash
npx wrangler login
npx wrangler d1 create hamir-sniper-updates
```

Copy the returned database ID into GitHub Actions secret `CLOUDFLARE_D1_DATABASE_ID`. The deploy workflow injects it into `wrangler.jsonc` and applies `schema.sql` automatically.

### 3. Deploy the Worker

```bash
npx wrangler deploy
```

Copy the deployed URL. The webhook endpoint is the URL plus `/webhook`; the health endpoint is `/health`.

### 4. Add Worker secrets

Run each command and paste the value only into the terminal prompt:

```bash
npx wrangler secret put TELEGRAM_BOT_TOKEN
npx wrangler secret put TELEGRAM_ADMIN_IDS
npx wrangler secret put GITHUB_TOKEN
npx wrangler secret put WEBHOOK_SECRET
```

- `TELEGRAM_BOT_TOKEN`: the existing Telegram bot token.
- `TELEGRAM_ADMIN_IDS`: the numeric Telegram user ID already registered in GitHub Actions.
- `GITHUB_TOKEN`: create a **fine-grained personal access token** restricted to this repository, with **Actions: Read and write** permission. Do not grant Contents write, administration, trading or exchange permissions.
- `WEBHOOK_SECRET`: generate a random value, for example `openssl rand -hex 32`. Store the same value for the next step.

Do not put any of these values in source code, GitHub commits, or this chat.

### 5. Register the Telegram webhook

From the repository root, set these shell variables locally (do not share them):

```bash
export TELEGRAM_BOT_TOKEN='your-token'
export TELEGRAM_WEBHOOK_URL='https://YOUR-WORKER.workers.dev/webhook'
export WEBHOOK_SECRET='the-same-random-secret'
bash scripts/set_telegram_webhook.sh
```

Telegram should return `{"ok":true,"result":true,...}`.

Check the Worker health URL in a browser. Then open the bot in Telegram and send `/start`.

## Commands

- `/start`: returns the panel button and action menu.
- `/status`: returns the read-only/release-gate status.
- `/scan`: admin-only; dispatches the GitHub Actions market scan and sends the result when it finishes.
- `/report`: admin-only; runs the paper monitor and returns its report.
- The Mini App's `scan`, `status`, and `report` actions use the same permission checks.

The Worker claims each Telegram `update_id` using a unique D1 primary key before processing it. Duplicate deliveries cannot dispatch the same update twice; failed updates remain recorded so Telegram retries do not repeat a partially completed admin action. A user can explicitly send the command again. Admin commands are checked against `TELEGRAM_ADMIN_IDS` before a GitHub workflow can be dispatched.

## Important boundaries

- This Worker is a Telegram webhook, not a 24/7 trading process.
- GitHub Actions scheduling and usage limits still apply to market scans and reports.
- The forward paper ledger is stored through GitHub Actions cache; cache is not equivalent to a transactional database and may be evicted. Do not treat the current paper sample as a production validation.
- News publishing remains independently controlled by `TELEGRAM_NEWS_ENABLED`.
- Signal publishing remains locked unless the separate strategy approval gate is explicitly changed after sufficient independent validation.
- No live order placement is implemented.
- If an old polling process is ever started, stop it before using the webhook; Telegram bots should not have simultaneous long-polling and webhook consumers.
