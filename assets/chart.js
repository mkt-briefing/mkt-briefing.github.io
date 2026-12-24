/* 오늘의 브리핑 — 종목/지수 차트 모달 (정적 GitHub Pages용)
 *
 * 미니앱(briefing/index.html)의 커스텀 캔들 차트를 그대로 옮긴 것입니다.
 * 브라우저는 CORS 때문에 야후 파이낸스를 직접 부를 수 없어서,
 * 발행할 때 tools/fetch_charts.py 가 만들어 둔 같은 도메인의 정적 시세
 * (data/charts/index.json → data/charts/{SYMBOL}_{interval}.json)를 읽어 그립니다.
 *
 * - 일봉 / 주봉 / 월봉 / 3분봉 / 15분봉 / 30분봉, 한국시간 표시
 * - 야간장(하늘색)·프리장(연한 노랑)·애프터장(연한 보라) 배경 음영, 일별 세로선, 야간/프리/애프터 범례
 * - 일봉은 전일 대비, 분봉은 야간장·프리장·정규장·애프터 등락률
 * - 십자 추적(버튼 또는 0.22초 길게 누르기), 드래그 이동, 핀치·휠·＋/－ 확대축소, 최근
 *
 * 사용법: 페이지 어디든 <div data-ticker="NVDA" data-name="엔비디아"> 처럼
 *         data-ticker 를 붙이면 클릭 시 모달이 열립니다.
 */
(function () {
  "use strict";

  var IVLABEL = { "1d": "일봉", "1w": "주봉", "1mo": "월봉", "3m": "3분봉", "15m": "15분봉", "30m": "30분봉" };
  function isDayLike(iv) { return iv === "1d" || iv === "1w" || iv === "1mo"; }
  var state = {
    ticker: "", name: "", iv: "1d",
    indexData: null, indexAt: 0, indexPromise: null,
    meta: null, info: null
  };
  var allCandles = [], viewCount = 60, viewEnd = 0, crossMode = false;

  function el(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function safeKey(sym) {
    return String(sym || "").replace(/[^A-Za-z0-9._-]/g, "_").replace(/^_+/, "").replace(/_+$/, "") || "X";
  }
  /* 가격 표기: 1,000 이상은 정수 콤마, 100 이상은 소수 1자리, 그 아래 2자리 */
  function fmtP(v) {
    if (v == null || isNaN(v)) return "";
    var a = Math.abs(v);
    if (a >= 1000) return Math.round(v).toLocaleString("en-US");
    if (a >= 100) return Number(v).toFixed(1);
    return Number(v).toFixed(2);
  }
  function fmtPct(p) { return (p >= 0 ? "+" : "") + Number(p).toFixed(2) + "%"; }

  /* ── 정적 차트 인덱스 ─────────────────────────────── */
  function loadIndex() {
    var now = Date.now();
    if (state.indexData && (now - state.indexAt) < 10 * 60 * 1000) {
      return Promise.resolve(state.indexData);
    }
    if (state.indexPromise) return state.indexPromise;
    state.indexPromise = fetch("data/charts/index.json", { cache: "no-store" })
      .then(function (r) {
        if (!r.ok) throw new Error("no index");
        return r.json();
      })
      .then(function (d) {
        state.indexData = d;
        state.indexAt = Date.now();
        state.indexPromise = null;
        return d;
      })
      .catch(function () {
        state.indexPromise = null;
        return state.indexData;
      });
    return state.indexPromise;
  }

  /* 표시 티커 → {symbol, key, name} */
  function findInfo(idx) {
    var t = (state.ticker || "").trim();
    if (!t) return null;
    var tickers = (idx && idx.tickers) || {};
    var charts = (idx && idx.charts) || {};
    var cands = [t, t.toUpperCase()];
    var m = t.match(/\(([A-Za-z0-9.^]{1,12})\)/);
    if (m) cands.push(m[1], m[1].toUpperCase());
    for (var i = 0; i < cands.length; i++) {
      var hit = tickers[cands[i]];
      if (hit) return hit;
    }
    for (var j = 0; j < cands.length; j++) {
      var key = safeKey(cands[j]);
      if (charts[key]) {
        return { symbol: cands[j], key: key, name: state.name || cands[j] };
      }
    }
    return null;
  }

  function linkBar(info) {
    var out = [];
    if (info && info.symbol) {
      out.push('<a href="https://finance.yahoo.com/quote/' + encodeURIComponent(info.symbol) +
        '" target="_blank" rel="noopener">야후 파이낸스 ↗</a>');
    }
    out.push('<a href="https://www.investing.com/search/?q=' +
      encodeURIComponent((info && (info.name || info.symbol)) || state.name || state.ticker) +
      '" target="_blank" rel="noopener">인베스팅닷컴 ↗</a>');
    return out.join("");
  }

  function msg(bodyHtml) {
    var box = el("mBody");
    if (box) box.innerHTML = '<div class="m-msg">' + bodyHtml + "</div>";
  }

  function syncTabs() {
    var tabs = document.querySelectorAll("#chartModal .m-tab");
    for (var i = 0; i < tabs.length; i++) {
      tabs[i].classList.toggle("active", tabs[i].getAttribute("data-iv") === state.iv);
    }
  }

  function ivLabel() {
    if (state.iv === "1d") return "일봉";
    if (state.iv === "1w") return "주봉";
    if (state.iv === "1mo") return "월봉";
    var kr = ((state.meta && state.meta.currency) || "USD") !== "USD";
    return (state.iv.replace("m", "") + "분봉") + (kr ? "" : " (야간·프리·애프터 포함)");
  }

  /* ── 세션별 등락률 ────────────────────────────────
     봉 배열은 시간순이라 같은 세션(야간/프리/정규/애프터)이라고 해도 날짜 경계에서 끊긴다.
     바로 앞 봉과의 시각 간격이 주기의 몇 배를 넘으면 다른 세션으로 본다. */
  function tmin(d) {
    var p = String(d).split(" ");
    var md = (p[0] || "").split("-");
    var hm = (p[1] || "00:00").split(":");
    return (+md[0] || 0) * 44640 + (+md[1] || 0) * 1440 + (+hm[0] || 0) * 60 + (+hm[1] || 0);
  }
  function sessLimit(iv) {
    return iv === "3m" ? 12 : iv === "15m" ? 45 : 90;
  }

  function sessionText(cs) {
    var last = cs[cs.length - 1];
    var out = "";
    if (isDayLike(state.iv)) {
      if (cs.length >= 2 && cs[cs.length - 2].c) {
        var dp = ((last.c - cs[cs.length - 2].c) / cs[cs.length - 2].c) * 100;
        var dbase = state.iv === "1w" ? "전주" : state.iv === "1mo" ? "전월" : "전일";
        out = " · " + dbase + " 대비 " + fmtPct(dp);
      }
      return out;
    }
    /* 국내 종목(KRW)은 프리·애프터장이 없고, 야후 분봉의 마지막 봉이 종가를 따로 담아
       분봉에서는 등락률을 적지 않는다 (일봉 탭의 전일 대비가 공식 값). */
    if (((state.meta && state.meta.currency) || "USD") !== "USD") return "";
    var limit = sessLimit(state.iv), k, j;
    var nEnd = -1, pEnd = -1, rEnd = -1, aEnd = -1;
    for (k = cs.length - 1; k >= 0; k--) {
      if (cs[k].s === "night") { if (nEnd === -1) nEnd = k; } else if (nEnd !== -1) break;
    }
    for (k = cs.length - 1; k >= 0; k--) {
      if (cs[k].s === "pre") { if (pEnd === -1) pEnd = k; } else if (pEnd !== -1) break;
    }
    for (k = cs.length - 1; k >= 0; k--) {
      if (cs[k].s === "reg") { if (rEnd === -1) rEnd = k; } else if (rEnd !== -1) break;
    }
    for (k = cs.length - 1; k >= 0; k--) {
      if (cs[k].s === "post") { if (aEnd === -1) aEnd = k; } else if (aEnd !== -1) break;
    }
    function walkBack(endIdx, sess) {
      var start = endIdx;
      for (var i = endIdx; i > 0; i--) {
        if (cs[i - 1].s !== sess) break;
        if (tmin(cs[i].d) - tmin(cs[i - 1].d) > limit) break;
        start = i - 1;
      }
      return start;
    }
    function prevRegClose(fromIdx) {
      for (var i = fromIdx - 1; i >= 0; i--) { if (cs[i].s === "reg" && cs[i].c) return cs[i].c; }
      return null;
    }
    if (nEnd !== -1) {
      var nStart = walkBack(nEnd, "night");
      var nBase = prevRegClose(nStart) || cs[nStart].o;
      if (nBase) out += " · 야간 " + fmtPct(((cs[nEnd].c - nBase) / nBase) * 100);
    }
    if (pEnd !== -1) {
      var pStart = walkBack(pEnd, "pre");
      var pBase = prevRegClose(pStart) || cs[pStart].o;
      if (pBase) out += " · 프리장 " + fmtPct(((cs[pEnd].c - pBase) / pBase) * 100);
    }
    if (rEnd !== -1) {
      var rStart = walkBack(rEnd, "reg");
      var rBase = prevRegClose(rStart) || cs[rStart].o;
      if (rBase) out += " · 정규장 " + fmtPct(((cs[rEnd].c - rBase) / rBase) * 100);
    }
    if (aEnd !== -1) {
      var aStart = walkBack(aEnd, "post");
      var aBase = prevRegClose(aStart) || cs[aStart].o;
      if (aBase) out += " · 애프터 " + fmtPct(((cs[aEnd].c - aBase) / aBase) * 100);
    }
    return out;
  }

  /* ── 데이터 불러오기 ──────────────────────────────── */
  function loadChart() {
    syncTabs();
    el("mTitle").textContent = state.name || state.ticker;
    el("mSub").textContent = ivLabel() + " 불러오는 중…";
    el("mOhlc").textContent = "드래그: 이동 · 핀치/＋－: 확대·축소 · 탭: 수치 확인";
    msg("차트 데이터를 가져오고 있어요…");

    loadIndex().then(function (idx) {
      if (!idx) {
        showMissing(null, "차트 데이터를 아직 만들지 않았어요.<br>다음 발행 때 함께 생성됩니다.");
        return;
      }
      var info = findInfo(idx);
      state.info = info;
      el("mLinks").innerHTML = linkBar(info);
      if (!info) {
        showMissing(null, "이 종목의 차트 데이터가 없어요.");
        return;
      }
      var entry = ((idx.charts || {})[info.key] || {})[state.iv];
      if (!entry || !entry.file) {
        var alt = "";
        for (var i = 0; i < (idx.intervals || []).length; i++) {
          var iv = idx.intervals[i];
          if ((idx.charts[info.key] || {})[iv]) alt += (alt ? " · " : "") + IVLABEL[iv];
        }
        showMissing(info, "선택하신 <b>" + esc(ivLabel()) + "</b> 데이터가 없어요." +
          (alt ? "<br>볼 수 있는 주기: " + alt : ""));
        return;
      }
      return fetch("data/charts/" + entry.file + "?v=" + encodeURIComponent(entry.fetched_at || idx.updated || ""),
        { cache: "default" })
        .then(function (r) {
          if (!r.ok) throw new Error("no chart");
          return r.json();
        })
        .then(function (d) {
          var cs = d.candles || [];
          if (!cs.length) throw new Error("empty");
          allCandles = cs;
          state.meta = d;
          viewCount = Math.min(60, cs.length);
          viewEnd = cs.length;
          var last = cs[cs.length - 1];
          el("mSub").textContent = d.symbol + " · " + ivLabel() + sessionText(cs) +
            " · 최근 " + fmtP(last.c) + " " + (d.currency || "USD") + " (" + last.d + ")";
          drawWindow();
        });
    }).catch(function () {
      showMissing(state.info, "차트 데이터를 불러오지 못했어요.");
    });
  }

  function showMissing(info, why) {
    el("mSub").textContent = "차트 안내";
    var links = linkBar(info);
    el("mLinks").innerHTML = links;
    msg(why + "<br>아래 링크에서 바로 확인하실 수 있어요.");
  }

  /* ── 이동·확대 ───────────────────────────────────── */
  function zoomBy(f) {
    if (!allCandles.length) return;
    var minN = Math.min(20, allCandles.length);
    viewCount = Math.max(minN, Math.min(allCandles.length, Math.round(viewCount * f)));
    if (viewEnd < viewCount) viewEnd = Math.min(allCandles.length, viewCount);
    drawWindow();
  }

  function ma(candles, idx, n) {
    if (idx < n - 1) return null;
    var s = 0;
    for (var i = idx - n + 1; i <= idx; i++) s += candles[i].c;
    return s / n;
  }

  function drawWindow() {
    if (!allCandles.length) return;
    var start = Math.max(0, viewEnd - viewCount);
    renderSvg(allCandles.slice(start, viewEnd), start);
  }

  /* ── SVG 렌더 ────────────────────────────────────── */
  /* 분봉(3m·15m·30m) x축 눈금 — 보이는 구간 폭에 맞춰 촘촘한 HH:MM 눈금을 찍고,
     보고 있는 맨 오른쪽 봉의 시각은 직전 눈금을 양보해서라도 반드시 표시한다. */
  function minuteXLabels(cs, iv, step, padL, padB, W, padR, H, fs){
    var n = cs.length;
    if(!n) return "";
    fs = fs || 9.5;
    function hmOf(c){
      if(!c) return null;
      var s = (c.t != null ? String(c.t) : "") + " " + (c.d != null ? String(c.d) : "");
      var m = s.match(/(\d{1,2}):(\d{2})/);
      if(!m) return null;
      var hh = +m[1], mi = +m[2];
      if(hh > 23 || mi > 59) return null;
      return {t: (hh < 10 ? "0" : "") + hh + ":" + (mi < 10 ? "0" : "") + mi, mi: mi, mins: hh * 60 + mi};
    }
    var lastI = n - 1, lastHm = hmOf(cs[lastI]);
    while(lastI > 0 && !lastHm){ lastI--; lastHm = hmOf(cs[lastI]); }
    if(!lastHm) return "";
    var txtW = 5 * fs * 0.62;                 // "12:34" 5글자(고정폭) 폭
    var gap = 7;
    var minStep = txtW + gap;
    var lastCx = padL + (n - 1) * step + step / 2;
    var lastX = Math.min(lastCx + txtW / 2 + 1, W - 1.5);   // 오른쪽 끝에서 잘리지 않게
    var lastLeft = lastX - txtW;
    var ivMin = iv === "3m" ? 3 : iv === "15m" ? 15 : 30;
    var cands = iv === "3m" ? [15, 30, 60, 120, 180, 240, 360, 720]
              : [30, 60, 120, 180, 240, 360, 720];
    var chosen = 0;
    for(var k = 0; k < cands.length; k++){
      if((cands[k] / ivMin) * step >= minStep){ chosen = cands[k]; break; }
    }
    function collect(clock){
      var marks = [], labs = [], lastRight = -1e9;
      for(var i = 0; i < lastI; i++){
        var h = hmOf(cs[i]);
        if(!h) continue;
        if(clock && (h.mins % chosen) !== 0) continue;
        var cx = padL + i * step + step / 2;
        if(cx + txtW / 2 + gap > lastLeft) break;
        var ok = (Math.max(cx - txtW / 2, 1.5) - lastRight >= gap);
        if(clock || ok) marks.push('<line x1="' + cx.toFixed(1) + '" y1="' + (H - padB) + '" x2="' + cx.toFixed(1) + '" y2="' + (H - padB + 3) + '" stroke="var(--muted)" stroke-width="1" opacity="' + (clock ? (h.mi === 0 ? ".55" : ".3") : ".28") + '"/>');
        if(!ok) continue;
        if(cx - txtW / 2 < 1.5){
          labs.push('<text x="1.5" y="' + (H - 5) + '" text-anchor="start" font-size="' + fs + '" fill="var(--muted)" font-family="JetBrains Mono,monospace">' + h.t + '</text>');
          lastRight = 1.5 + txtW;
        }else{
          labs.push('<text x="' + cx.toFixed(1) + '" y="' + (H - 5) + '" text-anchor="middle" font-size="' + fs + '" fill="var(--muted)" font-family="JetBrains Mono,monospace">' + h.t + '</text>');
          lastRight = cx + txtW / 2;
        }
      }
      return {marks: marks.join(""), labs: labs.join(""), count: labs.length};
    }
    // ① 시각 정렬 눈금(정시·15·30·45분 등)이 화면을 충분히 채우면 그것을 쓰고,
    //    너무 드물면(장중 시간대 경계·크게 확대/축소) 캔들마다 간격을 보며 더 촘촘히 찍는다
    var res = chosen ? collect(true) : {marks: "", labs: "", count: 0};
    var room = Math.max(1, Math.floor((lastLeft - padL) / minStep));
    if(!chosen || res.count < Math.ceil(room * 0.55)){
      var alt = collect(false);
      if(alt.count > res.count) res = alt;
    }
    var out = res.marks + res.labs;
    if(!res.count && lastI > 0){
      var h0 = hmOf(cs[0]);
      if(h0) out += '<text x="1.5" y="' + (H - 5) + '" text-anchor="start" font-size="' + fs + '" fill="var(--muted)" font-family="JetBrains Mono,monospace">' + h0.t + '</text>';
    }
    // 맨 끝(보고 있는 시점) 봉 — 겹치더라도 반드시 표시
    out += '<line x1="' + lastCx.toFixed(1) + '" y1="' + (H - padB) + '" x2="' + lastCx.toFixed(1) + '" y2="' + (H - padB + 3) + '" stroke="var(--muted)" stroke-width="1" opacity=".8"/>';
    out += '<text x="' + lastX.toFixed(1) + '" y="' + (H - 5) + '" text-anchor="end" font-size="' + fs + '" font-weight="700" fill="var(--ink,#111827)" font-family="JetBrains Mono,monospace">' + lastHm.t + '</text>';
    return out;
  }

  function renderSvg(candles, startOffset) {
    var W = 520, H = 240, padL = 8, padR = 56, padT = 14, padB = 24;
    var volH = 40, priceH = H - padT - padB - volH - 8;
    var maxP = -Infinity, minP = Infinity, maxV = 1, i;
    for (i = 0; i < candles.length; i++) {
      if (candles[i].h > maxP) maxP = candles[i].h;
      if (candles[i].l < minP) minP = candles[i].l;
      if ((candles[i].v || 0) > maxV) maxV = candles[i].v;
    }
    var rangeP = (maxP - minP) || 1;
    var plotW = W - padL - padR;
    var step = plotW / candles.length;
    var bw = Math.max(1.5, Math.min(9, step * 0.65));

    function yP(p) { return padT + ((maxP - p) / rangeP) * priceH; }
    function yV(v) { return H - padB - (v / maxV) * volH; }

    var legSess = el("legSess");
    if (legSess) {
      var hasSess = false;
      for (i = 0; i < candles.length; i++) { if (candles[i].s !== "reg") { hasSess = true; break; } }
      legSess.style.display = (isDayLike(state.iv) || !hasSess) ? "none" : "inline-flex";
    }

    var grid = "", bars = "", ma5 = [], ma10 = [], ma20 = [], ma60 = [], ma120 = [], ma300 = [], dayLines = "", sessBg = "", prevDay = "";
    /* 눈금은 10의 자리로 떨어지는 값에만 그린다 (1·2·5·10 배수) */
    var span = rangeP;
    var rawStep = span / 6;
    var mag = Math.pow(10, Math.floor(Math.log10(Math.max(rawStep, 1e-9))));
    var norm = rawStep / mag;
    var mult = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10;
    var stepP = mult * mag;
    if (!isFinite(stepP) || stepP <= 0) stepP = span || 1;
    var gStart = Math.ceil(minP / stepP - 1e-9) * stepP;
    for (var gv = gStart; gv <= maxP + stepP * 0.001 && gv <= gStart + stepP * 10; gv += stepP) {
      var gy = yP(gv).toFixed(1);
      grid += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy +
        '" stroke="var(--line,#e3e7df)" stroke-dasharray="3,3"/>';
      grid += '<text x="' + (W - padR + 4) + '" y="' + (Number(gy) + 4) +
        '" font-size="9.5" fill="var(--muted,#6b7268)" font-family="JetBrains Mono,monospace">' +
        fmtP(gv) + "</text>";
    }

    candles.forEach(function (c, idx) {
      var x = padL + idx * step + step / 2;
      var up = c.c >= c.o;
      var col = up ? "#e03e36" : "#2563eb";
      if (!isDayLike(state.iv)) {
        if (c.s === "night") {
        sessBg += '<rect x="' + (padL + idx * step).toFixed(1) + '" y="' + padT + '" width="' +
          step.toFixed(2) + '" height="' + (H - padT - padB) + '" fill="rgba(14,165,233,0.10)"/>';
      } else if (c.s === "pre") {
          sessBg += '<rect x="' + (padL + idx * step).toFixed(1) + '" y="' + padT + '" width="' +
            step.toFixed(2) + '" height="' + (H - padT - padB) + '" fill="rgba(245,158,11,0.12)"/>';
        } else if (c.s === "post") {
          sessBg += '<rect x="' + (padL + idx * step).toFixed(1) + '" y="' + padT + '" width="' +
            step.toFixed(2) + '" height="' + (H - padT - padB) + '" fill="rgba(139,92,246,0.12)"/>';
        }
        var day = c.d.slice(0, 5);
        if (prevDay && day !== prevDay) {
          var lx = (padL + idx * step).toFixed(1);
          dayLines += '<line x1="' + lx + '" y1="' + padT + '" x2="' + lx + '" y2="' + (H - padB) +
            '" stroke="var(--muted,#6b7268)" stroke-width="1" stroke-dasharray="4,3" opacity="0.55"/>';
          dayLines += '<text x="' + (Number(lx) + 3) + '" y="' + (padT + 9) +
            '" font-size="9.5" fill="var(--muted,#6b7268)" font-family="JetBrains Mono,monospace">' +
            day + "</text>";
        }
        prevDay = day;
      }
      var yTop = yP(Math.max(c.o, c.c)), yBot = yP(Math.min(c.o, c.c));
      var bh = Math.max(1.5, yBot - yTop), vy = yV(c.v || 0);
      bars += '<line x1="' + x.toFixed(1) + '" y1="' + yP(c.h).toFixed(1) + '" x2="' + x.toFixed(1) +
        '" y2="' + yP(c.l).toFixed(1) + '" stroke="' + col + '" stroke-width="1.2"/>';
      bars += '<rect x="' + (x - bw / 2).toFixed(1) + '" y="' + yTop.toFixed(1) + '" width="' +
        bw.toFixed(1) + '" height="' + bh.toFixed(1) + '" fill="' + col + '" rx="0.8"/>';
      bars += '<rect x="' + (x - bw / 2).toFixed(1) + '" y="' + vy.toFixed(1) + '" width="' +
        bw.toFixed(1) + '" height="' + (H - padB - vy).toFixed(1) + '" fill="' + col + '" opacity="0.28"/>';
      var gIdx = startOffset + idx;
      var m5 = ma(allCandles, gIdx, 5);
      if (m5 !== null) ma5.push(x.toFixed(1) + "," + yP(m5).toFixed(1));
      var m10 = ma(allCandles, gIdx, 10);
      if (m10 !== null) ma10.push(x.toFixed(1) + "," + yP(m10).toFixed(1));
      var m20 = ma(allCandles, gIdx, 20);
      if (m20 !== null) ma20.push(x.toFixed(1) + "," + yP(m20).toFixed(1));
      var m60 = ma(allCandles, gIdx, 60);
      if (m60 !== null) ma60.push(x.toFixed(1) + "," + yP(m60).toFixed(1));
      var m120 = ma(allCandles, gIdx, 120);
      if (m120 !== null) ma120.push(x.toFixed(1) + "," + yP(m120).toFixed(1));
      var m300 = ma(allCandles, gIdx, 300);
      if (m300 !== null) ma300.push(x.toFixed(1) + "," + yP(m300).toFixed(1));
    });

    var xLabels = "";
    if (isDayLike(state.iv)) {
      xLabels = [0, Math.floor(candles.length / 2), candles.length - 1].map(function (idx) {
        var x = padL + idx * step + step / 2;
        var lbl = candles[idx].d.slice(5);
        /* 첫·마지막 라벨이 잘리지 않도록 안쪽으로 붙인다 */
        var anchor = "middle";
        if (idx === 0) { anchor = "start"; x = padL; }
        else if (idx === candles.length - 1) { anchor = "end"; x = W - padR; }
        return '<text x="' + x.toFixed(1) + '" y="' + (H - 6) +
          '" text-anchor="' + anchor + '" font-size="9.5" fill="var(--muted,#6b7268)" font-family="JetBrains Mono,monospace">' +
          lbl + "</text>";
      }).join("");
    } else {
      xLabels = minuteXLabels(candles, state.iv, step, padL, padB, W, padR, H, 9.5);
    }

    el("mBody").innerHTML = '<svg class="m-chart" viewBox="0 0 ' + W + ' ' + H + '" id="candleSvg" role="img" aria-label="캔들 차트">' +
      sessBg + grid + dayLines + bars +
      (ma5.length ? '<polyline fill="none" stroke="#ef4444" stroke-width="1.4" points="' + ma5.join(" ") + '"/>' : "") +
      (ma10.length ? '<polyline fill="none" stroke="#3b82f6" stroke-width="1.3" points="' + ma10.join(" ") + '"/>' : "") +
      (ma20.length ? '<polyline fill="none" stroke="#eab308" stroke-width="1.4" points="' + ma20.join(" ") + '"/>' : "") +
      (ma60.length ? '<polyline fill="none" stroke="#16a34a" stroke-width="1.3" points="' + ma60.join(" ") + '"/>' : "") +
      (ma120.length ? '<polyline fill="none" stroke="#94a3b8" stroke-width="1.2" points="' + ma120.join(" ") + '"/>' : "") +
      (ma300.length ? '<polyline fill="none" stroke="var(--ink,#111827)" stroke-width="1.2" points="' + ma300.join(" ") + '"/>' : "") +
      xLabels +
      '<line id="crossX" x1="0" y1="' + padT + '" x2="0" y2="' + (H - padB) + '" stroke="var(--accent,#4c9a3f)" stroke-width="1" stroke-dasharray="3,2" visibility="hidden"/>' +
      '<line id="crossY" x1="' + padL + '" y1="0" x2="' + (W - padR) + '" y2="0" stroke="var(--accent,#4c9a3f)" stroke-width="1" stroke-dasharray="3,2" visibility="hidden"/>' +
      '<rect id="crossTagBg" x="' + (W - padR + 1) + '" y="0" width="52" height="14" rx="3" fill="var(--accent,#4c9a3f)" visibility="hidden"/>' +
      '<text id="crossTag" x="' + (W - padR + 4) + '" y="0" font-size="9.5" font-weight="700" fill="#fff" font-family="JetBrains Mono,monospace" visibility="hidden"></text>' +
      "</svg>";

    var svgEl = el("candleSvg"), crossX = el("crossX"), crossY = el("crossY"),
      crossTagBg = el("crossTagBg"), crossTag = el("crossTag"), ohlcEl = el("mOhlc");
    var currency = (state.meta && state.meta.currency) || "USD";

    function showIdx(clientX) {
      var rect = svgEl.getBoundingClientRect();
      var rx = ((clientX - rect.left) / rect.width) * W;
      var idx = Math.max(0, Math.min(candles.length - 1, Math.floor((rx - padL) / step)));
      var c = candles[idx], cx = padL + idx * step + step / 2, cy = yP(c.c);
      crossX.setAttribute("x1", cx.toFixed(1)); crossX.setAttribute("x2", cx.toFixed(1));
      crossX.setAttribute("visibility", "visible");
      crossY.setAttribute("y1", cy.toFixed(1)); crossY.setAttribute("y2", cy.toFixed(1));
      crossY.setAttribute("visibility", "visible");
      var txt = fmtP(c.c), tw = Math.max(30, txt.length * 6 + 8);
      crossTagBg.setAttribute("x", (W - padR + 1).toFixed(1));
      crossTagBg.setAttribute("width", tw.toFixed(1));
      crossTagBg.setAttribute("y", (cy - 7).toFixed(1));
      crossTagBg.setAttribute("visibility", "visible");
      crossTag.setAttribute("y", (cy + 3).toFixed(1));
      crossTag.textContent = txt;
      crossTag.setAttribute("visibility", "visible");
      var st = !isDayLike(state.iv) ? (c.s === "night" ? "[야간] " : c.s === "pre" ? "[프리] " : c.s === "post" ? "[애프터] " : "[정규] ") : "";
      ohlcEl.textContent = st + c.d + " | 시 " + fmtP(c.o) + " · 고 " + fmtP(c.h) +
        " · 저 " + fmtP(c.l) + " · 종 " + fmtP(c.c) + (isDayLike(state.iv) ? "" : " " + currency);
    }

    var dragging = false, moved = false, tracking = false, holdTimer = null,
      startX = 0, startEnd = viewEnd, pinchDist = 0;

    svgEl.addEventListener("pointerdown", function (e) {
      if (!e.isPrimary) return;
      dragging = true; moved = false; tracking = crossMode; startX = e.clientX; startEnd = viewEnd;
      if (tracking) { showIdx(e.clientX); }
      else {
        clearTimeout(holdTimer);
        holdTimer = setTimeout(function () { if (dragging && !moved) { tracking = true; showIdx(startX); } }, 220);
      }
    });
    svgEl.addEventListener("pointermove", function (e) {
      if (!dragging || !e.isPrimary) return;
      if (tracking) { showIdx(e.clientX); return; }
      var dx = e.clientX - startX;
      if (Math.abs(dx) > 6) { moved = true; clearTimeout(holdTimer); }
      if (moved) {
        var pxPerCandle = svgEl.getBoundingClientRect().width / viewCount;
        var shift = Math.round(dx / Math.max(3, pxPerCandle));
        var nextEnd = Math.max(viewCount, Math.min(allCandles.length, startEnd - shift));
        if (nextEnd !== viewEnd) { viewEnd = nextEnd; drawWindow(); }
      }
    });
    svgEl.addEventListener("pointerup", function (e) {
      clearTimeout(holdTimer);
      if (dragging && !moved) showIdx(e.clientX);
      dragging = false; tracking = false;
    });
    svgEl.addEventListener("pointercancel", function () {
      clearTimeout(holdTimer); dragging = false; tracking = false;
    });
    svgEl.addEventListener("touchstart", function (e) {
      if (e.touches.length === 2) {
        dragging = false;
        pinchDist = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
      }
    }, { passive: true });
    svgEl.addEventListener("touchmove", function (e) {
      if (e.touches.length === 2 && pinchDist > 0) {
        var d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
        if (Math.abs(d - pinchDist) > 16) { zoomBy(pinchDist / d); pinchDist = d; }
      }
    }, { passive: true });
    svgEl.addEventListener("wheel", function (e) {
      e.preventDefault();
      zoomBy(e.deltaY > 0 ? 1.18 : 0.85);
    }, { passive: false });
  }

  /* ── 열고 닫기 ───────────────────────────────────── */
  function open(ticker, name) {
    var modal = el("chartModal");
    if (!modal) return;
    state.ticker = (ticker || "").trim();
    state.name = (name || "").trim();
    state.iv = "1d";
    state.meta = null; state.info = null;
    allCandles = [];
    var mClose = el("zCross");
    if (mClose) { crossMode = false; mClose.classList.remove("on"); }
    el("mTitle").textContent = state.name || state.ticker;
    el("mLinks").innerHTML = "";
    var note = el("mNote");
    if (note) {
      note.textContent = "차트는 야후 파이낸스 시세를 한국시간으로 그립니다. " +
        "야간장은 하늘색, 프리장은 연한 노랑, 애프터장은 연한 보라 바탕이고, 캔들을 0.22초 이상 누르거나 십자 버튼을 누르면 " +
        "가로·세로 십자선과 시·고·저·종가가 표시됩니다.";
    }
    syncTabs();
    modal.classList.add("open");
    modal.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    loadChart();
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
        loadChart();
      });
    }
    var zc = el("zCross");
    if (zc) zc.addEventListener("click", function () {
      crossMode = !crossMode;
      this.classList.toggle("on", crossMode);
      if (!crossMode) {
        ["crossX", "crossY", "crossTagBg", "crossTag"].forEach(function (id) {
          var n = el(id); if (n) n.setAttribute("visibility", "hidden");
        });
      }
    });
    var zin = el("zIn");
    if (zin) zin.addEventListener("click", function () { zoomBy(0.72); });
    var zout = el("zOut");
    if (zout) zout.addEventListener("click", function () { zoomBy(1.38); });
    var zend = el("zEnd");
    if (zend) zend.addEventListener("click", function () {
      if (!allCandles.length) return;
      viewEnd = allCandles.length;
      drawWindow();
    });
  });

  window.BriefingChart = { open: open, close: close };
})();
