/* 순길 님의 브리핑 — 종목/지수 차트 모달 (정적 GitHub Pages용)
 *
 * 백엔드가 없으므로 TradingView 공식 무료 위젯(tv.js)으로 캔들을 띄웁니다.
 * 무료 위젯이 제공하지 않는 시세(한국 KRX 종목, 지수 원지수 등)는
 * 확인된 대체 표시(지수 CFD·반도체 ETF)나 네이버 금융/야후/인베스팅 링크로 안내합니다.
 *
 * 사용법: 페이지 어디든 <div data-ticker="NVDA" data-name="엔비디아"> 처럼
 *         data-ticker 를 붙이면 클릭 시 모달이 열립니다.
 */
(function () {
  "use strict";

  /* 확인된 대체 심볼 (2026-12-05 실제 위젯으로 검증)
     - 미국 지수 원지수(NASDAQ:IXIC, SP:SPX, TVC:SOX 등)는 무료 임베드에서
       "This symbol is only available on TradingView" 로 막힘 → FOREX.COM CFD 피드 사용
     - KRX 종목은 무료 임베드 시세가 없어 네이버 금융 차트로 안내 */
  var SPECIAL = {
    "다우": { tv: "FOREXCOM:DJI", yahoo: "^DJI", note: "다우존스 지수(CFD)" },
    "다우존스": { tv: "FOREXCOM:DJI", yahoo: "^DJI", note: "다우존스 지수(CFD)" },
    "S&P 500": { tv: "FOREXCOM:SPXUSD", yahoo: "^GSPC", note: "S&P 500 지수(CFD)" },
    "S&P500": { tv: "FOREXCOM:SPXUSD", yahoo: "^GSPC", note: "S&P 500 지수(CFD)" },
    "나스닥": { tv: "FOREXCOM:NSXUSD", yahoo: "^IXIC", note: "나스닥100 지수(CFD)" },
    "나스닥 종합": { tv: "FOREXCOM:NSXUSD", yahoo: "^IXIC", note: "나스닥100 지수(CFD)" },
    "필라 반도체": { tv: "SMH", yahoo: "^SOX", note: "반도체 ETF(SMH)로 대체" },
    "필라델피아 반도체": { tv: "SMH", yahoo: "^SOX", note: "반도체 ETF(SMH)로 대체" },
    "SOX": { tv: "SMH", yahoo: "^SOX", note: "반도체 ETF(SMH)로 대체" },
    "코스피": { tv: "", yahoo: "^KS11", note: "코스피 지수", krIndex: "KOSPI" },
    "코스닥": { tv: "", yahoo: "^KQ11", note: "코스닥 지수", krIndex: "KOSDAQ" },
    "비트코인": { tv: "BITSTAMP:BTCUSD", yahoo: "BTC-USD", note: "비트코인/달러" },
    "BTC": { tv: "BITSTAMP:BTCUSD", yahoo: "BTC-USD", note: "비트코인/달러" },
    "WTI": { tv: "TVC:USOIL", yahoo: "CL=F", note: "WTI 원유" },
    "금": { tv: "TVC:GOLD", yahoo: "GC=F", note: "금 선물" },
    "미 10년물": { tv: "TVC:US10Y", yahoo: "^TNX", note: "미 10년물 금리" }
  };

  var IVS = { "1d": "D", "3m": "3", "15m": "15", "30m": "30" };
  var IVLABEL = { "1d": "일봉", "3m": "3분봉", "15m": "15분봉", "30m": "30분봉" };
  var state = { ticker: "", name: "", iv: "1d" };
  var tvLoading = false, tvCallbacks = [];

  function el(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function isKrCode(t) { return /^\d{6}$/.test(t); }

  function resolve(ticker, name) {
    var key = (ticker || "").trim();
    var hit = SPECIAL[key] || (name && SPECIAL[name]);
    if (hit) {
      return {
        tv: hit.tv, yahoo: hit.yahoo, note: hit.note || "",
        kr: !!hit.krIndex, krIndex: hit.krIndex || null,
        display: hit.tv || (name || key)
      };
    }
    if (!key && name) {
      var m = String(name).match(/\(([A-Za-z0-9.^]{1,12})\)/);
      if (m) key = m[1];
    }
    key = key.toUpperCase();
    if (isKrCode(key)) {
      return { tv: "", yahoo: null, kr: true, krIndex: null, note: "국내 종목", display: key };
    }
    return { tv: key, yahoo: key, kr: false, krIndex: null, note: "", display: key };
  }

  function links(info) {
    var out = [];
    if (info.krIndex === "KOSPI" || info.krIndex === "KOSDAQ") {
      out.push('<a href="https://finance.naver.com/sise/sise_index.naver?code=' + info.krIndex +
        '" target="_blank" rel="noopener">네이버 금융 지수 차트 ↗</a>');
    }
    if (info.kr && !info.krIndex) {
      out.push('<a href="https://finance.naver.com/item/main.naver?code=' + encodeURIComponent(info.display) +
        '" target="_blank" rel="noopener">네이버 금융에서 보기 ↗</a>');
    }
    if (info.tv) {
      out.push('<a href="https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(info.tv) +
        '" target="_blank" rel="noopener">TradingView에서 크게 보기 ↗</a>');
    }
    if (info.yahoo) {
      out.push('<a href="https://finance.yahoo.com/quote/' + encodeURIComponent(info.yahoo) +
        '" target="_blank" rel="noopener">야후 파이낸스 ↗</a>');
    }
    out.push('<a href="https://www.investing.com/search/?q=' + encodeURIComponent(state.name || info.display) +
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
    cbs.forEach(function (f) {
      try { f(ok && window.TradingView && window.TradingView.widget); } catch (e) {}
    });
  }

  function msgBox(html) {
    var box = el("tvChart");
    if (box) box.innerHTML = '<div class="tv-msg">' + html + "</div>";
  }

  /* 국내 종목: 무료 위젯 시세가 없어 네이버 금융 차트 이미지를 시도하고, 실패하면 링크 안내 */
  function drawKr(info) {
    var head = '<b>' + esc(state.name || info.display) + '</b><br>' +
      '무료 TradingView 위젯은 국내(KRX) 종목 시세를 제공하지 않아요.';
    if (state.iv !== "1d") {
      msgBox(head + '<br>선택하신 <b>' + esc(IVLABEL[state.iv]) + '</b> 차트는 아래 <b>네이버 금융</b>에서 확인해 주세요.');
      return;
    }
    msgBox(
      head + '<br>아래는 네이버 금융 <b>일봉</b> 차트입니다. 분봉은 네이버 금융에서 보실 수 있어요.' +
      '<div style="margin-top:12px">' +
      '<img alt="네이버 금융 일봉 차트" style="max-width:100%;border-radius:10px" ' +
      'src="https://ssl.pstatic.net/imgfinance/chart/item/area/day/' + encodeURIComponent(info.display) + '.png" ' +
      'onerror="this.style.display=\'none\'"></div>'
    );
  }

  function drawWidget() {
    var info = resolve(state.ticker, state.name);
    if (info.kr) { drawKr(info); return; }

    var dark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    msgBox("차트를 불러오는 중…");
    ensureTv(function (ok) {
      if (!ok || !info.tv) {
        msgBox('차트 위젯을 불러오지 못했어요.<br>아래 링크에서 바로 확인하실 수 있습니다.');
        return;
      }
      var box = el("tvChart");
      box.innerHTML = "";
      try {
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
        msgBox('차트 위젯을 불러오지 못했어요.<br>아래 링크에서 바로 확인하실 수 있습니다.');
      }
    });
  }

  function syncTabs() {
    var tabs = document.querySelectorAll("#chartModal .m-tab");
    for (var i = 0; i < tabs.length; i++) {
      tabs[i].classList.toggle("active", tabs[i].getAttribute("data-iv") === state.iv);
    }
  }

  function subText(info) {
    var parts = [];
    if (info.display) parts.push(info.display);
    if (info.note) parts.push(info.note);
    parts.push(IVLABEL[state.iv] || "일봉");
    return parts.join(" · ");
  }

  function open(ticker, name) {
    var modal = el("chartModal");
    if (!modal) return;
    state.ticker = ticker || "";
    state.name = name || "";
    state.iv = "1d";
    var info = resolve(state.ticker, state.name);
    el("mTitle").textContent = name || info.display;
    el("mSub").textContent = subText(info);
    el("mLinks").innerHTML = links(info);
    var note = el("mNote");
    if (note) {
      note.textContent = info.kr
        ? "국내 종목은 네이버 금융에서 일봉·분봉을 확인하세요."
        : "위젯 안에서 봉 주기·지표를 바꿀 수 있고, 모바일에서는 두 손가락으로 확대됩니다." +
          (info.note && info.note.indexOf("대체") >= 0 ? " 원지수 대신 확인 가능한 대체 종목으로 표시합니다." : "");
    }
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
        el("mSub").textContent = subText(resolve(state.ticker, state.name));
        drawWidget();
      });
    }
  });

  window.BriefingChart = { open: open, close: close };
})();
