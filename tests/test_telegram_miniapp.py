from __future__ import annotations

import asyncio
from types import SimpleNamespace

from telegram import ReplyKeyboardMarkup

from hamir_ai import telegram_bot


class FakeMessage:
    def __init__(self):
        self.calls = []

    async def reply_text(self, text, reply_markup=None):
        self.calls.append({"text": text, "reply_markup": reply_markup})


def test_start_shows_only_one_entry_button_to_the_home_panel(monkeypatch):
    url = "https://hamirperfum111-hub.github.io/HAMIR-AI/"
    monkeypatch.setattr(telegram_bot.settings, "telegram_webapp_url", url)
    message = FakeMessage()
    update = SimpleNamespace(message=message)

    asyncio.run(telegram_bot._start(update, SimpleNamespace()))

    assert len(message.calls) == 1
    panel_keyboard = message.calls[0]["reply_markup"]
    assert isinstance(panel_keyboard, ReplyKeyboardMarkup)
    panel_button = panel_keyboard.keyboard[0][0]
    assert panel_button.text == "🚀 ورود به پنل Hamir Sniper"
    assert panel_button.web_app.url == url
    assert "صفحه اصلی پنل" in message.calls[0]["text"]


def test_start_without_mini_app_url_does_not_expose_scan_actions(monkeypatch):
    monkeypatch.setattr(telegram_bot.settings, "telegram_webapp_url", None)
    message = FakeMessage()
    update = SimpleNamespace(message=message)

    asyncio.run(telegram_bot._start(update, SimpleNamespace()))

    assert len(message.calls) == 1
    assert message.calls[0]["reply_markup"] is None
    assert "TELEGRAM_WEBAPP_URL" in message.calls[0]["text"]


def test_selected_symbols_are_normalized_and_deduplicated():
    from hamir_ai.telegram_bot import normalize_requested_symbols

    assert normalize_requested_symbols(["btcusdt", "ETHUSDT", "BTCUSDT"]) == {
        "BTCUSDT", "ETHUSDT"
    }


def test_empty_selection_means_smart_market_universe():
    from hamir_ai.telegram_bot import normalize_requested_symbols

    assert normalize_requested_symbols([]) is None
    assert normalize_requested_symbols(None) is None


def test_selected_symbols_reject_invalid_contract_names():
    import pytest
    from hamir_ai.telegram_bot import normalize_requested_symbols

    with pytest.raises(ValueError):
        normalize_requested_symbols(["BTCUSDT", "../../secret"])
    with pytest.raises(ValueError):
        normalize_requested_symbols(["BTCUSDT"] * 61)


def test_deployed_mini_app_has_aurora_default_and_snowa_alternative():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert '<body data-theme="aurora">' in html
    assert 'body[data-theme="aurora"] .glass' in html
    assert "THEME_NAMES={snowa:'اسنوا',aurora:'آرورا'}" in html
    assert "localStorage.getItem('hamir-sniper-theme')||'aurora'" in html
    assert 'onclick="toggleTheme()"' in html
    assert 'پنل اختصاصی' in html


def test_deployed_mini_app_has_real_candlestick_chart_and_refresh():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert 'id="signalCandleChart"' in html
    assert "function candleSvg(candles,signal,liveCandle)" in html
    assert "data.live_candle" in html
    assert "['TP3',Number(signal.tp3)" in html
    assert "['TP2',Number(signal.tp2)" in html
    assert "/api/candles?symbol=" in html
    assert "resolution='+encodeURIComponent(resolution)+'&countback=80" in html
    assert "async function loadCandidateCandles(symbol,targetId,resolution='15')" in html
    # Market-only charts call candleSvg with signal=null; the chart footer must
    # therefore use optional access instead of dereferencing signal.symbol.
    assert "escapeHtml(signal?.symbol||'بازار')" in html
    assert "https://hamir-sniper-telegram-webhook.hamirperfum111.workers.dev/api/discover" in html
    assert "signal:AbortSignal.timeout(5500)" in html
    assert "selected.clear();selected.add(base);renderCoins();openPage('analysis')" in html
    assert "id=\"analysisMarketChart\"" in html
    assert "id=\"goldMarketChart\"" in html
    assert "id=\"riskMarketChart\"" in html
    assert "},60000);" in html


def test_admin_panel_load_is_independent_from_paper_history_api():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    start = html.index("async function loadPanelData()")
    end = html.index("renderCoins();", start)
    loader = html[start:end]
    assert "loadAdminData();try{" in loader
    assert "renderCalendar();loadAdminData()" not in loader

def test_scan_result_polling_reuses_captured_telegram_init_data():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    start = html.index("async function pollPanelScan(")
    end = html.index("\nfunction requestScan()", start)
    poller = html[start:end]
    assert "async function pollPanelScan(requestId,initData,pageId='scanResult')" in poller
    assert "Authorization:'tma '+initData" in poller
    assert "Authorization:'tma '+tg.initData" not in poller


def test_super_risky_panel_action_refreshes_research_report_without_live_publish():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert "async function requestRiskScan()" in html
    assert "openPage('strategyRisk')" in html
    assert "await loadAdminData()" in html
    assert "سیگنال زنده ندارد" in html
    assert "async function requestRiskScan(){openPage('risky')" in html


def test_deployed_mini_app_has_unique_static_dom_ids():
    from collections import Counter
    from html.parser import HTMLParser
    from pathlib import Path

    class IdCollector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.ids = []

        def handle_starttag(self, tag, attrs):
            self.ids.extend(value for key, value in attrs if key == "id" and value)

    parser = IdCollector()
    parser.feed(Path("webapp/index.html").read_text(encoding="utf-8"))
    duplicates = sorted(key for key, count in Counter(parser.ids).items() if count > 1)
    assert duplicates == []


def test_gold_scan_has_a_dedicated_result_page_and_recovery_route():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert 'id="goldResult"' in html
    assert 'id="goldResultContent"' in html
    assert "activeResultPageId=action==='discover'?'discoveryResult':action==='gold_scan'?'goldResult':action==='super_risky_scan'?'risky':'scanResult'" in html
    assert "pollPanelScan(data.request_id,initData,activeResultPageId)" in html
    assert "localStorage.setItem('hamir-sniper-pending-page',activeResultPageId)" in html


def test_super_risky_report_stays_inside_its_own_module_page():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert 'id="riskResearchReport"' in html
    assert "async function requestRiskScan(){openPage('risky')" in html


def test_mini_app_launch_stays_on_home_unless_resume_is_explicit():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert '<section class="page active" id="home">' in html
    assert "renderCoins();renderCalendar();openPage('home');loadPanelData();" in html
    assert "if(tg?.initDataUnsafe?.start_param==='resume')resumePendingScan();" not in html


def test_smart_discovery_highlights_selected_coin_on_analysis_page_before_signal():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert 'id="discoveryResult"' in html
    assert "activeResultPageId=action==='discover'?'discoveryResult'" in html
    assert "openPage(action==='discover'?'analysis':activeResultPageId)" in html
    assert "selected.clear();selected.add(base);renderCoins();" in html
    assert 'id="smartCandidateChart"' in html
    assert "صدور سیگنال برای " in html
    assert "این رتبه‌بندی به‌تنهایی سیگنال ورود نیست." in html


def test_chart_loader_surfaces_auth_and_market_data_errors():
    from pathlib import Path

    html = Path("webapp/index.html").read_text(encoding="utf-8")
    assert "signal:AbortSignal.timeout(12000)" in html
    assert "کندل کافی برای رسم نمودار دریافت نشد." in html
    assert "نمودار واقعی نمایش داده نشد" in html
