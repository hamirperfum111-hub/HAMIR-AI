import test from "node:test";
import assert from "node:assert/strict";
import worker from "./worker.js";

class FakeKV {
  constructor() { this.values = new Map(); }
  async get(key) { return this.values.get(key) ?? null; }
  async put(key, value) { this.values.set(key, value); }
  async delete(key) { this.values.delete(key); }
}

function env() {
  return {
    TELEGRAM_BOT_TOKEN: "test-token",
    TELEGRAM_ADMIN_IDS: "12345",
    WEBHOOK_SECRET: "test-webhook-secret",
    GITHUB_TOKEN: "test-github-token",
    REPO_OWNER: "hamirperfum111-hub",
    REPO_NAME: "HAMIR-AI",
    WEBAPP_URL: "https://example.pages.dev/",
    UPDATES: new FakeKV(),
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

test("start sends panel web-app and admin action keyboards", async () => {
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
    assert.equal(calls[0].body.reply_markup.keyboard[0][0].web_app.url, "https://example.pages.dev/");
    assert.equal(calls[1].body.reply_markup.inline_keyboard[0][0].callback_data, "scan");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("non-admin cannot dispatch a scan", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push(String(url));
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
  try {
    const response = await worker.fetch(request({
      update_id: 11,
      message: { from: { id: 99999 }, chat: { id: 777 }, text: "/scan" },
    }), env());
    assert.equal(response.status, 200);
    assert.equal(calls.length, 1);
    assert.match(calls[0], /api\.telegram\.org/);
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
      message: { from: { id: 12345 }, chat: { id: 777 }, text: "/scan" },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.ok(dispatch);
    assert.deepEqual(JSON.parse(dispatch.options.body), {
      ref: "main", inputs: { chat_id: "777", command: "scan" },
    });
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
        from: { id: 12345 }, chat: { id: 777 },
        web_app_data: { data: JSON.stringify({ action: "report" }) },
      },
    }), env());
    assert.equal(response.status, 200);
    const dispatch = calls.find(call => call.url.includes("api.github.com"));
    assert.deepEqual(JSON.parse(dispatch.options.body).inputs, {
      chat_id: "777", command: "report",
    });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("duplicate Telegram update is handled only once", async () => {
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
      message: { from: { id: 12345 }, chat: { id: 777 }, text: "/scan" },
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
    assert.equal(calls.length, 2);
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
