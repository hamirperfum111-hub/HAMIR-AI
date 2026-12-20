const TELEGRAM_API = "https://api.telegram.org";
const GITHUB_API = "https://api.github.com";

function adminSet(env) {
  return new Set(String(env.TELEGRAM_ADMIN_IDS || "").split(/[\s,]+/).filter(Boolean));
}

export function isAdmin(userId, env) {
  return userId !== undefined && userId !== null && adminSet(env).has(String(userId));
}

async function telegram(env, method, payload) {
  const response = await fetch(`${TELEGRAM_API}/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok || !result.ok) {
    throw new Error(`Telegram ${method} failed: ${result.description || response.status}`);
  }
  return result.result;
}

async function sendText(env, chatId, text, replyMarkup) {
  const payload = { chat_id: chatId, text, disable_web_page_preview: true };
  if (replyMarkup) payload.reply_markup = replyMarkup;
  return telegram(env, "sendMessage", payload);
}

async function dispatchWorkflow(env, chatId, command) {
  if (!env.GITHUB_TOKEN) throw new Error("GITHUB_TOKEN is not configured");
  const owner = env.REPO_OWNER || "hamirperfum111-hub";
  const repo = env.REPO_NAME || "HAMIR-AI";
  const url = `${GITHUB_API}/repos/${owner}/${repo}/actions/workflows/hamir-scan.yml/dispatches`;
  const response = await fetch(url, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "content-type": "application/json",
      "x-github-api-version": "2022-11-28",
    },
    body: JSON.stringify({
      ref: "main",
      inputs: { chat_id: String(chatId), command },
    }),
  });
  if (response.status !== 204) {
    const details = await response.text();
    throw new Error(`GitHub workflow dispatch failed: ${response.status} ${details.slice(0, 300)}`);
  }
}

async function handleAction(env, chatId, userId, action, chatType = "private") {
  if (action === "status") {
    await sendText(
      env,
      chatId,
      "وضعیت Hamir Sniper\n• موتور تحلیل: آزمایشی و فقط‌خواندنی\n• اتصال صرافی: هنگام اسکن بررسی می‌شود\n• انتشار سیگنال: قفل ایمنی فعال\n• معامله خودکار: غیرفعال؛ هیچ سفارشی ارسال نمی‌شود."
    );
    return;
  }
  if (action !== "scan" && action !== "report") {
    await sendText(env, chatId, "این عملیات در نسخه فعلی پشتیبانی نمی‌شود.");
    return;
  }
  if (!isAdmin(userId, env)) {
    await sendText(env, chatId, "این بخش فقط برای مدیر ربات فعال است.");
    return;
  }
  if (chatType !== "private") {
    await sendText(env, chatId, "برای امنیت، اسکن و گزارش فقط در گفت‌وگوی خصوصی با ربات اجرا می‌شود.");
    return;
  }
  await dispatchWorkflow(env, chatId, action);
  await sendText(
    env,
    chatId,
    action === "scan"
      ? "درخواست اسکن ثبت شد. پس از پایان بررسی بازار، نتیجه همین‌جا ارسال می‌شود."
      : "درخواست گزارش معاملات آزمایشی ثبت شد. گزارش پس از اجرای پایش ارسال می‌شود."
  );
}

async function handleMessage(env, message) {
  if (!message?.chat || !message?.from) return;
  const chatId = message.chat.id;
  const userId = message.from.id;
  if (message.web_app_data?.data) {
    let payload;
    try {
      payload = JSON.parse(message.web_app_data.data);
    } catch {
      await sendText(env, chatId, "درخواست پنل معتبر نیست.");
      return;
    }
    await handleAction(env, chatId, userId, payload?.action, message.chat.type);
    return;
  }

  const text = String(message.text || "").trim();
  const command = text.split(/\s+/, 1)[0].split("@", 1)[0].toLowerCase();
  if (command === "/start" || command === "/help") {
    const panel = env.WEBAPP_URL && message.chat.type === "private"
      ? {
          keyboard: [[{
            text: "🎯 ورود به پنل Hamir Sniper",
            web_app: { url: env.WEBAPP_URL },
          }]],
          resize_keyboard: true,
          is_persistent: true,
        }
      : undefined;
    await sendText(
      env,
      chatId,
      "🤖 Hamir Sniper\nربات از طریق Webhook فعال است. موتور تحلیل فقط‌خواندنی و انتشار سیگنال همچنان قفل است.",
      panel
    );
    await sendText(env, chatId, "برای استفاده از امکانات مدیریتی:", {
      inline_keyboard: [
        [{ text: "🔎 اسکن بازار", callback_data: "scan" }],
        [{ text: "📊 وضعیت موتور", callback_data: "status" }],
        [{ text: "📈 گزارش معاملات آزمایشی", callback_data: "report" }],
      ],
    });
    return;
  }
  if (command === "/status") {
    await handleAction(env, chatId, userId, "status", message.chat.type);
  } else if (command === "/scan") {
    await handleAction(env, chatId, userId, "scan", message.chat.type);
  } else if (command === "/report") {
    await handleAction(env, chatId, userId, "report", message.chat.type);
  }
}

async function handleCallback(env, callback) {
  if (!callback?.message?.chat || !callback?.from) return;
  if (callback.id) {
    await telegram(env, "answerCallbackQuery", { callback_query_id: callback.id });
  }
  await handleAction(
    env,
    callback.message.chat.id,
    callback.from.id,
    String(callback.data || ""),
    callback.message.chat.type
  );
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") {
      return new Response("Hamir Sniper webhook is ready", { status: 200 });
    }
    if (request.method !== "POST" || url.pathname !== "/webhook") {
      return new Response("Not found", { status: 404 });
    }
    if (!env.WEBHOOK_SECRET || request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
      return new Response("Unauthorized", { status: 401 });
    }
    if (!env.UPDATES) return new Response("UPDATES KV binding is required", { status: 503 });

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("Invalid JSON", { status: 400 });
    }
    if (!Number.isInteger(update?.update_id)) {
      return new Response("Invalid Telegram update", { status: 400 });
    }
    const key = `telegram-update:${update.update_id}`;
    try {
      if (await env.UPDATES.get(key)) return new Response("OK", { status: 200 });
      await env.UPDATES.put(key, "processing", { expirationTtl: 300 });
      if (update.message) await handleMessage(env, update.message);
      else if (update.callback_query) await handleCallback(env, update.callback_query);
      await env.UPDATES.put(key, "done", { expirationTtl: 86400 });
      return new Response("OK", { status: 200 });
    } catch (error) {
      await env.UPDATES.delete(key);
      console.error("Hamir webhook update failed", error?.message || error);
      return new Response("Webhook processing failed", { status: 500 });
    }
  },
};
