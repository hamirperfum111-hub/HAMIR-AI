import test from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import worker from "./worker.js";

class FakeD1 {
  constructor() { this.values = new Map(); this.sql = []; this.bindings = []; this.scanLimits = new Map(); this.paperSignals = []; this.scanRequests = new Map(); this.channelEvents = new Map(); }
  prepare(sql) {
    const db = this;
    db.sql.push(sql);
    return {
      async all() { return { results: sql.includes("FROM paper_signals") ? db.paperSignals : sql.includes("FROM telegram_updates") ? [...db.values.entries()].filter(([, row]) => row.status === "failed").map(([update_id, row]) => ({ update_id, received_at: row.received_at, error: row.error })) : [] }; },
      async first() { return {}; },
      bind(...values) {
        db.bindings.push(values);
        return {
          async first() {
            if (sql.includes("FROM panel_scan_requests") && sql.includes("status='queued'")) {
              return [...db.scanRequests.values()]
                .filter(row => row.user_id === values[0] && row.status === "queued")
                .sort((a, b) => b.created_at - a.created_at)[0] || null;
            }
            if (sql.includes("panel_scan_requests")) return db.scanRequests.get(values[0]) || null;
            if (sql.includes("telegram_channel_events")) return db.channelEvents.get(values[0]) || null;
            if (sql.includes("panel_scan_limits")) return db.scanLimits.get(values[0]) || null;
            return {};
          },
          async run() {
            if (sql.startsWith("INSERT INTO panel_scan_requests")) {
              const [requestId, userId, command, createdAt] = values;
              db.scanRequests.set(requestId, { request_id: requestId, user_id: userId, command, status: "queued", created_at: createdAt });
              return { success: true, meta: { changes: 1 } };
            }
            if (sql.startsWith("UPDATE panel_scan_requests SET status='failed'")) {
              const [error, completedAt, requestId] = values;
              const row = db.scanRequests.get(requestId);
              if (row) Object.assign(row, { status: "failed", error, completed_at: completedAt });
              return { success: true, meta: { changes: row ? 1 : 0 } };
            }
            if (sql.startsWith("INSERT INTO panel_scan_limits")) {
              const [userId, lastScanAt] = values;
              db.scanLimits.set(userId, { last_scan_at: lastScanAt });
              return { success: true, meta: { changes: 1 } };
            }
            if (sql.startsWith("INSERT INTO telegram_channel_events")) {
              const [eventId, eventType, status, createdAt, messageId, signalKey, symbol, side, error, detailsJson] = values;
              if (signalKey) db.channelEvents.set(signalKey, { event_id: eventId, event_type: eventType, status, created_at: createdAt, message_id: messageId, signal_key: signalKey, symbol, side, error, details_json: detailsJson });
              return { success: true, meta: { changes: 1 } };
            }
            if (sql.startsWith("INSERT OR IGNORE")) {
              const [id, receivedAt] = values;
              if (db.values.has(id)) return { success: true, meta: { changes: 0 } };
              db.values.set(id, { status: "processing", received_at: receivedAt });
              return { success: true, meta: { changes: 1 } };
            }
            if (sql.startsWith("UPDATE telegram_updates SET status = 'done'")) {
              const [completedAt, id] = values;
              const row = db.values.get(id);
              if (row) Object.assign(row, { status: "done", completed_at: completedAt });
              return { success: true, meta: { changes: row ? 1 : 0 } };
            }
            if (sql.startsWith("UPDATE telegram_updates SET status = 'failed'")) {
              const [completedAt, error, id] = values;
              const row = db.values.get(id);
              if (row) Object.assign(row, { status: "failed", completed_at: completedAt, error });
              return { success: true, meta: { changes: row ? 1 : 0 } };
            }
            return { success: true, meta: { changes: 1 } };
          },
        };
      },
    };
  }
  async batch(statements) {
    return Promise.all(statements.map(statement => statement.run()));
  }
}

function env() {
  return {
    TELEGRAM_BOT_TOKEN: "test-token",
    TELEGRAM_ADMIN_IDS: "12345",
    T3_API_KEY: "test-api-key",
    T3_API_SECRET: "test-api-secret",
    WEBHOOK_SECRET: "test-webhook-secret",
    GITHUB_TOKEN: "test-github-token",
    REPO_OWNER: "hamirperfum111-hub",
    REPO_NAME: "HAMIR-AI",
    WEBAPP_URL: "https://example.pages.dev/",
    UPDATES: new FakeD1(),
  };
}

function request(update, secret = "test-webhook-secret") {
  return new Request("https://worker.example/webhook", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "X-Telegram-Bot-Api-Secret-Token": secret,
    },
    body: JSON.stringify(update),
  });
}

test("webhook rejects requests without Telegram secret", async () => {
  const response = await worker.fetch(request({ update_id: 1 }, "wrong"), env());
  assert.equal(response.status, 401);
});

test("start shows only one entry button and opens the home dashboard", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 10,
      message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text: "/start" },
    }), env());
    assert.equal(response.status, 200);
    assert.equal(calls.length, 2);
    assert.ok(calls[0].url.endsWith("/setChatMenuButton"));
    assert.deepEqual(calls[0].body.menu_button, {
      type: "web_app",
      text: "ورود به پنل",
      web_app: { url: "https://example.pages.dev/?startapp=home" },
    });
    const menu = calls[1].body.reply_markup.keyboard;
    assert.equal(menu.length, 1);
    assert.equal(menu[0][0].text, "🚀 ورود به پنل Hamir Sniper");
    assert.equal(menu[0][0].web_app.url, "https://example.pages.dev/?startapp=home");
    assert.equal(calls[1].url.endsWith("/sendPhoto"), true);
    assert.equal(calls[1].body.photo, "https://example.pages.dev/welcome-hero.png?v=hamir-sniper-welcome-20261228");
    assert.match(calls[1].body.caption, /هر بار صفحه اصلی پنل نمایش داده می‌شود/);
    assert.equal(calls[1].body.reply_markup.is_persistent, true);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Verification and Support reply-keyboard buttons have working handlers", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    for (const [update_id, text] of [
      [101, "🔐 Verification · Coming Soon"],
      [102, "🆘 Support"],
    ]) {
      await worker.fetch(request({
        update_id,
        message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text },
      }), env());
    }
    assert.match(calls[0].body.text, /به‌زودی فعال/);
    assert.equal(calls[1].body.reply_markup.inline_keyboard[0][0].url, "https://t.me/Hamir_Ai_signal");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("private non-admin can request a Live Signal scan", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push(String(url));
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 11,
      message: { from: { id: 99999 }, chat: { id: 777, type: "private" }, text: "/scan" },
    }), env());
    assert.equal(response.status, 200);
    assert.ok(calls.some(url => url.includes("api.github.com")));
    assert.ok(calls.some(url => url.includes("api.telegram.org")));
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Live Signal requests are not blocked by a fixed cooldown after completion", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push(String(url));
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    for (const update_id of [111, 112]) {
      const response = await worker.fetch(request({
        update_id,
        message: { from: { id: 88888 }, chat: { id: 777, type: "private" }, text: "/scan" },
      }), e);
      assert.equal(response.status, 200);
    }
    assert.equal(calls.filter(url => url.includes("api.github.com")).length, 2);
    assert.equal(e.UPDATES.scanLimits.has("88888"), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("admin scan dispatches the GitHub workflow with the right chat and command", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 12,
      message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text: "/scan" },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.ok(dispatch);
    assert.equal(dispatch.options.headers["user-agent"], "Hamir-Sniper-Cloudflare-Worker");
    assert.deepEqual(JSON.parse(dispatch.options.body), {
      ref: "main", inputs: { chat_id: "777", command: "scan", selected_symbols: "[]", scan_mode: "manual", request_id: "" },
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("admin can immediately request another scan after the previous dispatch completes", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: options?.body ? JSON.parse(options.body) : null });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    for (const update_id of [121, 122]) {
      const response = await worker.fetch(request({
        update_id,
        message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text: "/scan" },
      }), e);
      assert.equal(response.status, 200);
    }
    assert.equal(calls.filter(call => call.url.includes("api.github.com")).length, 2);
    assert.equal(e.UPDATES.scanLimits.has("12345"), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("admin Mini App report action dispatches a report workflow", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 13,
      message: {
        from: { id: 12345 }, chat: { id: 777, type: "private" },
        web_app_data: { data: JSON.stringify({ action: "report" }) },
      },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.deepEqual(JSON.parse(dispatch.options.body).inputs, {
      chat_id: "777", command: "report", selected_symbols: "[]", scan_mode: "manual", request_id: "",
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("duplicate Telegram update is handled only once using the D1 primary key", async () => {
  const originalFetch = globalThis.fetch;
  let dispatches = 0;
  globalThis.fetch = async (url, options) => {
    if (String(url).includes("api.github.com")) {
      dispatches += 1;
      return new Response(null, { status: 204 });
    }
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    const update = {
      update_id: 14,
      message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text: "/scan" },
    };
    assert.equal((await worker.fetch(request(update), e)).status, 200);
    assert.equal((await worker.fetch(request(update), e)).status, 200);
    assert.equal(dispatches, 1);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("group /start does not send a private-only Web App keyboard", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 15,
      message: { from: { id: 12345 }, chat: { id: -100777, type: "group" }, text: "/start" },
    }), env());
    assert.equal(response.status, 200);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].body.reply_markup, undefined);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("admin scan commands are private-chat only", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push(String(url));
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 16,
      message: { from: { id: 12345 }, chat: { id: -100777, type: "group" }, text: "/scan" },
    }), env());
    assert.equal(response.status, 200);
    assert.equal(calls.length, 1);
    assert.match(calls[0], /api\.telegram\.org/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("failed Telegram update remains claimed so retries cannot repeat a dispatch", async () => {
  const originalFetch = globalThis.fetch;
  let dispatches = 0;
  globalThis.fetch = async (url, options) => {
    if (String(url).includes("api.github.com")) {
      dispatches += 1;
      return new Response("workflow unavailable", { status: 503 });
    }
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    const update = {
      update_id: 17,
      message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text: "/scan" },
    };
    assert.equal((await worker.fetch(request(update), e)).status, 200);
    assert.equal((await worker.fetch(request(update), e)).status, 200);
    assert.equal(dispatches, 1);
    assert.equal(e.UPDATES.values.get(17).status, "failed");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("webhook fails closed when D1 storage is unavailable", async () => {
  const e = env();
  e.UPDATES = undefined;
  const response = await worker.fetch(request({ update_id: 18 }), e);
  assert.equal(response.status, 503);
});


test("admin Mini App scan forwards selected symbols and smart mode", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 19,
      message: {
        from: { id: 12345 }, chat: { id: 777, type: "private" },
        web_app_data: { data: JSON.stringify({ action: "scan", mode: "smart", symbols: ["BTCUSDT", "ETHUSDT"] }) },
      },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.deepEqual(JSON.parse(dispatch.options.body).inputs, {
      chat_id: "777", command: "scan",
      selected_symbols: '["BTCUSDT","ETHUSDT"]', scan_mode: "smart", request_id: "",
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("Mini App gold action dispatches only the two gold contracts to the scan workflow", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 220,
      message: {
        from: { id: 12345 }, chat: { id: 777, type: "private" },
        web_app_data: { data: JSON.stringify({ action: "gold_scan" }) },
      },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.deepEqual(JSON.parse(dispatch.options.body).inputs, {
      chat_id: "777", command: "gold_scan",
      selected_symbols: '["XAUUSDT","PAXGUSDT"]', scan_mode: "manual", request_id: "",
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Mini App Super-Risky action dispatches its isolated 5m research workflow", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 221,
      message: {
        from: { id: 12345 }, chat: { id: 777, type: "private" },
        web_app_data: { data: JSON.stringify({ action: "super_risky_scan" }) },
      },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.ok(dispatch);
    assert.equal(dispatch.body.inputs.command, "super_risky_scan");
    assert.equal(dispatch.body.inputs.chat_id, "777");
    assert.match(calls.find(call => call.url.includes("api.telegram.org")).body.text, /۵ دقیقه‌ای/);
    assert.match(calls.find(call => call.url.includes("api.telegram.org")).body.text, /بدون معامله واقعی/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("internal channel publication events require the shared secret and are persisted", async () => {
  const good = await worker.fetch(new Request("https://worker.example/internal/channel-event", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "wrong" },
    body: JSON.stringify({ event_type: "signal", status: "sent", symbol: "BTCUSDT" }),
  }), env());
  assert.equal(good.status, 401);
  const accepted = await worker.fetch(new Request("https://worker.example/internal/channel-event", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "test-webhook-secret" },
    body: JSON.stringify({ event_type: "signal", status: "sent", symbol: "BTCUSDT", side: "LONG", message_id: 77 }),
  }), env());
  assert.equal(accepted.status, 200);
  assert.equal((await accepted.json()).ok, true);
});

test("panel ledger sync rejects an incorrect internal token", async () => {
  const response = await worker.fetch(new Request("https://worker.example/internal/paper-ledger", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "wrong" },
    body: JSON.stringify({ signals: [] }),
  }), env());
  assert.equal(response.status, 401);
});

test("panel data API requires a valid Telegram Mini App signature", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/panel-data", {
    method: "GET",
  }), env());
  assert.equal(response.status, 401);
});


test("internal panel ledger sync accepts validated paper records", async () => {
  const e = env();
  const response = await worker.fetch(new Request("https://worker.example/internal/paper-ledger", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "test-webhook-secret" },
    body: JSON.stringify({ signals: [{
      signal_id: "BTCUSDT:LONG:900", symbol: "BTCUSDT", side: "LONG",
      setup_type: "SWEEP_FVG", signal_time: 900, entry: 100, stop: 99,
      tp1: 101, tp2: 102, tp3: 103, status: "OPEN",
      exit_time: null, exit_price: null, net_return_pct: null,
      bars_held: 0, last_processed_time: 899, stop_gap: 0, same_bar_collision: 0,
    }] }),
  }), e);
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ok: true, synced: 1 });
});

test("internal paper ledger restore requires the internal token and returns durable records", async () => {
  const e = env();
  e.UPDATES.paperSignals = [{
    signal_id: "BTCUSDT:LONG:900", symbol: "BTCUSDT", side: "LONG",
    setup_type: "SWEEP_FVG", signal_time: 900, entry: 100, stop: 99,
    tp1: 101, tp2: 102, tp3: 103, status: "OPEN", bars_held: 2,
    last_processed_time: 1800, stop_gap: 0, same_bar_collision: 0,
    max_favorable_r: 0.4, max_adverse_r: 0.2,
  }];
  const denied = await worker.fetch(new Request("https://worker.example/internal/paper-ledger"), e);
  assert.equal(denied.status, 401);
  const response = await worker.fetch(new Request("https://worker.example/internal/paper-ledger", {
    headers: { "X-Hamir-Internal-Token": "test-webhook-secret" },
  }), e);
  assert.equal(response.status, 200);
  const result = await response.json();
  assert.equal(result.ok, true);
  assert.equal(result.signals[0].last_processed_time, 1800);
});

test("internal panel ledger sync rejects malformed signal records", async () => {
  const response = await worker.fetch(new Request("https://worker.example/internal/paper-ledger", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "test-webhook-secret" },
    body: JSON.stringify({ signals: [{ symbol: "BTCUSDT", side: "BUY", status: "OPEN" }] }),
  }), env());
  assert.equal(response.status, 400);
});


function signedInitData(userId) {
  const authDate = Math.floor(Date.now() / 1000);
  const params = new URLSearchParams({
    auth_date: String(authDate),
    user: JSON.stringify({ id: userId, first_name: "Test" }),
  });
  const dataCheckString = Array.from(params.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, value]) => key + "=" + value)
    .join("\n");
  const secret = createHmac("sha256", "WebAppData").update("test-token").digest();
  const hash = createHmac("sha256", secret).update(dataCheckString).digest("hex");
  params.set("hash", hash);
  return params.toString();
}

test("admin data API accepts signed admin Mini App data", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/admin-data", {
    headers: { Authorization: "tma " + signedInitData(12345) },
  }), env());
  assert.equal(response.status, 200);
  const result = await response.json();
  assert.equal(result.ok, true);
  assert.equal(result.admin.user_id, "12345");
});

test("admin data API denies a signed non-admin user", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/admin-data", {
    headers: { Authorization: "tma " + signedInitData(99999) },
  }), env());
  assert.equal(response.status, 403);
});


test("signed admin can block a registered panel user", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/admin-user", {
    method: "POST",
    headers: {
      Authorization: "tma " + signedInitData(12345),
      "content-type": "application/json",
    },
    body: JSON.stringify({ user_id: "77777", blocked: true }),
  }), env());
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ok: true, updated: 1 });
});

test("signed non-admin cannot change panel user access", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/admin-user", {
    method: "POST",
    headers: {
      Authorization: "tma " + signedInitData(99999),
      "content-type": "application/json",
    },
    body: JSON.stringify({ user_id: "77777", blocked: true }),
  }), env());
  assert.equal(response.status, 403);
});


test("internal paper ledger sync stores stop reason and R excursion metrics", async () => {
  const e = env();
  const response = await worker.fetch(new Request("https://worker.example/internal/paper-ledger", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "X-Hamir-Internal-Token": "test-webhook-secret",
    },
    body: JSON.stringify({
      signals: [{
        signal_id: "BTCUSDT:SHORT:123",
        symbol: "BTCUSDT", side: "SHORT", setup_type: "SWEEP_FVG",
        signal_time: 123, entry: 100, stop: 101, tp1: 99, tp2: 98, tp3: 97,
        status: "SL", exit_time: 456, exit_price: 101, net_return_pct: -1.2,
        bars_held: 2, last_processed_time: 456, stop_gap: 0, same_bar_collision: 0,
        max_favorable_r: 0.3, max_adverse_r: 1.1,
        stop_reason: "ORDINARY_STOP_TOUCH",
      }],
    }),
  }), e);
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ok: true, synced: 1 });
  assert.match(e.UPDATES.sql[0], /bars_held,last_processed_time,stop_gap/);
  assert.match(e.UPDATES.sql[0], /max_favorable_r,max_adverse_r,stop_reason/);
  assert.equal(e.UPDATES.bindings[0][15], 456);
  assert.equal(e.UPDATES.bindings[0][18], 0.3);
  assert.equal(e.UPDATES.bindings[0][19], 1.1);
  assert.equal(e.UPDATES.bindings[0][20], "ORDINARY_STOP_TOUCH");
});


test("verification menu callback answers Coming Soon without dispatching admin actions", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 20,
      callback_query: {
        id: "callback-20",
        from: { id: 12345 },
        data: "verification_coming_soon",
        message: { chat: { id: 777, type: "private" } },
      },
    }), env());
    assert.equal(response.status, 200);
    const answer = calls.find(call => call.url.includes("answerCallbackQuery"));
    assert.equal(answer.body.text, "Verification به‌زودی فعال می‌شود.");
    assert.equal(answer.body.show_alert, true);
    assert.equal(calls.length, 1);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("Cloudflare scheduled trigger dispatches a smart read-only scan without a Telegram reply", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    return new Response(null, { status: 204 });
  };
  try {
    await worker.scheduled(
      { cron: "*/15 * * * *", scheduledTime: Date.now() },
      env(),
      {},
    );
    assert.equal(calls.length, 1);
    assert.ok(calls[0].url.endsWith("/actions/workflows/hamir-scan.yml/dispatches"));
    assert.deepEqual(calls[0].body, {
      ref: "main",
      inputs: {
        chat_id: "",
        command: "scan",
        selected_symbols: "[]",
        scan_mode: "smart", request_id: "",
      },
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("candles API requires a signed Telegram Mini App user", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/candles?symbol=BTCUSDT"), env());
  assert.equal(response.status, 401);
});

test("candles API rejects unsupported symbols and timeframes before upstream fetch", async () => {
  const originalFetch = globalThis.fetch;
  let upstreamCalls = 0;
  globalThis.fetch = async () => { upstreamCalls += 1; return new Response("{}"); };
  try {
    const e = env();
    const headers = { Authorization: "tma " + signedInitData(12345) };
    const badSymbol = await worker.fetch(new Request("https://worker.example/api/candles?symbol=BTC%2FUSDT&resolution=15", { headers }), e);
    const badResolution = await worker.fetch(new Request("https://worker.example/api/candles?symbol=BTCUSDT&resolution=2", { headers }), e);
    assert.equal(badSymbol.status, 400);
    assert.equal(badResolution.status, 400);
    assert.equal(upstreamCalls, 0);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("candles API returns normalized fully closed UDF candles only", async () => {
  const originalFetch = globalThis.fetch;
  let upstreamUrl = "";
  let upstreamOptions = null;
  let expectedLiveTime = null;
  globalThis.fetch = async (url, options) => {
    upstreamUrl = String(url);
    upstreamOptions = options;
    const requestUrl = new URL(String(url));
    const requestTime = Number(requestUrl.searchParams.get("to"));
    const alignedNow = Math.floor(requestTime / 900) * 900;
    expectedLiveTime = alignedNow;
    const times = [alignedNow - 2700, alignedNow - 1800, alignedNow - 900, alignedNow];
    return new Response(JSON.stringify({
      s: "ok", t: times, o: [100, 101, 102, 103],
      h: [102, 103, 104, 105], l: [99, 100, 101, 102],
      c: [101, 102, 103, 104], v: [10, 11, 12, 13],
    }), { status: 200, headers: { "content-type": "application/json" } });
  };
  try {
    const response = await worker.fetch(new Request("https://worker.example/api/candles?symbol=BTCUSDT&resolution=15&countback=80", {
      headers: { Authorization: "tma " + signedInitData(12345) },
    }), env());
    assert.equal(response.status, 200);
    const result = await response.json();
    assert.equal(result.ok, true);
    assert.equal(result.candles.length, 3);
    assert.equal(result.candles.at(-1).close, 103);
    assert.equal(result.candles.at(-1).time, expectedLiveTime - 900);
    assert.equal(result.live_candle.time, expectedLiveTime);
    assert.match(upstreamUrl, /futures\/udf\/history\?/);
    assert.match(upstreamUrl, /symbol=BTCUSDT/);
    const uri = new URL(upstreamUrl).pathname + new URL(upstreamUrl).search;
    const timestamp = upstreamOptions.headers["X-Timestamp"];
    const expectedSignature = createHmac("sha256", "test-api-secret")
      .update(timestamp + "GET" + uri).digest("hex");
    assert.equal(upstreamOptions.headers["X-API-Key"], "test-api-key");
    assert.equal(upstreamOptions.headers["X-Signature"], expectedSignature);
  } finally {
    globalThis.fetch = originalFetch;
  }
});


test("admin /errors returns recorded webhook failures and blocks non-admin access", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: JSON.parse(options.body) });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    e.UPDATES.values.set(9001, { status: "failed", received_at: 1766500000000, error: "GitHub workflow dispatch failed: 403" });
    await worker.fetch(request({ update_id: 9002, message: { from: { id: 12345 }, chat: { id: 777, type: "private" }, text: "/errors" } }), e);
    assert.match(calls[0].body.text, /9001/);
    assert.match(calls[0].body.text, /403/);
    assert.ok(calls[0].body.text.includes("\n"));
    calls.length = 0;
    await worker.fetch(request({ update_id: 9003, message: { from: { id: 99999 }, chat: { id: 777, type: "private" }, text: "/errors" } }), e);
    assert.match(calls[0].body.text, /فقط برای مدیر/);
  } finally { globalThis.fetch = originalFetch; }
});


test("authenticated Mini App scan dispatches a correlated request without Telegram chat reply", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    const response = await worker.fetch(new Request("https://worker.example/api/scan", {
      method: "POST",
      headers: { "content-type": "application/json", Authorization: "tma " + signedInitData(12345) },
      body: JSON.stringify({ command: "scan", mode: "smart", symbols: [] }),
    }), e);
    assert.equal(response.status, 202);
    const body = await response.json();
    assert.equal(body.ok, true);
    assert.match(body.request_id, /^[0-9a-f-]{36}$/i);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.ok(dispatch);
    const inputs = JSON.parse(dispatch.options.body).inputs;
    assert.equal(inputs.chat_id, "");
    assert.equal(inputs.scan_mode, "smart");
    assert.equal(inputs.request_id, body.request_id);
    assert.equal(calls.filter(call => call.url.includes("api.telegram.org")).length, 0);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("authenticated Mini App smart discovery dispatches a discovery-only command", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("api.github.com")) return new Response(null, { status: 204 });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    const response = await worker.fetch(new Request("https://worker.example/api/scan", {
      method: "POST",
      headers: { "content-type": "application/json", Authorization: "tma " + signedInitData(12345) },
      body: JSON.stringify({ command: "discover", mode: "smart", symbols: [] }),
    }), e);
    assert.equal(response.status, 202);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    const inputs = JSON.parse(dispatch.options.body).inputs;
    assert.equal(inputs.command, "discover");
    assert.equal(inputs.scan_mode, "smart");
    assert.equal(inputs.request_id, (await response.json()).request_id);
  } finally { globalThis.fetch = originalFetch; }
});

test("admin can publish a completed panel signal to the configured Telegram channel", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), body: options?.body ? JSON.parse(options.body) : null });
    return new Response(JSON.stringify({ ok: true, result: { message_id: 456 } }), { status: 200 });
  };
  try {
    const e = env();
    e.TELEGRAM_CHAT_ID = "-1004323412269";
    const requestId = "11111111-2222-4333-8444-555555555555";
    const raw = "BTCUSDT | LONG\nEntry (order book): 90000\nSL: 89000\nTP1/2/3: 91200 / 92500 / 94000\nSetup: LIQUIDITY_SWEEP\nSignal candle: 2026-12-26T07:00:00Z";
    e.UPDATES.scanRequests.set(requestId, { signals_json: JSON.stringify([raw]) });
    const response = await worker.fetch(new Request("https://worker.example/api/publish-signal", {
      method: "POST",
      headers: { "content-type": "application/json", Authorization: "tma " + signedInitData(12345) },
      body: JSON.stringify({ request_id: requestId, signal_index: 0 }),
    }), e);
    assert.equal(response.status, 200);
    const result = await response.json();
    assert.equal(result.ok, true);
    assert.equal(result.message_id, 456);
    const sent = calls.find(call => call.url.includes("api.telegram.org"));
    assert.equal(sent.body.chat_id, "-1004323412269");
    assert.match(sent.body.text, /BTCUSDT · LONG/);
    assert.equal(e.UPDATES.channelEvents.size, 1);
  } finally { globalThis.fetch = originalFetch; }
});

test("non-admin cannot publish a panel signal to the Telegram channel", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/publish-signal", {
    method: "POST",
    headers: { "content-type": "application/json", Authorization: "tma " + signedInitData(99999) },
    body: JSON.stringify({ request_id: "11111111-2222-4333-8444-555555555555", signal_index: 0 }),
  }), env());
  assert.equal(response.status, 403);
});

test("Mini App scan API rejects invalid Telegram authentication", async () => {
  const response = await worker.fetch(new Request("https://worker.example/api/scan", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ command: "scan", mode: "smart", symbols: [] }),
  }), env());
  assert.equal(response.status, 401);
});


test("open channel signals are available for live advisory monitoring", async () => {
  const e = env();
  const response = await worker.fetch(new Request("https://worker.example/internal/channel-open-signals", {
    headers: { "X-Hamir-Internal-Token": "test-webhook-secret" },
  }), e);
  assert.equal(response.status, 200);
  assert.deepEqual((await response.json()).signals, []);
});

test("channel advice receipt is authenticated and idempotently stored", async () => {
  const e = env();
  const response = await worker.fetch(new Request("https://worker.example/internal/channel-advice", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "test-webhook-secret" },
    body: JSON.stringify({ event_id: "event-1", fingerprint: "TP1_NEAR_CONTINUATION:0:near-tp1", advice_code: "TP1_NEAR_CONTINUATION", advice_text: "سناریوی TP1 تقویت شده است.", message_id: 99 }),
  }), e);
  assert.equal(response.status, 200);
  assert.equal((await response.json()).updated, 1);
});

test("channel outcome endpoints require the internal webhook secret", async () => {
  const list = await worker.fetch(new Request("https://worker.example/internal/channel-outcomes"), env());
  assert.equal(list.status, 401);
  const mark = await worker.fetch(new Request("https://worker.example/internal/channel-outcome", {
    method: "POST",
    headers: { "content-type": "application/json", "X-Hamir-Internal-Token": "wrong" },
    body: JSON.stringify({ event_id: "event-1", message_id: 99 }),
  }), env());
  assert.equal(mark.status, 401);
});


test("authenticated Mini App can repeat scans after completion and clears stale queued requests", async () => {
  const originalFetch = globalThis.fetch;
  const dispatches = [];
  globalThis.fetch = async (url, options) => {
    if (String(url).includes("api.github.com")) {
      dispatches.push(JSON.parse(options.body));
      return new Response(null, { status: 204 });
    }
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const e = env();
    const makeRequest = () => worker.fetch(new Request("https://worker.example/api/scan", {
      method: "POST",
      headers: { "content-type": "application/json", Authorization: "tma " + signedInitData(12345) },
      body: JSON.stringify({ command: "scan", mode: "manual", symbols: ["BTCUSDT"] }),
    }), e);
    const first = await makeRequest();
    assert.equal(first.status, 202);
    const firstBody = await first.json();
    const blocked = await makeRequest();
    assert.equal(blocked.status, 409);
    assert.equal((await blocked.json()).error, "scan_in_progress");
    e.UPDATES.scanRequests.get(firstBody.request_id).status = "completed";
    const second = await makeRequest();
    assert.equal(second.status, 202);
    const secondBody = await second.json();
    assert.notEqual(firstBody.request_id, secondBody.request_id);
    assert.equal(dispatches.length, 2);
    e.UPDATES.scanRequests.get(secondBody.request_id).status = "completed";

    e.UPDATES.scanRequests.set("stale-request", {
      request_id: "stale-request", user_id: "12345", command: "scan",
      status: "queued", created_at: Date.now() - 120_000,
    });
    const afterStale = await makeRequest();
    assert.equal(afterStale.status, 202);
    assert.equal(e.UPDATES.scanRequests.get("stale-request").status, "failed");
    assert.equal(dispatches.length, 3);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("fast smart discovery ranks live perpetuals without dispatching a GitHub workflow", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    const target = new URL(String(url));
    calls.push(target.pathname);
    if (target.pathname === "/futures/markets") {
      const items = [{ ticker_id: "BTCUSDT" }, { ticker_id: "ETHUSDT" }];
      for (let index = 2; index < 60; index++) items.push({ ticker_id: "COIN" + index + "USDT" });
      return new Response(JSON.stringify({ items }), { status: 200 });
    }
    if (target.pathname === "/futures/markets/stats") {
      const items = [
        { ticker_id: "BTCUSDT", quoteVolume: 2000 },
        { ticker_id: "ETHUSDT", quoteVolume: 1000 },
      ];
      for (let index = 2; index < 60; index++) {
        items.push({ ticker_id: "COIN" + index + "USDT", quoteVolume: 1000 - index });
      }
      return new Response(JSON.stringify({ items }), { status: 200 });
    }
    if (target.pathname === "/futures/udf/history") {
      const symbol = target.searchParams.get("symbol");
      const now = Math.floor(Date.now() / 1000);
      const last = Math.floor(now / 900) * 900 - 900;
      const direction = symbol === "BTCUSDT" ? 1 : -1;
      const t = [], o = [], h = [], l = [], close = [];
      for (let i = 0; i < 26; i++) {
        const price = 100 + direction * i;
        t.push(last - (25 - i) * 900);
        o.push(price - direction * 0.2);
        h.push(price + 0.5);
        l.push(price - 0.5);
        close.push(price);
      }
      return new Response(JSON.stringify({ s: "ok", t, o, h, l, c: close }), { status: 200 });
    }
    throw new Error("unexpected upstream URL " + target.pathname);
  };
  try {
    const publicMarketEnv = env();
    delete publicMarketEnv.T3_API_KEY;
    delete publicMarketEnv.T3_API_SECRET;
    const response = await worker.fetch(new Request("https://worker.example/api/discover", {
      method: "POST",
      headers: { "content-type": "application/json", Authorization: "tma " + signedInitData(12345) },
      body: "{}",
    }), publicMarketEnv);
    assert.equal(response.status, 200);
    const result = await response.json();
    assert.equal(result.ok, true);
    assert.equal(result.candidate.symbol, "BTCUSDT");
    assert.equal(result.candidate.direction, "LONG");
    assert.ok(result.candidate.score > 0);
    assert.equal(result.candidate.universe_count, 60);
    assert.equal(result.candidate.history_checked, 20);
    assert.equal(result.candidate.shortlist[0].symbol, "BTCUSDT");
    assert.equal(calls.filter(path => path === "/futures/udf/history").length, 20);
    assert.equal(calls.some(path => path.includes("api.github.com")), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
