/* 순길 님의 브리핑 — 종목/지수 차트 모달 (정적 GitHub Pages용)
 *
 * 백엔드가 없으므로 TradingView 공식 무료 위젯(tv.js)으로 캔들을 띄우고,
 * 위젯이 막히거나 티커가 안 잡히면 야후 파이낸스 / 네이버 금융 / 인베스팅닷컴
 * 링크를 대신 제공합니다. 분봉(3·15·30분)은 위젯 안에서도 바꿀 수 있습니다.
 *
 * 사용법: 페이지 어디든 <div class="ticker" data-ticker="NVDA" data-name="엔비디아">
 *         처럼 data-ticker 를 붙이면 클릭 시 모달이 열립니다.
 *         모달 마크업은 id="chartModal" (아래 HTML 참고).
 */
(function () {
  "use strict";

  /* 지수·한글 이름 → TradingView 심볼 / 대체 링크 */
  var SPECIAL = {
    "다우": { tv: "DJ:DJI", yahoo: "^DJI" },
    "다우존스": { tv: "DJ:DJI", yahoo: "^DJI" },
    "S&P 500": { tv: "SP:SPX", yahoo: "^GSPC" },
    "S&P500": { tv: "SP:SPX", yahoo: "^GSPC" },
    "나스닥": { tv: "NASDAQ:IXIC", yahoo: "^IXIC" },
    "나스닥 종합": { tv: "NASDAQ:IXIC", yahoo: "^IXIC" },
    "러셀 2000": { tv: "TVC:RUT", yahoo: "^RUT" },
    "필라 반도체": { tv: "TVC:SOX", yahoo: "^SOX" },
    "필라델피아 반도체": { tv: "TVC:SOX", yahoo: "^SOX" },
    "코스피": { tv: "KRX:KOSPI", yahoo: "^KS11" },
    "코스닥": { tv: "KRX:KOSDAQ", yahoo: "^KQ11" },
    "비트코인": { tv: "BITSTAMP:BTCUSD", yahoo: "BTC-USD" },
    "BTC": { tv: "BITSTAMP:BTCUSD", yahoo: "BTC-USD" },
    "WTI": { tv: "NYMEX:CL1!", yahoo: "CL=F" },
    "금": { tv: "COMEX:GC1!", yahoo: "GC=F" },
    "미 10년물": { tv: "TVC:US10Y", yahoo: "^TNX" }
  };

  var IVS = { "1d": "D", "3m": "3", "15m": "15", "30m": "30" };
  var state = { ticker: "", name: "", iv: "1d" };
  var tvLoading = false, tvCallbacks = [];

  function el(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function isKr(t) { return /^\d{6}$/.test(t); }

  function resolve(ticker, name) {
    var key = (ticker || "").trim();
    if (SPECIAL[key]) {
      var sp = SPECIAL[key];
      return { tv: sp.tv, yahoo: sp.yahoo, kr: false, display: sp.tv };
    }
    if (!key && name) {
      var m = String(name).match(/\(([A-Za-z0-9.^!:]{1,12})\)/);
      if (m) key = m[1];
      else if (SPECIAL[name]) {
        var sn = SPECIAL[name];
        return { tv: sn.tv, yahoo: sn.yahoo, kr: false, display: sn.tv };
      }
    }
    key = key.toUpperCase();
    if (isKr(key)) return { tv: "KRX:" + key, yahoo: null, kr: true, display: "KRX:" + key };
    return { tv: key, yahoo: key, kr: false, display: key };
  }

  function links(info, name) {
    var out = [];
    out.push('<a href="https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(info.tv) +
      '" target="_blank" rel="noopener">TradingView에서 크게 보기 ↗</a>');
    if (info.kr) {
      out.push('<a href="https://finance.naver.com/item/main.naver?code=' + encodeURIComponent(info.tv.replace("KRX:", "")) +
        '" target="_blank" rel="noopener">네이버 금융 ↗</a>');
    } else if (info.yahoo) {
      out.push('<a href="https://finance.yahoo.com/quote/' + encodeURIComponent(info.yahoo) +
        '" target="_blank" rel="noopener">야후 파이낸스 ↗</a>');
    }
    out.push('<a href="https://www.investing.com/search/?q=' + encodeURIComponent(name || info.tv) +
      '" target="_blank" rel="noopener">인베스팅닷컴 ↗</a>');
    return out.join("");
  }

  function ensureTv(cb) {
    if (window.TradingView && window.TradingView.widget) return cb(true);
    tvCallbacks.push(cb);
    if (tvLoading) return;
    tvLoading = true;
    var s = document.createElement("script");
    s.src = "https://s3.tradingview.com/tv.js";
    s.async = true;
    s.onload = function () { flush(true); };
    s.onerror = function () { flush(false); };
    document.head.appendChild(s);
  }
  function flush(ok) {
    tvLoading = false;
    var cbs = tvCallbacks; tvCallbacks = [];
    cbs.forEach(function (f) { try { f(ok && window.TradingView && window.TradingView.widget); } catch (e) {} });
  }

  function widgetFail(info) {
    var box = el("tvChart");
    if (!box) return;
    box.innerHTML = '<div class="tv-msg">차트 위젯을 불러오지 못했어요.<br>' +
      '아래 링크에서 바로 확인하실 수 있습니다.' +
      (info ? '<br><b>' + esc(info.display) + '</b>' : "") + "</div>";
  }

  function drawWidget() {
    var box = el("tvChart");
    if (!box) return;
    var info = resolve(state.ticker, state.name);
    var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    box.innerHTML = '<div class="tv-msg">차트를 불러오는 중…</div>';
    ensureTv(function (ok) {
      if (!ok || !info.tv) { widgetFail(info); return; }
      box.innerHTML = "";
      try {
        /* eslint-disable no-new */
        new window.TradingView.widget({
          container_id: "tvChart",
          autosize: true,
          symbol: info.tv,
          interval: IVS[state.iv] || "D",
          timezone: "Asia/Seoul",
          theme: dark ? "dark" : "light",
          style: "1",
          locale: "ko",
          toolbar_bg: dark ? "#1d211e" : "#f1f3f6",
          enable_publishing: false,
          allow_symbol_change: true,
          hide_side_toolbar: false,
          withdateranges: true,
          details: false,
          hotlist: false,
          calendar: false,
          studies: ["MASimple@tv-basicstudies"]
        });
      } catch (e) {
        widgetFail(info);
      }
      setTimeout(function () {
        /* 위젯이 심볼을 못 찾으면 안에 안내만 뜨는 경우가 있어 링크를 늘 함께 둡니다 */
        if (box.querySelector("iframe") === null && !box.querySelector(".tv-msg")) widgetFail(info);
      }, 2600);
    });
  }

  function syncTabs() {
    var tabs = document.querySelectorAll("#chartModal .m-tab");
    for (var i = 0; i < tabs.length; i++) {
      tabs[i].classList.toggle("active", tabs[i].getAttribute("data-iv") === state.iv);
    }
  }

  function open(ticker, name) {
    var modal = el("chartModal");
    if (!modal) return;
    state.ticker = ticker || "";
    state.name = name || "";
    state.iv = "1d";
    var info = resolve(state.ticker, state.name);
    el("mTitle").textContent = name || info.display;
    el("mSub").textContent = info.display + " · 일봉 · TradingView";
    el("mLinks").innerHTML = links(info, name);
    var note = el("mNote");
    if (note) note.textContent = "위젯 안에서 봉 주기·지표를 바꿀 수 있고, 모바일에서는 두 손가락으로 확대됩니다.";
    syncTabs();
    modal.classList.add("open");
    modal.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    drawWidget();
  }

  function close() {
    var modal = el("chartModal");
    if (!modal) return;
    modal.classList.remove("open");
    modal.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
  }

  /* 위임 클릭: data-ticker 를 가진 요소면 무엇이든 차트를 엽니다 */
  document.addEventListener("click", function (e) {
    var t = e.target;
    while (t && t !== document.body) {
      if (t.getAttribute && t.getAttribute("data-ticker")) {
        open(t.getAttribute("data-ticker"), t.getAttribute("data-name") || t.textContent.trim());
        return;
      }
      t = t.parentNode;
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    var modal = el("chartModal");
    if (!modal) return;
    var cls = el("mClose");
    if (cls) cls.addEventListener("click", close);
    modal.addEventListener("click", function (e) { if (e.target === modal) close(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
    var tabs = modal.querySelectorAll(".m-tab");
    for (var i = 0; i < tabs.length; i++) {
      tabs[i].addEventListener("click", function () {
        state.iv = this.getAttribute("data-iv");
        syncTabs();
        var info = resolve(state.ticker, state.name);
        el("mSub").textContent = info.display + " · " +
          (state.iv === "1d" ? "일봉" : state.iv.replace("m", "") + "분봉") + " · TradingView";
        drawWidget();
      });
    }
  });

  window.BriefingChart = { open: open, close: close };
})();
