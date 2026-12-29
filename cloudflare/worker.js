// Hamir Sniper production webhook worker; deploy marker 2026-12-20.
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

async function dispatchWorkflow(env, chatId, command, inputs = {}) {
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
      "user-agent": "Hamir-Sniper-Cloudflare-Worker",
      "x-github-api-version": "2022-11-28",
    },
    body: JSON.stringify({
      ref: "main",
      inputs: { chat_id: String(chatId), command, selected_symbols: JSON.stringify(inputs.symbols || []), scan_mode: inputs.mode === "smart" ? "smart" : "manual", request_id: String(inputs.requestId || "") },
    }),
  });
  if (response.status !== 204) {
    const details = await response.text();
    throw new Error(`GitHub workflow dispatch failed: ${response.status} ${details.slice(0, 300)}`);
  }
}

async function handleAction(env, chatId, userId, action, chatType = "private", details = {}) {
  if (action === "status") {
    await sendText(
      env,
      chatId,
      "وضعیت Hamir Sniper\n• سیگنال لحظه‌ای: HSLTC مستقل | 15m/30m با زمینه 1h\n• موتور طلا: مستقل | ستاپ 15m + فیلتر خبر و سشن\n• سوپرریسکی: موتور 5m با EMA200 | فقط تحقیق و تست کاغذی\n• انتشار سیگنال کانال: قفل تا اعتبارسنجی\n• معامله خودکار: غیرفعال؛ هیچ سفارشی ارسال نمی‌شود."
    );
    return;
  }
  if (action !== "scan" && action !== "gold_scan" && action !== "super_risky_scan" && action !== "report") {
    await sendText(env, chatId, "این عملیات در نسخه فعلی پشتیبانی نمی‌شود.");
    return;
  }
  if (chatType !== "private") {
    await sendText(env, chatId, "برای امنیت، Live Signal و گزارش فقط در گفت‌وگوی خصوصی با ربات اجرا می‌شوند.");
    return;
  }
  const admin = isAdmin(userId, env);
  if (action === "report" && !admin) {
    await sendText(env, chatId, "گزارش مدیریتی فقط برای مدیر ربات فعال است.");
    return;
  }
  const symbols = action === "gold_scan"
    ? ["XAUUSDT", "PAXGUSDT"]
    : Array.isArray(details.symbols) ? details.symbols : [];
  const mode = details.mode === "smart" ? "smart" : "manual";
  await dispatchWorkflow(env, chatId, action === "report" ? "report" : action === "gold_scan" ? "gold_scan" : action === "super_risky_scan" ? "super_risky_scan" : "scan", { symbols, mode });
  await sendText(
    env,
    chatId,
    action === "report"
      ? "درخواست گزارش معاملات آزمایشی ثبت شد. گزارش پس از اجرای پایش ارسال می‌شود."
      : action === "gold_scan"
        ? "درخواست موتور اختصاصی طلا ثبت شد؛ پس از بررسی داده و خبرهای رسمی، نتیجه همین‌جا ارسال می‌شود."
        : action === "super_risky_scan"
          ? "درخواست تحلیل مستقل سوپرریسکی ۵ دقیقه‌ای ثبت شد؛ نتیجه پژوهشی و بدون معامله واقعی پس از بررسی قیمت و دفتر سفارش ارسال می‌شود."
          : "درخواست اسکن ثبت شد. پس از پایان بررسی بازار، نتیجه همین‌جا ارسال می‌شود."
  );
}

async function recordPanelUser(env, message) {
  if (!env.UPDATES || message.chat?.type !== "private" || !message.from || message.from.is_bot) return;
  const now = Date.now();
  await env.UPDATES.prepare(
    "INSERT INTO panel_users (user_id,chat_id,username,first_name,last_name,language_code,first_seen,last_seen) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET chat_id=excluded.chat_id,username=excluded.username,first_name=excluded.first_name,last_name=excluded.last_name,language_code=excluded.language_code,last_seen=excluded.last_seen"
  ).bind(
    String(message.from.id), String(message.chat.id), message.from.username || null,
    message.from.first_name || null, message.from.last_name || null,
    message.from.language_code || null, now, now
  ).run();
}

async function handleMessage(env, message) {
  if (!message?.chat || !message?.from) return;
  const chatId = message.chat.id;
  const userId = message.from.id;
  await recordPanelUser(env, message);
  const userStatus = await env.UPDATES.prepare("SELECT blocked FROM panel_users WHERE user_id=?")
    .bind(String(userId)).first();
  if (userStatus?.blocked) {
    await sendText(env, chatId, "دسترسی این حساب به پنل توسط مدیر غیرفعال شده است.");
    return;
  }
  if (message.web_app_data?.data) {
    let payload;
    try {
      payload = JSON.parse(message.web_app_data.data);
    } catch {
      await sendText(env, chatId, "درخواست پنل معتبر نیست.");
      return;
    }
    await handleAction(env, chatId, userId, payload?.action, message.chat.type, payload);
    return;
  }

  const text = String(message.text || "").trim();
  const command = text.split(/\s+/, 1)[0].split("@", 1)[0].toLowerCase();
  if (text === "🔐 Verification · Coming Soon") {
    await sendText(env, chatId, "🔐 بخش احراز هویت به‌زودی فعال می‌شود.");
    return;
  }
  if (text === "🆘 Support") {
    await sendText(env, chatId, "برای دریافت پشتیبانی از طریق کانال رسمی اقدام کن:", {
      inline_keyboard: [[{ text: "🆘 Hamir Sniper Support", url: "https://t.me/Hamir_Ai_signal" }]],
    });
    return;
  }
  if (command === "/start" || command === "/help") {
    let webAppUrl = "";
    let welcomeImageUrl = "";
    if (message.chat.type === "private" && env.WEBAPP_URL) {
      const root = new URL(env.WEBAPP_URL);
      root.search = "";
      root.hash = "";
      root.searchParams.set("startapp", "home");
      webAppUrl = root.toString();
      const image = new URL(env.WEBAPP_URL);
      image.search = "";
      image.hash = "";
      image.pathname = image.pathname.replace(/\/$/, "") + "/welcome-hero.png";
      // Force Telegram to fetch the latest deployed artwork instead of reusing
      // a previously cached URL after the welcome image is replaced.
      image.searchParams.set("v", "hamir-sniper-welcome-20261228");
      welcomeImageUrl = image.toString();
    }
    if (webAppUrl) {
      // Every /start entry opens the dashboard root, not a stale result route.
      try {
        await telegram(env, "setChatMenuButton", {
          chat_id: chatId,
          menu_button: { type: "web_app", text: "ورود به پنل", web_app: { url: webAppUrl } },
        });
      } catch (error) {
        console.error("setChatMenuButton failed", String(error?.message || error).slice(0, 180));
      }
      const text = "🚀 Hamir Sniper\nبه پنل هوشمند تحلیل بازار خوش آمدی.\nبرای ورود، دکمه زیر را بزن؛ هر بار صفحه اصلی پنل نمایش داده می‌شود.";
      const keyboard = {
        keyboard: [[{ text: "🚀 ورود به پنل Hamir Sniper", web_app: { url: webAppUrl } }]],
        resize_keyboard: true,
        is_persistent: true,
      };
      try {
        await telegram(env, "sendPhoto", {
          chat_id: chatId,
          photo: welcomeImageUrl,
          caption: text,
          reply_markup: keyboard,
        });
      } catch (error) {
        console.error("Telegram welcome photo failed; sending text fallback:", String(error?.message || error).slice(0, 180));
        await sendText(env, chatId, text, keyboard);
      }
    } else {
      await sendText(env, chatId, "🚀 Hamir Sniper\nپنل فقط از گفت‌وگوی خصوصی و پس از تنظیم نشانی Mini App قابل ورود است.");
    }
    return;
  }
  if (command === "/whoami") {
    await sendText(env, chatId, `شناسه تلگرام: ${userId}\nدسترسی مدیر: ${isAdmin(userId, env) ? "فعال" : "غیرفعال"}\nوضعیت: فقط‌خواندنی؛ بدون ارسال سفارش.`);
  } else if (command === "/errors") {
    if (!isAdmin(userId, env)) {
      await sendText(env, chatId, "نمایش خطاهای فنی فقط برای مدیر ربات فعال است.");
      return;
    }
    const result = await env.UPDATES.prepare("SELECT update_id,received_at,error FROM telegram_updates WHERE status='failed' ORDER BY received_at DESC LIMIT 10").all();
    const rows = result.results || [];
    const report = rows.length ? rows.map(row => "#" + row.update_id + " | " + new Date(Number(row.received_at)).toISOString() + "\n" + String(row.error || "خطای نامشخص").replace(/(?:bot)?\d{8,}:[A-Za-z0-9_-]{20,}/g, "[REDACTED]").slice(0, 220)).join("\n\n") : "خطای ثبت‌شده‌ای در وب‌هوک وجود ندارد.";
    await sendText(env, chatId, "آخرین خطاهای وب‌هوک\n" + report);
  } else if (command === "/status") {
    await handleAction(env, chatId, userId, "status", message.chat.type);
  } else if (command === "/scan") {
    await handleAction(env, chatId, userId, "scan", message.chat.type);
  } else if (command === "/report") {
    await handleAction(env, chatId, userId, "report", message.chat.type);
  }
}

async function handleCallback(env, callback) {
  if (!callback?.message?.chat || !callback?.from) return;
  if (callback.data === "verification_coming_soon") {
    if (callback.id) {
      await telegram(env, "answerCallbackQuery", {
        callback_query_id: callback.id,
        text: "Verification به‌زودی فعال می‌شود.",
        show_alert: true,
      });
    }
    return;
  }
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
  async scheduled(controller, env, ctx) {
    // Cloudflare Cron is the reliable 15-minute trigger. GitHub Actions performs
    // the Python market analysis; this Worker only dispatches the read-only job.
    await dispatchWorkflow(env, "", "scan", { symbols: [], mode: "smart" });
  },

  async fetch(request, env) {

const PANEL_ORIGIN = "https://hamirperfum111-hub.github.io";

function panelHeaders() {
  return {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    "access-control-allow-origin": PANEL_ORIGIN,
    "access-control-allow-methods": "GET, POST, OPTIONS",
    "access-control-allow-headers": "Authorization, Content-Type, X-Hamir-Internal-Token",
    "vary": "Origin",
  };
}

function panelJson(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: panelHeaders() });
}

async function hmacSha256(keyBytes, message) {
  const key = await crypto.subtle.importKey("raw", keyBytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(message)));
}

function hex(bytes) {
  return Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
}

function telegramUserFromInitData(initData) {
  try {
    const raw = new URLSearchParams(initData).get("user");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

async function verifyTelegramInitData(initData, botToken) {
  if (!initData || !botToken || initData.length > 8192) return false;
  const params = new URLSearchParams(initData);
  const suppliedHash = params.get("hash");
  const authDate = Number(params.get("auth_date"));
  const now = Math.floor(Date.now() / 1000);
  if (!suppliedHash || !/^[a-f0-9]{64}$/i.test(suppliedHash)) return false;
  if (!Number.isFinite(authDate) || authDate > now + 60 || now - authDate > 86400) return false;
  params.delete("hash");
  const dataCheckString = Array.from(params.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, value]) => key + "=" + value)
    .join("\n");
  const secretKey = await hmacSha256(new TextEncoder().encode("WebAppData"), botToken);
  const calculated = hex(await hmacSha256(secretKey, dataCheckString));
  if (calculated.length !== suppliedHash.length) return false;
  let diff = 0;
  for (let i = 0; i < calculated.length; i++) diff |= calculated.charCodeAt(i) ^ suppliedHash.toLowerCase().charCodeAt(i);
  return diff === 0;
}

async function quickDiscoverMarkets(env) {
  const base = String(env.T3_API_BASE_URL || "https://apiv2.thetruetrade.io").replace(/\/+$/, "");
  if (Boolean(env.T3_API_KEY) !== Boolean(env.T3_API_SECRET)) {
    throw new Error("market_data_auth_misconfigured");
  }
  async function get(path, params = {}) {
    const query = new URLSearchParams(params).toString();
    const uri = path + (query ? "?" + query : "");
    const headers = { Accept: "application/json" };
    if (env.T3_API_KEY && env.T3_API_SECRET) {
      const timestamp = String(Date.now());
      const signature = hex(await hmacSha256(
        new TextEncoder().encode(env.T3_API_SECRET), timestamp + "GET" + uri,
      ));
      headers["X-API-Key"] = env.T3_API_KEY;
      headers["X-Timestamp"] = timestamp;
      headers["X-Signature"] = signature;
    }
    const response = await fetch(base + uri, {
      headers,
      signal: AbortSignal.timeout(4300),
    });
    if (!response.ok) throw new Error("market_data_http_" + response.status);
    return response.json();
  }
  function rows(payload) {
    if (Array.isArray(payload)) return payload;
    for (const key of ["items","data","markets","contracts","result"]) {
      const value = payload?.[key];
      if (Array.isArray(value)) return value;
      if (value && typeof value === "object") {
        for (const nested of ["items","data","markets","contracts"])
          if (Array.isArray(value[nested])) return value[nested];
      }
    }
    throw new Error("market_catalogue_invalid");
  }
  const [marketPayload, statsPayload] = await Promise.all([
    get("/futures/markets"), get("/futures/markets/stats"),
  ]);
  const stats = new Map(rows(statsPayload).map(row => [
    String(row.ticker_id || row.tickerId || row.symbol || row.market || ""),
    row,
  ]));
  const universe = rows(marketPayload).map(row => {
    const symbol = String(row.ticker_id || row.tickerId || row.symbol || row.market || "").toUpperCase();
    const stat = stats.get(symbol) || {};
    const volume = Number(stat.target_volume ?? stat.targetVolume ?? stat.quoteVolume ??
      stat.quoteVolume24h ?? stat.turnover ?? stat.turnover24hQuote ??
      row.target_volume ?? row.targetVolume ?? row.quoteVolume ?? row.turnover ?? 0);
    return { symbol, volume };
  }).filter(item => /^[A-Z0-9]{2,24}USDT$/.test(item.symbol) &&
    !["XAUUSDT","PAXGUSDT"].includes(item.symbol) && Number.isFinite(item.volume) && item.volume > 0)
    .sort((a,b) => b.volume-a.volume).slice(0,60);
  if (!universe.length) throw new Error("no_eligible_usdt_perpetuals");
  // Rank the 60-symbol liquid universe first, then inspect the top 20 by closed candles.
  // This keeps the fast path bounded without treating eight symbols as the whole market.
  const historyUniverse = universe.slice(0,20);
  const now = Math.floor(Date.now()/1000);
  const candles = await Promise.allSettled(historyUniverse.map(async item => {
    const interval = 900, countback = 26;
    const payload = await get("/futures/udf/history", {
      symbol:item.symbol, resolution:"15", from:String(now-interval*countback),
      to:String(now), countback:String(countback),
    });
    if (!payload || payload.s !== "ok" || !["t","o","h","l","c"].every(k=>Array.isArray(payload[k])))
      throw new Error("invalid_15m_history");
    const bars = payload.t.map((time,i)=>({time:Number(time),open:Number(payload.o[i]),
      high:Number(payload.h[i]),low:Number(payload.l[i]),close:Number(payload.c[i])}))
      .filter(x=>Number.isFinite(x.time+x.open+x.high+x.low+x.close) &&
        x.time+interval<=now && x.open>0 && x.high>=Math.max(x.open,x.close,x.low) &&
        x.low<=Math.min(x.open,x.close,x.high)).sort((a,b)=>a.time-b.time);
    if (bars.length < 20) throw new Error("insufficient_closed_15m_history");
    const recent = bars.slice(-20);
    const ranges = recent.slice(1).map((bar,i)=>Math.max(bar.high-bar.low,
      Math.abs(bar.high-recent[i].close),Math.abs(bar.low-recent[i].close)));
    const atr = ranges.slice(-14).reduce((a,b)=>a+b,0)/Math.min(14,ranges.length);
    const impulse = atr>0 ? (recent.at(-1).close-recent.at(-2).close)/atr : 0;
    const first = recent[0].close, last = recent.at(-1).close;
    const return6h = first>0 ? last/first-1 : 0;
    const path = recent.slice(1).reduce((sum,bar,i)=>sum+Math.abs(bar.close-recent[i].close),0);
    const persistence = path>0 ? (last>=first?1:-1)*Math.abs(last-first)/path : 0;
    return {...item,return6h,impulse,persistence};
  }));
  const valid = candles.map((result,i)=>result.status==="fulfilled"?result.value:null).filter(Boolean);
  if (!valid.length) throw new Error("discovery_history_unavailable");
  const percentile = (value, values, inverse=false) => {
    const less=values.filter(x=>x<value).length, equal=values.filter(x=>x===value).length;
    const score=100*(less+0.5*equal)/values.length;
    return inverse?100-score:score;
  };
  const returns=valid.map(x=>x.return6h), impulses=valid.map(x=>x.impulse), volumes=valid.map(x=>x.volume);
  const ranked=valid.map(item=>{
    // Discovery is a relative ranking stage, not a trade-entry gate.
    // Use modest directional thresholds so a neutral regime on one symbol
    // does not hide the strongest directional candidate in the wider universe.
    const side=item.persistence>0.02 || (Math.abs(item.persistence)<=0.02 && item.return6h>0.0005)?"LONG":
      item.persistence< -0.02 || (Math.abs(item.persistence)<=0.02 && item.return6h< -0.0005)?"SHORT":"NEUTRAL";
    const direction=side==="SHORT"?-1:1;
    const score=side==="NEUTRAL"?50:
      30*Math.max(0,direction*item.persistence)+
      25*percentile(item.return6h,returns,side==="SHORT")/100+
      20*percentile(item.impulse,impulses,side==="SHORT")/100+
      25*percentile(item.volume,volumes)/100;
    return {symbol:item.symbol,direction:side,score:Number(score.toFixed(1)),coverage:"100%"};
  }).sort((a,b)=>b.score-a.score || a.symbol.localeCompare(b.symbol));
  const shortlist = ranked.slice(0,5).map(item => ({
    symbol:item.symbol, direction:item.direction, score:item.score, coverage:item.coverage,
  }));
  return {
    ...ranked[0],
    universe_count: universe.length,
    history_checked: historyUniverse.length,
    shortlist,
  };
}

async function handlePanelApi(request, env, url) {
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: panelHeaders() });
  if (url.pathname === "/api/discover" && request.method === "POST") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))
        ) return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    const user = telegramUserFromInitData(initData);
    if (!user?.id) return panelJson({ ok: false, error: "telegram_user_required" }, 401);
    const blocked = await env.UPDATES.prepare("SELECT blocked FROM panel_users WHERE user_id=?")
      .bind(String(user.id)).first();
    if (blocked?.blocked) return panelJson({ ok: false, error: "user_blocked" }, 403);
    try {
      const candidate = await quickDiscoverMarkets(env);
      return panelJson({ ok: true, candidate, stage: "discovery_only" });
    } catch (error) {
      return panelJson({ ok: false, error: "smart_discovery_failed",
        detail: String(error?.message || error).slice(0, 180) }, 503);
    }
  }
  if (url.pathname === "/api/scan" && request.method === "POST") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    const user = telegramUserFromInitData(initData);
    if (!user?.id) return panelJson({ ok: false, error: "telegram_user_required" }, 401);
    const blocked = await env.UPDATES.prepare("SELECT blocked FROM panel_users WHERE user_id=?").bind(String(user.id)).first();
    if (blocked?.blocked) return panelJson({ ok: false, error: "user_blocked" }, 403);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    const command = payload?.command === "gold_scan" ? "gold_scan" : payload?.command === "super_risky_scan" ? "super_risky_scan" : payload?.command === "discover" ? "discover" : "scan";
    const mode = command === "discover" ? "smart" : payload?.mode === "smart" ? "smart" : "manual";
    const symbols = command === "gold_scan" ? ["XAUUSDT", "PAXGUSDT"] : payload?.symbols;
    if (!Array.isArray(symbols) || symbols.length > 60 || symbols.some(s => typeof s !== "string" || !/^[A-Z0-9]{2,24}USDT$/.test(s))) return panelJson({ ok: false, error: "invalid_symbols" }, 400);
    // Keep only one active scan per user because the forward paper ledger is
    // restored/saved as a shared cache. Completed scans can be repeated freely;
    // a queued request older than 90 seconds is marked stale and cannot lock
    // the panel indefinitely after a failed workflow callback.
    const pending = await env.UPDATES.prepare(
      "SELECT request_id,created_at FROM panel_scan_requests WHERE user_id=? AND status='queued' ORDER BY created_at DESC LIMIT 1"
    ).bind(String(user.id)).first();
    if (pending) {
      const ageMs = Date.now() - Number(pending.created_at || 0);
      if (ageMs < 90_000) {
        return panelJson({ ok: false, error: "scan_in_progress", request_id: pending.request_id }, 409);
      }
      await env.UPDATES.prepare(
        "UPDATE panel_scan_requests SET status='failed',error=?,completed_at=? WHERE request_id=? AND status='queued'"
      ).bind("stale_panel_scan_timeout", Date.now(), pending.request_id).run();
    }
    const requestId = crypto.randomUUID();
    await env.UPDATES.prepare("INSERT INTO panel_scan_requests (request_id,user_id,command,status,created_at) VALUES (?,?,?,'queued',?)")
      .bind(requestId, String(user.id), command, Date.now()).run();
    try {
      await dispatchWorkflow(env, "", command, { symbols, mode, requestId });
      return panelJson({ ok: true, request_id: requestId, status: "queued" }, 202);
    } catch (error) {
      await env.UPDATES.prepare("UPDATE panel_scan_requests SET status='failed',error=?,completed_at=? WHERE request_id=?")
        .bind(String(error?.message || error).slice(0,300), Date.now(), requestId).run();
      return panelJson({ ok: false, error: "dispatch_failed" }, 502);
    }
  }
  if (url.pathname === "/api/publish-signal" && request.method === "POST") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    const user = telegramUserFromInitData(initData);
    if (!user || !isAdmin(user.id, env)) return panelJson({ ok: false, error: "admin_required" }, 403);
    if (!env.TELEGRAM_CHAT_ID || !env.TELEGRAM_BOT_TOKEN) return panelJson({ ok: false, error: "channel_not_configured" }, 503);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    const requestId = String(payload?.request_id || "");
    const signalIndex = Number(payload?.signal_index);
    if (!/^[0-9a-f-]{36}$/i.test(requestId) || !Number.isInteger(signalIndex) || signalIndex < 0 || signalIndex > 19) return panelJson({ ok: false, error: "invalid_signal_reference" }, 400);
    const scan = await env.UPDATES.prepare("SELECT signals_json FROM panel_scan_requests WHERE request_id=? AND user_id=? AND status='completed'").bind(requestId, String(user.id)).first();
    if (!scan) return panelJson({ ok: false, error: "completed_scan_not_found" }, 404);
    let signals;
    try { signals = JSON.parse(scan.signals_json || "[]"); } catch { return panelJson({ ok: false, error: "stored_signals_invalid" }, 500); }
    const raw = signals[signalIndex];
    if (typeof raw !== "string") return panelJson({ ok: false, error: "signal_not_found" }, 404);
    const get = pattern => { const match = raw.match(pattern); return match ? match[1].trim() : null; };
    const symbol = get(/^([A-Z0-9]{2,24}USDT)\s*\|/m);
    const side = get(/\|\s*(LONG|SHORT)\s*$/m);
    const entry = get(/^Entry \(order book\):\s*([0-9.eE+-]+)/m);
    const stop = get(/^SL:\s*([0-9.eE+-]+)/m);
    const targets = get(/^TP1\/2\/3:\s*([^\n]+)/m);
    const setup = get(/^Setup:\s*([^|\n]+)/m);
    const signalCandle = get(/^Signal candle:\s*(.+)$/m);
    const candleMatch = signalCandle ? signalCandle.match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}) UTC$/) : null;
    const parsedSignalTime = candleMatch
      ? Date.UTC(Number(candleMatch[1]), Number(candleMatch[2]) - 1, Number(candleMatch[3]), Number(candleMatch[4]), Number(candleMatch[5])) / 1000
      : signalCandle ? Date.parse(signalCandle) / 1000 : NaN;
    const signalTime = Number.isFinite(parsedSignalTime) ? Math.floor(parsedSignalTime) : NaN;
    const timeframeMatch = raw.match(/\bTF:\s*(5m|15m|30m)\b/i);
    const timeframe = timeframeMatch ? timeframeMatch[1].toLowerCase() : "15m";
    if (!symbol || !side || !entry || !stop || !targets || !setup || !Number.isFinite(signalTime) || signalTime <= 0) return panelJson({ ok: false, error: "signal_fields_incomplete" }, 422);
    const tp = targets.split("/").map(v => Number(v.trim()));
    const prices = [Number(entry), Number(stop), ...tp];
    if (tp.length !== 3 || !prices.every(Number.isFinite) || prices.some(v => v <= 0)) return panelJson({ ok: false, error: "signal_prices_invalid" }, 422);
    const signalKey = [symbol, side, entry, stop, targets].join("|");
    const prior = await env.UPDATES.prepare("SELECT event_id,message_id FROM telegram_channel_events WHERE signal_key=? AND status='sent' LIMIT 1").bind(signalKey).first();
    if (prior) return panelJson({ ok: false, error: "signal_already_published", message_id: prior.message_id }, 409);
    const text = [
      "🎯 HAMIR SNIPER | سیگنال با تأیید مدیر",
      symbol + " · " + side,
      "Entry: " + entry,
      "Stop Loss: " + stop,
      "TP1: " + tp[0] + " · TP2: " + tp[1] + " · TP3: " + tp[2],
      "Setup: " + setup,
      "⏱ " + (get(/^Signal candle:\s*(.+)$/m) || "—"),
      "",
      "⚠️ تحلیل خودکار؛ پیش از ورود، قیمت و شرایط اجرای فعلی را بررسی کنید. معامله خودکار انجام نمی‌شود."
    ].join("\n");
    const eventId = crypto.randomUUID();
    try {
      const sent = await telegram(env, "sendMessage", { chat_id: env.TELEGRAM_CHAT_ID, text, disable_web_page_preview: true });
      await env.UPDATES.prepare("INSERT INTO telegram_channel_events (event_id,event_type,status,created_at,message_id,signal_key,symbol,side,error,details_json) VALUES (?,?,?,?,?,?,?,?,?,?)")
        .bind(eventId, "signal", "sent", Date.now(), String(sent.message_id), signalKey, symbol, side, null,
          JSON.stringify({ request_id: requestId, approved_by: String(user.id), signal_time: signalTime,
            entry: Number(entry), stop: Number(stop), tp1: tp[0], tp2: tp[1], tp3: tp[2],
            setup_type: setup, timeframe })).run();
      return panelJson({ ok: true, message_id: sent.message_id, symbol, side });
    } catch (error) {
      await env.UPDATES.prepare("INSERT INTO telegram_channel_events (event_id,event_type,status,created_at,message_id,signal_key,symbol,side,error,details_json) VALUES (?,?,?,?,?,?,?,?,?,?)")
        .bind(eventId, "signal", "failed", Date.now(), null, signalKey, symbol, side, String(error?.message || error).slice(0,500), JSON.stringify({ request_id: requestId, approved_by: String(user.id) })).run();
      return panelJson({ ok: false, error: "telegram_publish_failed", detail: String(error?.message || error).slice(0,240) }, 502);
    }
  }
  if (url.pathname === "/api/scan-result" && request.method === "GET") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    const user = telegramUserFromInitData(initData);
    const requestId = String(url.searchParams.get("request_id") || "");
    if (!/^[0-9a-f-]{36}$/i.test(requestId)) return panelJson({ ok: false, error: "invalid_request_id" }, 400);
    const row = await env.UPDATES.prepare("SELECT request_id,status,summary,signals_json,error,created_at,completed_at FROM panel_scan_requests WHERE request_id=? AND user_id=?")
      .bind(requestId, String(user.id)).first();
    if (!row) return panelJson({ ok: false, error: "request_not_found" }, 404);
    return panelJson({ ok: true, request: row });
  }
  if (url.pathname === "/internal/channel-event" && request.method === "POST") {
    const expected = String(env.WEBHOOK_SECRET || "");
    if (!expected || request.headers.get("X-Hamir-Internal-Token") !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    if (!["signal","news","test"].includes(payload?.event_type) || !["sent","failed"].includes(payload?.status)) return panelJson({ ok: false, error: "invalid_channel_event" }, 400);
    const eventId = String(payload.event_id || crypto.randomUUID()).slice(0, 160);
    await env.UPDATES.prepare("INSERT OR REPLACE INTO telegram_channel_events (event_id,event_type,status,created_at,message_id,signal_key,symbol,side,error,details_json) VALUES (?,?,?,?,?,?,?,?,?,?)")
      .bind(eventId, payload.event_type, payload.status, Date.now(),
        payload.message_id == null ? null : String(payload.message_id).slice(0, 80),
        payload.signal_key == null ? null : String(payload.signal_key).slice(0, 240),
        payload.symbol == null ? null : String(payload.symbol).slice(0, 32),
        payload.side == null ? null : String(payload.side).slice(0, 8),
        payload.error == null ? null : String(payload.error).slice(0, 500),
        JSON.stringify(payload.details || {}).slice(0, 2000)).run();
    return panelJson({ ok: true, event_id: eventId });
  }
  if (url.pathname === "/internal/scan-result" && request.method === "POST") {
    const expected = String(env.WEBHOOK_SECRET || "");
    if (!expected || request.headers.get("X-Hamir-Internal-Token") !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    if (typeof payload?.request_id !== "string" || !["completed","failed"].includes(payload.status)) return panelJson({ ok: false, error: "invalid_result" }, 400);
    const result = await env.UPDATES.prepare("UPDATE panel_scan_requests SET status=?,summary=?,signals_json=?,error=?,completed_at=? WHERE request_id=?")
      .bind(payload.status, String(payload.summary || "").slice(0,12000), JSON.stringify(Array.isArray(payload.signals) ? payload.signals.slice(0,20) : []), payload.error ? String(payload.error).slice(0,300) : null, Date.now(), payload.request_id).run();
    return panelJson({ ok: true, updated: Number(result.meta?.changes || 0) });
  }
  if (url.pathname === "/internal/channel-open-signals" && request.method === "GET") {
    const expected = String(env.WEBHOOK_SECRET || "");
    if (!expected || request.headers.get("X-Hamir-Internal-Token") !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    const result = await env.UPDATES.prepare(
      "SELECT e.event_id,e.message_id,e.signal_key,e.symbol,e.side,e.details_json," +
      "p.signal_id,p.signal_time,p.entry,p.stop,p.tp1,p.tp2,p.tp3,p.target_stage,p.status " +
      "FROM telegram_channel_events e JOIN paper_signals p " +
      "ON p.symbol=e.symbol AND p.side=e.side " +
      "AND p.signal_time=CAST(json_extract(e.details_json,'$.signal_time') AS INTEGER) " +
      "AND ABS(p.entry-CAST(json_extract(e.details_json,'$.entry') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.entry') AS REAL))*1e-7+1e-12 " +
      "WHERE e.event_type='signal' AND e.status='sent' AND p.status='OPEN' " +
      "ORDER BY p.signal_time ASC LIMIT 100"
    ).all();
    return panelJson({ ok: true, signals: result.results || [] });
  }
  if (url.pathname === "/internal/channel-advice" && request.method === "POST") {
    const expected = String(env.WEBHOOK_SECRET || "");
    if (!expected || request.headers.get("X-Hamir-Internal-Token") !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    const eventId = String(payload?.event_id || "");
    const fingerprint = String(payload?.fingerprint || "");
    const adviceCode = String(payload?.advice_code || "").slice(0, 80);
    const adviceText = String(payload?.advice_text || "").slice(0, 1600);
    const messageId = Number(payload?.message_id);
    if (!eventId || eventId.length > 160 || !fingerprint || fingerprint.length > 200 || !adviceCode || !adviceText || !Number.isInteger(messageId) || messageId <= 0) return panelJson({ ok: false, error: "invalid_advice_receipt" }, 400);
    const result = await env.UPDATES.prepare(
      "UPDATE telegram_channel_events SET details_json=json_set(COALESCE(details_json,'{}'),'$.advice_fingerprint',?,'$.advice_sent_at',?,'$.advice_message_id',?,'$.advice_code',?,'$.advice_text',?) " +
      "WHERE event_id=? AND event_type='signal' AND status='sent' " +
      "AND (json_extract(details_json,'$.advice_fingerprint') IS NULL OR json_extract(details_json,'$.advice_fingerprint')!=?)"
    ).bind(fingerprint, Date.now(), String(messageId), adviceCode, adviceText, eventId, fingerprint).run();
    return panelJson({ ok: true, updated: Number(result.meta?.changes || 0) });
  }
  if (url.pathname === "/internal/channel-outcomes" && request.method === "GET") {
    const expected = String(env.WEBHOOK_SECRET || "");
    if (!expected || request.headers.get("X-Hamir-Internal-Token") !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    const result = await env.UPDATES.prepare(
      "SELECT e.event_id,e.message_id,e.signal_key,e.symbol,e.side,e.details_json," +
      "p.status,p.exit_time,p.exit_price,p.net_return_pct,p.signal_id,p.target_stage " +
      "FROM telegram_channel_events e JOIN paper_signals p " +
      "ON p.symbol=e.symbol AND p.side=e.side " +
      "AND p.signal_time=CAST(json_extract(e.details_json,'$.signal_time') AS INTEGER) " +
      "AND ABS(p.entry-CAST(json_extract(e.details_json,'$.entry') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.entry') AS REAL))*1e-7+1e-12 " +
      "AND ABS(p.stop-CAST(json_extract(e.details_json,'$.stop') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.stop') AS REAL))*1e-7+1e-12 " +
      "AND ABS(p.tp1-CAST(json_extract(e.details_json,'$.tp1') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.tp1') AS REAL))*1e-7+1e-12 " +
      "AND ABS(p.tp2-CAST(json_extract(e.details_json,'$.tp2') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.tp2') AS REAL))*1e-7+1e-12 " +
      "AND ABS(p.tp3-CAST(json_extract(e.details_json,'$.tp3') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.tp3') AS REAL))*1e-7+1e-12 " +
      "WHERE e.event_type='signal' AND e.status='sent' AND p.status!='OPEN' " +
      "AND json_extract(e.details_json,'$.result_sent_at') IS NULL " +
      "ORDER BY p.exit_time ASC LIMIT 50"
    ).all();
    return panelJson({ ok: true, outcomes: result.results || [] });
  }
  if (url.pathname === "/internal/channel-outcome" && request.method === "POST") {
    const expected = String(env.WEBHOOK_SECRET || "");
    if (!expected || request.headers.get("X-Hamir-Internal-Token") !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    const eventId = String(payload?.event_id || "");
    if (!eventId || eventId.length > 160 || !Number.isInteger(Number(payload?.message_id)) || Number(payload.message_id) <= 0) return panelJson({ ok: false, error: "invalid_outcome_receipt" }, 400);
    const result = await env.UPDATES.prepare(
      "UPDATE telegram_channel_events SET details_json=json_set(COALESCE(details_json,'{}'),'$.result_sent_at',?,'$.result_message_id',?) WHERE event_id=? AND event_type='signal' AND status='sent' AND json_extract(details_json,'$.result_sent_at') IS NULL"
    ).bind(Date.now(), String(payload.message_id), eventId).run();
    return panelJson({ ok: true, updated: Number(result.meta?.changes || 0) });
  }
  if (url.pathname === "/internal/paper-ledger" && request.method === "GET") {
    const expected = String(env.WEBHOOK_SECRET || "");
    const supplied = request.headers.get("X-Hamir-Internal-Token") || "";
    if (!expected || supplied !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    const result = await env.UPDATES.prepare(
      "SELECT signal_id,symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,status,exit_time,exit_price,net_return_pct,bars_held,last_processed_time,stop_gap,same_bar_collision,max_favorable_r,max_adverse_r,stop_reason,target_stage,target_stage_time FROM paper_signals ORDER BY signal_time DESC LIMIT 10000"
    ).all();
    return panelJson({ ok: true, signals: result.results || [] });
  }
  if (url.pathname === "/internal/paper-ledger" && request.method === "POST") {
    const expected = String(env.WEBHOOK_SECRET || "");
    const supplied = request.headers.get("X-Hamir-Internal-Token") || "";
    if (!expected || supplied !== expected) return panelJson({ ok: false, error: "unauthorized" }, 401);
    let payload;
    try {
      const raw = await request.text();
      if (raw.length > 2000000) return panelJson({ ok: false, error: "payload_too_large" }, 413);
      payload = JSON.parse(raw);
    } catch {
      return panelJson({ ok: false, error: "invalid_json" }, 400);
    }
    const signals = payload && payload.signals;
    if (!Array.isArray(signals) || signals.length > 10000) return panelJson({ ok: false, error: "invalid_signals" }, 400);
    const statements = [];
    for (const item of signals) {
      const valid = item && typeof item.signal_id === "string" && item.signal_id.length <= 160
        && typeof item.symbol === "string" && item.symbol.length <= 32
        && ["LONG", "SHORT"].includes(item.side)
        && ["OPEN", "TP", "SL", "TIME"].includes(item.status)
        && [item.signal_time, item.entry, item.stop, item.tp1, item.tp2, item.tp3].every(Number.isFinite)
        && Number.isFinite(item.last_processed_time)
        && (item.exit_time == null || Number.isFinite(item.exit_time))
        && (item.exit_price == null || Number.isFinite(item.exit_price))
        && (item.net_return_pct == null || Number.isFinite(item.net_return_pct))
        && (item.max_favorable_r == null || Number.isFinite(item.max_favorable_r))
        && (item.max_adverse_r == null || Number.isFinite(item.max_adverse_r))
        && (item.stop_reason == null || typeof item.stop_reason === "string");
      if (!valid) return panelJson({ ok: false, error: "invalid_signal_record" }, 400);
      const legacyTimeExit = item.status === "TIME";
      const status = legacyTimeExit ? "OPEN" : item.status;
      const targetStage = legacyTimeExit ? 0 : Math.max(0, Math.min(3, Math.trunc(item.target_stage || 0)));
      const targetStageTime = legacyTimeExit ? null : (item.target_stage_time ?? null);
      const exitTime = legacyTimeExit ? null : (item.exit_time ?? null);
      const exitPrice = legacyTimeExit ? null : (item.exit_price ?? null);
      const netReturn = legacyTimeExit ? null : (item.net_return_pct ?? null);
      const sql = "INSERT INTO paper_signals (signal_id,symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,status,exit_time,exit_price,net_return_pct,bars_held,last_processed_time,stop_gap,same_bar_collision,max_favorable_r,max_adverse_r,stop_reason,target_stage,target_stage_time,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(signal_id) DO UPDATE SET status=excluded.status,exit_time=excluded.exit_time,exit_price=excluded.exit_price,net_return_pct=excluded.net_return_pct,bars_held=excluded.bars_held,stop_gap=excluded.stop_gap,same_bar_collision=excluded.same_bar_collision,max_favorable_r=excluded.max_favorable_r,max_adverse_r=excluded.max_adverse_r,stop_reason=excluded.stop_reason,target_stage=excluded.target_stage,target_stage_time=excluded.target_stage_time,updated_at=excluded.updated_at";
      statements.push(env.UPDATES.prepare(sql).bind(
        item.signal_id, item.symbol, item.side, String(item.setup_type || "UNKNOWN"),
        Math.trunc(item.signal_time), item.entry, item.stop, item.tp1, item.tp2, item.tp3,
        status, exitTime, exitPrice, netReturn,
        Math.max(0, Math.trunc(item.bars_held || 0)), Math.trunc(item.last_processed_time),
        item.stop_gap ? 1 : 0,
        item.same_bar_collision ? 1 : 0, Number(item.max_favorable_r || 0),
        Number(item.max_adverse_r || 0), item.stop_reason ?? null, targetStage, targetStageTime, Date.now()
      ));
    }
    // D1 batch avoids one network round trip per record. Validate the entire
    // payload first, then commit in bounded chunks to keep requests predictable.
    for (let offset = 0; offset < statements.length; offset += 50) {
      await env.UPDATES.batch(statements.slice(offset, offset + 50));
    }
    return panelJson({ ok: true, synced: statements.length });
  }
  if (url.pathname === "/api/admin-user" && request.method === "POST") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) {
      return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    }
    const adminUser = telegramUserFromInitData(initData);
    if (!adminUser || !isAdmin(adminUser.id, env)) return panelJson({ ok: false, error: "admin_required" }, 403);
    let payload;
    try { payload = await request.json(); } catch { return panelJson({ ok: false, error: "invalid_json" }, 400); }
    if (!/^[0-9]{1,24}$/.test(String(payload?.user_id || "")) || typeof payload?.blocked !== "boolean" || isAdmin(payload.user_id, env)) {
      return panelJson({ ok: false, error: "invalid_user_update" }, 400);
    }
    const result = await env.UPDATES.prepare("UPDATE panel_users SET blocked=? WHERE user_id=?")
      .bind(payload.blocked ? 1 : 0, String(payload.user_id)).run();
    return panelJson({ ok: true, updated: Number(result.meta?.changes || 0) });
  }

  if (url.pathname === "/api/admin-data" && request.method === "GET") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) {
      return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    }
    const user = telegramUserFromInitData(initData);
    if (!user || !isAdmin(user.id, env)) return panelJson({ ok: false, error: "admin_required" }, 403);
    const [users, failures, stops, signals, channelEvents] = await Promise.all([
      env.UPDATES.prepare("SELECT user_id,chat_id,username,first_name,last_name,language_code,first_seen,last_seen,blocked FROM panel_users ORDER BY last_seen DESC LIMIT 100").all(),
      env.UPDATES.prepare("SELECT update_id,received_at,completed_at,error FROM telegram_updates WHERE status='failed' ORDER BY received_at DESC LIMIT 30").all(),
      env.UPDATES.prepare("SELECT symbol,side,signal_time,entry,stop,exit_price,net_return_pct,stop_gap,same_bar_collision,max_favorable_r,max_adverse_r,stop_reason FROM paper_signals WHERE status='SL' ORDER BY exit_time DESC LIMIT 50").all(),
      env.UPDATES.prepare("SELECT signal_id,symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,status,exit_time,net_return_pct,bars_held,max_favorable_r,max_adverse_r,stop_reason,target_stage,target_stage_time FROM paper_signals ORDER BY signal_time DESC LIMIT 500").all(),
      env.UPDATES.prepare("SELECT event_id,event_type,status,created_at,message_id,signal_key,symbol,side,error FROM telegram_channel_events ORDER BY created_at DESC LIMIT 100").all(),
    ]);
    let channel = { configured: Boolean(env.TELEGRAM_CHAT_ID), checked: false, status: "not_configured", can_post_messages: false, error: null };
    if (env.TELEGRAM_CHAT_ID && env.TELEGRAM_BOT_TOKEN) {
      try {
        const meResponse = await fetch("https://api.telegram.org/bot" + env.TELEGRAM_BOT_TOKEN + "/getMe");
        const meData = await meResponse.json();
        if (!meResponse.ok || !meData.ok || !meData.result?.id) throw new Error(meData.description || "getMe_failed");
        const chatParams = new URLSearchParams({ chat_id: String(env.TELEGRAM_CHAT_ID) });
        const chatResponse = await fetch("https://api.telegram.org/bot" + env.TELEGRAM_BOT_TOKEN + "/getChat?" + chatParams.toString());
        const chatData = await chatResponse.json();
        if (!chatResponse.ok || !chatData.ok || !chatData.result?.id) throw new Error(chatData.description || "getChat_failed");
        let member = null;
        // getChatAdministrators is optional diagnostics. Do not fall back to
        // getChatMember for the bot itself: Telegram can return
        // "member list is inaccessible" even when getMe/getChat are valid.
        const adminResponse = await fetch("https://api.telegram.org/bot" + env.TELEGRAM_BOT_TOKEN + "/getChatAdministrators?" + chatParams.toString());
        const adminData = await adminResponse.json();
        if (adminResponse.ok && adminData.ok && Array.isArray(adminData.result)) {
          member = adminData.result.find(item => String(item.user?.id) === String(meData.result.id)) || null;
        }
        if (member) {
          channel = {
            configured: true,
            checked: true,
            status: String(member.status || "unknown"),
            can_post_messages: ["creator", "administrator"].includes(member.status) &&
              !(member.status === "administrator" && member.can_post_messages === false),
            error: null,
          };
        } else {
          channel = {
            configured: true,
            checked: true,
            status: "permission_unconfirmed",
            can_post_messages: false,
            error: null,
          };
        }
      } catch (error) {
        channel = { configured: true, checked: true, status: "check_failed", can_post_messages: false, error: String(error?.message || error).slice(0, 240) };
      }
    }
    return panelJson({
      ok: true,
      users: (users.results || []).map(user => ({ ...user, is_admin: isAdmin(user.user_id, env) })),
      failures: failures.results || [],
      stops: stops.results || [],
      signals: signals.results || [],
      channelEvents: channelEvents.results || [],
      channel,
      admin: { user_id: String(user.id), user_count: (users.results || []).length },
    });
  }

  if (url.pathname === "/api/candles" && request.method === "GET") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) {
      return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    }
    const panelUser = telegramUserFromInitData(initData);
    if (!panelUser || panelUser.id == null) return panelJson({ ok: false, error: "telegram_user_required" }, 401);
    const status = await env.UPDATES.prepare("SELECT blocked FROM panel_users WHERE user_id=?")
      .bind(String(panelUser.id)).first();
    if (status?.blocked) return panelJson({ ok: false, error: "user_blocked" }, 403);

    const symbol = String(url.searchParams.get("symbol") || "").toUpperCase();
    const resolution = String(url.searchParams.get("resolution") || "15");
    if (!/^[A-Z0-9]{2,24}USDT$/.test(symbol)) return panelJson({ ok: false, error: "invalid_symbol" }, 400);
    if (!["5", "15", "30", "60"].includes(resolution)) return panelJson({ ok: false, error: "invalid_resolution" }, 400);
    const requested = Number.parseInt(url.searchParams.get("countback") || "80", 10);
    const countback = Number.isFinite(requested) ? Math.max(30, Math.min(120, requested)) : 80;
    const now = Math.floor(Date.now() / 1000);
    const interval = Number(resolution) * 60;
    const params = new URLSearchParams([
      ["symbol", symbol],
      ["resolution", resolution],
      ["from", String(now - interval * (countback + 3))],
      ["to", String(now)],
      ["countback", String(countback + 3)],
    ]);
    const uri = "/futures/udf/history?" + params.toString();
    const base = String(env.T3_API_BASE_URL || "https://apiv2.thetruetrade.io").replace(/\/+$/, "");
    try {
      const headers = { Accept: "application/json" };
      if (env.T3_API_KEY || env.T3_API_SECRET) {
        if (!env.T3_API_KEY || !env.T3_API_SECRET) {
          return panelJson({ ok: false, error: "market_data_auth_misconfigured" }, 503);
        }
        const timestamp = String(Date.now());
        const signature = hex(await hmacSha256(
          new TextEncoder().encode(env.T3_API_SECRET),
          timestamp + "GET" + uri,
        ));
        headers["X-API-Key"] = env.T3_API_KEY;
        headers["X-Timestamp"] = timestamp;
        headers["X-Signature"] = signature;
      }
      const upstream = await fetch(base + uri, {
        headers,
        signal: AbortSignal.timeout(8000),
      });
      if (!upstream.ok) return panelJson({ ok: false, error: "market_data_upstream_error", upstream_status: upstream.status }, 502);
      const payload = await upstream.json();
      if (payload?.s === "no_data") {
        return panelJson({ ok: true, symbol, resolution, candles: [], stale: true, gap_count: 0, updated_at: Date.now() });
      }
      if (!payload || (payload.s && payload.s !== "ok")
          || !["t", "o", "h", "l", "c"].every(key => Array.isArray(payload[key]))) {
        return panelJson({ ok: false, error: "invalid_market_candle_response" }, 502);
      }
      const length = payload.t.length;
      if (!["o", "h", "l", "c"].every(key => payload[key].length === length)
          || (payload.v != null && (!Array.isArray(payload.v) || payload.v.length !== length))) {
        return panelJson({ ok: false, error: "inconsistent_market_candle_response" }, 502);
      }
      const unique = new Map();
      let liveCandle = null;
      for (let i = 0; i < length; i++) {
        const time = Number(payload.t[i]);
        const open = Number(payload.o[i]), high = Number(payload.h[i]);
        const low = Number(payload.l[i]), close = Number(payload.c[i]);
        const volume = payload.v == null ? 0 : Number(payload.v[i]);
        if (![time, open, high, low, close, volume].every(Number.isFinite)
            || !Number.isInteger(time) || time <= 0 || time % interval !== 0
            || Math.min(open, high, low, close) <= 0 || volume < 0
            || high < Math.max(open, close, low) || low > Math.min(open, close, high)) {
          return panelJson({ ok: false, error: "invalid_market_candle_values" }, 502);
        }
        const candle = { time, open, high, low, close, volume };
        if (time + interval <= now) unique.set(time, candle);
        else if (time <= now && (!liveCandle || time > liveCandle.time)) liveCandle = candle;
      }
      const candles = [...unique.values()].sort((a, b) => a.time - b.time).slice(-countback);
      const gapCount = candles.slice(1).reduce((count, candle, index) =>
        count + (candle.time - candles[index].time === interval ? 0 : 1), 0);
      const last = candles[candles.length - 1];
      if (liveCandle && last && liveCandle.time <= last.time) liveCandle = null;
      const stale = !last || now - (last.time + interval) > interval * 2;
      return panelJson({
        ok: true, symbol, resolution, candles, live_candle: liveCandle,
        stale, gap_count: gapCount,
        last_closed_at: last ? last.time + interval : null, updated_at: Date.now(),
      });
    } catch (error) {
      return panelJson({ ok: false, error: "market_data_unavailable", detail: String(error?.message || error).slice(0, 160) }, 502);
    }
  }

  if (url.pathname === "/api/panel-data" && request.method === "GET") {
    const authorization = request.headers.get("Authorization") || "";
    const initData = authorization.startsWith("tma ") ? authorization.slice(4) : "";
    if (!(await verifyTelegramInitData(initData, env.TELEGRAM_BOT_TOKEN))) {
      return panelJson({ ok: false, error: "telegram_auth_required" }, 401);
    }
    const panelUser = telegramUserFromInitData(initData);
    if (panelUser?.id != null) {
      const status = await env.UPDATES.prepare("SELECT blocked FROM panel_users WHERE user_id=?")
        .bind(String(panelUser.id)).first();
      if (status?.blocked) return panelJson({ ok: false, error: "user_blocked" }, 403);
    }
    const records = await env.UPDATES.prepare("SELECT signal_id,symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,status,exit_time,exit_price,net_return_pct,bars_held,stop_gap,same_bar_collision,max_favorable_r,max_adverse_r,stop_reason,target_stage,target_stage_time FROM paper_signals ORDER BY signal_time DESC LIMIT 300").all();
    const riskRequests = await env.UPDATES.prepare(
      "SELECT signals_json FROM panel_scan_requests WHERE user_id=? AND command='super_risky_scan' AND status='completed' ORDER BY completed_at DESC LIMIT 50"
    ).bind(String(panelUser?.id || "")).all();
    const riskHistory = [];
    for (const requestRow of (riskRequests.results || [])) {
      let requestSignals = [];
      try { requestSignals = JSON.parse(requestRow.signals_json || "[]"); } catch { requestSignals = []; }
      for (const rawSignal of requestSignals) {
        if (typeof rawSignal !== "string") continue;
        const id = rawSignal.match(/شناسه:\s*([A-Z0-9:._-]+)/)?.[1];
        const symbol = rawSignal.match(/(?:^|\n)([A-Z0-9]{2,24}USDT)\s*\|\s*(LONG|SHORT)/)?.[1];
        const side = rawSignal.match(/(?:^|\n)[A-Z0-9]{2,24}USDT\s*\|\s*(LONG|SHORT)/)?.[1];
        const entry = Number(rawSignal.match(/ورود اجرایی بررسی‌شده:\s*([0-9.eE+-]+)/)?.[1]);
        const stop = Number(rawSignal.match(/حد ضرر:\s*([0-9.eE+-]+)/)?.[1]);
        const target = Number(rawSignal.match(/هدف ساختاری:\s*([0-9.eE+-]+)/)?.[1]);
        const setup = rawSignal.match(/ستاپ:\s*([^\n]+)/)?.[1] || "M5_EMA200_SWEEP_RECLAIM";
        if (!id || !symbol || !side || ![entry, stop, target].every(Number.isFinite)) continue;
        const persisted = await env.UPDATES.prepare(
          "SELECT signal_id,symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,status,exit_time,exit_price,net_return_pct,bars_held,target_stage,target_stage_time FROM paper_signals WHERE signal_id=?"
        ).bind(id).first();
        const signalTime = Number(id.split(":").at(-2));
        riskHistory.push(persisted?.signal_id ? { ...persisted, user_id: String(panelUser.id) } : {
          signal_id: id, user_id: String(panelUser.id), symbol, side, setup_type: setup,
          signal_time: Number.isFinite(signalTime) ? signalTime : 0,
          entry, stop, tp1: target, tp2: target, tp3: target,
          status: "OPEN", exit_time: null, exit_price: null, net_return_pct: null, bars_held: 0,
        });
      }
    }
    const adviceRows = await env.UPDATES.prepare(
      "SELECT p.signal_id,p.symbol,p.side,p.signal_time," +
      "json_extract(e.details_json,'$.advice_code') AS advice_code," +
      "json_extract(e.details_json,'$.advice_text') AS advice_text," +
      "json_extract(e.details_json,'$.advice_sent_at') AS advice_sent_at " +
      "FROM telegram_channel_events e JOIN paper_signals p " +
      "ON p.symbol=e.symbol AND p.side=e.side " +
      "AND p.signal_time=CAST(json_extract(e.details_json,'$.signal_time') AS INTEGER) " +
      "AND ABS(p.entry-CAST(json_extract(e.details_json,'$.entry') AS REAL)) <= ABS(CAST(json_extract(e.details_json,'$.entry') AS REAL))*1e-7+1e-12 " +
      "WHERE e.event_type='signal' AND e.status='sent' AND p.status='OPEN' " +
      "AND json_extract(e.details_json,'$.advice_text') IS NOT NULL " +
      "ORDER BY json_extract(e.details_json,'$.advice_sent_at') DESC LIMIT 100"
    ).all();
    const aggregate = await env.UPDATES.prepare("SELECT COUNT(*) AS total,SUM(CASE WHEN status='OPEN' THEN 1 ELSE 0 END) AS open_count,SUM(CASE WHEN status='TP' THEN 1 ELSE 0 END) AS tp_count,SUM(CASE WHEN status='SL' THEN 1 ELSE 0 END) AS sl_count,SUM(CASE WHEN status!='OPEN' AND net_return_pct>0 THEN 1 ELSE 0 END) AS profitable,SUM(CASE WHEN status!='OPEN' AND net_return_pct<0 THEN 1 ELSE 0 END) AS losing,AVG(CASE WHEN status!='OPEN' THEN net_return_pct END) AS avg_net_return FROM paper_signals").first();
    return panelJson({ ok: true, signals: records.results || [], risk_history: riskHistory, advice: adviceRows.results || [], stats: aggregate || {}, updated_at: Date.now() });
  }
  return panelJson({ ok: false, error: "not_found" }, 404);
}


    const url = new URL(request.url);
    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/internal/")) {
      return handlePanelApi(request, env, url);
    }
    if (request.method === "GET" && url.pathname === "/health") {
      return new Response("Hamir Sniper webhook is ready", { status: 200 });
    }
    if (request.method !== "POST" || url.pathname !== "/webhook") {
      return new Response("Not found", { status: 404 });
    }
    if (!env.WEBHOOK_SECRET || request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
      return new Response("Unauthorized", { status: 401 });
    }
    if (!env.UPDATES) return new Response("UPDATES D1 binding is required", { status: 503 });

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("Invalid JSON", { status: 400 });
    }
    if (!Number.isInteger(update?.update_id)) {
      return new Response("Invalid Telegram update", { status: 400 });
    }
    try {
      const insert = await env.UPDATES.prepare(
        "INSERT OR IGNORE INTO telegram_updates (update_id, status, received_at) VALUES (?, 'processing', ?)"
      ).bind(update.update_id, Date.now()).run();
      if (!insert.success) throw new Error("D1 update claim failed");
      if (typeof insert.meta?.changes !== "number") {
        throw new Error("D1 did not return an affected-row count");
      }
      if (insert.meta.changes === 0) return new Response("OK", { status: 200 });

      try {
        if (update.message) await handleMessage(env, update.message);
        else if (update.callback_query) await handleCallback(env, update.callback_query);
        await env.UPDATES.prepare(
          "UPDATE telegram_updates SET status = 'done', completed_at = ? WHERE update_id = ?"
        ).bind(Date.now(), update.update_id).run();
        if (update.update_id % 500 === 0) {
          await env.UPDATES.prepare(
            "DELETE FROM telegram_updates WHERE received_at < ?"
          ).bind(Date.now() - 14 * 24 * 60 * 60 * 1000).run();
        }
        return new Response("OK", { status: 200 });
      } catch (error) {
        const message = String(error?.message || error).slice(0, 300);
        await env.UPDATES.prepare(
          "UPDATE telegram_updates SET status = 'failed', completed_at = ?, error = ? WHERE update_id = ?"
        ).bind(Date.now(), message, update.update_id).run();
        console.error("Hamir webhook update failed", message);
        // Keep the unique update_id claim. Telegram retries must not dispatch the
        // same admin action twice; the user can explicitly send the command again.
        try {
          if (update.message?.chat?.id) {
            await sendText(env, update.message.chat.id, "پردازش درخواست با خطا روبه‌رو شد؛ ممکن است درخواست به مرحله اجرا رسیده باشد. برای جلوگیری از اجرای تکراری، فعلاً دوباره کلیک نکن. مدیر می‌تواند با دستور /errors علت را بررسی کند.");
          }
        } catch (notifyError) {
          console.error("Could not send webhook failure notice", notifyError?.message || notifyError);
        }
        return new Response("OK", { status: 200 });
      }
    } catch (error) {
      console.error("Hamir webhook D1 claim failed", error?.message || error);
      return new Response("Webhook storage unavailable", { status: 503 });
    }
  },
};
