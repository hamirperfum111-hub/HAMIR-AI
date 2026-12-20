#!/usr/bin/env bash
set -euo pipefail

: "${TELEGRAM_BOT_TOKEN:?Set TELEGRAM_BOT_TOKEN in your shell}"
: "${TELEGRAM_WEBHOOK_URL:?Set TELEGRAM_WEBHOOK_URL to the deployed Worker /webhook URL}"
: "${WEBHOOK_SECRET:?Set WEBHOOK_SECRET to the same secret stored in Cloudflare}"

payload="$(python -c 'import json,os; print(json.dumps({
  "url": os.environ["TELEGRAM_WEBHOOK_URL"],
  "secret_token": os.environ["WEBHOOK_SECRET"],
  "allowed_updates": ["message", "callback_query"],
  "drop_pending_updates": False
}))')"

curl --fail-with-body --silent --show-error \
  --request POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  --header "Content-Type: application/json" \
  --data "${payload}"
echo
