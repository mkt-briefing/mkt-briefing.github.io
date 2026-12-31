/* 오늘의 브리핑 — 캘린더 렌더러 (미국 / 한국 / 정상·정책 공용)
 *
 * 페이지에서 window.CalendarPage.init(config) 를 호출합니다.
 *   config = {
 *     fallback: {label, title, year, month, today, events:[], weeks?:[]},
 *     dataUrl: "data/us-calendar.json",
 *     cats: [{key:"fed", label:"FOMC"}, ...],
 *     notice: "..."        // 주간 뷰 안내문 (정상·정책)
 *   }
 * 데이터는 dataUrl fetch 성공 시 그것으로 덮어씁니다(실패하면 내장 fallback).
 */
(function () {
  "use strict";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  var DOW = ["일", "월", "화", "수", "목", "금", "토"];

  /* ── 오늘 날짜는 데이터의 정적 today가 아니라 '지금 한국시간'으로 정한다 ──
   * 데이터 JSON은 갱신 시점의 today(예: 13)를 담고 있어 하루만 지나도 어긋난다.
   * 그래서 KST(UTC+9) 기준 오늘을 계산해, 같은 연·월이면 today를 덮어쓴다.
   * 다른 달 데이터면 today=0 → '오늘' 배지도, 지난 날짜 흐림도 붙이지 않는다. */
  function kstToday() {
    var t = new Date(Date.now() + 9 * 3600 * 1000);
    return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
  }
  function applyToday(d) {
    if (!d) return d;
    var k = kstToday();
    d.today = (Number(d.year) === k.y && Number(d.month) === k.m) ? k.d : 0;
    return d;
  }

  /* 주 라벨의 상대 표시('이번 주·지난 주·다음 주')도 오늘 기준으로 다시 매긴다.
   * JSON 라벨에 박혀 있던 옛 표시는 떼고, 가장 가까운 지난 주·이번 주·다음 주만 붙인다. */
  var WEEK_REL = ["이번 주", "다음 주", "지난 주"];
  function relTagFor(weeks, idx, today) {
    var t = Number(today) || 0;
    if (!t || !weeks || !weeks[idx]) return "";
    if ((weeks[idx].days || []).indexOf(t) >= 0) return "이번 주";
    var i, ds, lastPast = -1, firstFuture = -1;
    for (i = 0; i < weeks.length; i++) {
      ds = weeks[i].days || [];
      if (!ds.length) continue;
      if (ds[ds.length - 1] < t) lastPast = i;
      if (ds[0] > t && firstFuture < 0) firstFuture = i;
    }
    if (idx === lastPast) return "지난 주";
    if (idx === firstFuture) return "다음 주";
    return "";
  }
  function weekLabel(weeks, idx, today) {
    var w = weeks && weeks[idx];
    if (!w) return "";
    var parts = String(w.label || "").split(" · ");
    var head = parts.shift() || "";
    var rest = parts.filter(function (p) { return WEEK_REL.indexOf(p) < 0; });
    var rel = relTagFor(weeks, idx, today);
    var out = head;
    if (rel) out += " · " + rel;
    if (rest.length) out += " · " + rest.join(" · ");
    return out;
  }

  /* 정책 일정의 대표 관련 상장사 — '대표주' 라벨 + 종목 칩(길면 자동 줄바꿈) */
  function stocksHtml(list) {
    if (!list || !list.length) return "";
    var h = '<div class="ev-stocks"><span class="ev-stocks-lb">대표주</span>';
    list.forEach(function (s) {
      var us = /^[A-Za-z]/.test(String(s));
      h += '<span class="ev-stock' + (us ? " ev-stock-us" : "") + '">' + esc(s) + "</span>";
    });
    return h + "</div>";
  }

  /* 실적 일정의 기업 블록 — 주요 사업과 국내 대표 관련주 */
  function companiesHtml(list) {
    if (!list || !list.length) return "";
    var h = '<div class="ev-cos">';
    list.forEach(function (c) {
      h += '<div class="ev-co">';
      h += '<div class="co-head"><span class="co-name">' + esc(c.name) + "</span>";
      if (c.ticker) h += '<span class="co-tk">' + esc(c.ticker) + "</span>";
      h += "</div>";
      if (c.result) {
        var r = c.result, dirCls = (r.tone === "down") ? " down" : " up";
        h += '<div class="co-res' + dirCls + '">';
        h += '<div class="res-top">';
        if (r.tag) h += '<span class="res-tag">' + esc(r.tag) + "</span>";
        if (r.move) h += '<span class="res-move' + dirCls + '">' + esc(r.move) + "</span>";
        h += "</div>";
        if (r.lines && r.lines.length) {
          var bullets = [], secs = [];
          r.lines.forEach(function (t) {
            var m = String(t).match(/^\[(컨콜 예상|컨콜 결과[^\]]*|Q&A 핵심)\]\s*(.*)$/);
            if (m) { secs.push({ lb: m[1], tx: m[2] }); }
            else { bullets.push(t); }
          });
          if (bullets.length) {
            h += '<ul class="res-lines">';
            bullets.forEach(function (t) { h += "<li>" + esc(t) + "</li>"; });
            h += "</ul>";
          }
          if (secs.length) {
            h += '<div class="res-secs">';
            secs.forEach(function (s) {
              var sc = s.lb.indexOf("Q&A") >= 0 ? " qa" : (s.lb.indexOf("결과") >= 0 ? " diff" : "");
              h += '<div class="res-sec' + sc + '"><span class="res-sec-lb">' + esc(s.lb) + '</span><div class="res-sec-tx">' + esc(s.tx) + "</div></div>";
            });
            h += "</div>";
          }
        }
        h += "</div>";
      }
      if (c.biz) h += '<div class="co-row"><span class="co-lb">주요 사업</span><span class="co-tx">' + esc(c.biz) + "</span></div>";
      if (c.kr && c.kr.length) {
        h += '<div class="co-row kr"><span class="co-lb kr">🇰🇷 국내 관련주</span><span class="co-chips">';
        c.kr.forEach(function (k) {
          var nm = String(k).replace(/\s*\(.*$/, '');
          h += '<span class="kr-chip" title="' + esc(k) + '">' + esc(nm) + "</span>";
        });
        h += "</span></div>";
      }
      if (c.krNote) h += '<div class="co-memo">' + esc(c.krNote) + "</div>";
      h += "</div>";
    });
    return h + "</div>";
  }

  /* 법정 공휴일만 — 달력 날짜 숫자를 일요일과 같은 빨간색으로 표시 */
  var HOLIDAYS = {
    kr: {
      "2026-12-25": "성탄절",
      "2027-01-01": "신정",
      "2027-02-06": "설날 연휴", "2027-02-07": "설날", "2027-02-08": "설날 연휴", "2027-02-09": "대체공휴일(설날)",
      "2027-03-01": "삼일절",
      "2027-05-01": "노동절", "2027-05-03": "대체공휴일(노동절)", "2027-05-05": "어린이날", "2027-05-13": "부처님오신날",
      "2027-06-06": "현충일",
      "2027-07-17": "제헌절", "2027-07-19": "대체공휴일(제헌절)",
      "2027-08-15": "광복절", "2027-08-16": "대체공휴일(광복절)",
      "2027-09-14": "추석 연휴", "2027-09-15": "추석", "2027-09-16": "추석 연휴",
      "2027-10-03": "개천절", "2027-10-04": "대체공휴일(개천절)",
      "2027-10-09": "한글날", "2027-10-11": "대체공휴일(한글날)",
      "2027-12-25": "기독탄신일", "2027-12-27": "대체공휴일(기독탄신일)"
    },
    us: {
      "2026-01-01": "New Year's Day", "2026-01-19": "MLK Day", "2026-02-16": "Washington's Birthday",
      "2026-04-03": "Good Friday", "2026-05-25": "Memorial Day", "2026-06-19": "Juneteenth",
      "2026-07-03": "Independence Day(observed)", "2026-09-07": "Labor Day",
      "2026-11-26": "Thanksgiving", "2026-12-25": "Christmas Day",
      "2027-01-01": "New Year's Day", "2027-01-18": "MLK Day", "2027-02-15": "Presidents' Day",
      "2027-03-26": "Good Friday", "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth(observed)",
      "2027-07-05": "Independence Day(observed)", "2027-09-06": "Labor Day",
      "2027-11-25": "Thanksgiving", "2027-12-24": "Christmas Day(observed)"
    }
  };
  /* 공휴일은 아니지만 증시가 열리지 않는 날 — 날짜 숫자는 평일 색 그대로 두고 칸 안에 휴장 표시만 붙임 */
  var MARKET_OFF = {
    kr: { "2026-12-31": "연말 휴장", "2027-12-31": "연말 휴장" }
  };
  function keyOf(Y, M, d) {
    return Y + "-" + (M < 10 ? "0" + M : M) + "-" + (d < 10 ? "0" + d : d);
  }
  function holName(set, Y, M, d) {
    var m = HOLIDAYS[set]; if (!m) return "";
    return m[keyOf(Y, M, d)] || "";
  }
  function offName(set, Y, M, d) {
    var m = MARKET_OFF[set]; if (!m) return "";
    return m[keyOf(Y, M, d)] || "";
  }

  function init(cfg) {
    var root = document.getElementById("app");
    if (!root) return;
    var _initData = applyToday(cfg.fallback);
    var state = { data: _initData, view: { y: Number(_initData.year), m: Number(_initData.month) }, mode: _initData.weeks ? "week" : "month", weekIdx: 0, selected: (_initData.today > 0 ? Number(_initData.today) : null), cat: "all" };
    var HS = cfg.holidaySet || "";
    var MOS = cfg.marketOffSet || "";   /* 공휴일 아닌 증시 휴장일 표시를 쓰는 페이지에서만 지정 */

    root.innerHTML = [
      '<header class="cal-head">',
      '  <div><p class="eyebrow" id="calEyebrow"></p><h1 id="calTitle"></h1></div>',
      '  <span class="tz">한국시간 (KST)</span>',
      '</header>',
      '<div class="month-nav" id="monthNav" style="display:none">',
      '  <button type="button" class="wbtn" id="prevMonth">◀ 이전 달</button>',
      '  <span class="month-cur" id="monthCur"></span>',
      '  <button type="button" class="wbtn" id="nextMonth">다음 달 ▶</button>',
      '</div>',
      '<div class="mode-bar" id="modeBar" style="display:none">',
      '  <button type="button" class="mbtn active" data-mode="week">주간 상세 보기</button>',
      '  <button type="button" class="mbtn" data-mode="month">월간 캘린더</button>',
      '</div>',
      '<div id="weekCard" class="card" style="display:none">',
      '  <div class="week-nav">',
      '    <button type="button" class="wbtn" id="prevWeek">◀ 이전 주</button>',
      '    <div class="week-title" id="weekTitle"></div>',
      '    <button type="button" class="wbtn" id="nextWeek">다음 주 ▶</button>',
      '  </div>',
      '  <div class="legend" id="legendW"></div>',
      '  <div id="weekList"></div>',
      '  <p class="notice" id="calNotice"></p>',
      '</div>',
      '<div id="monthWrap" class="layout">',
      '  <section class="card">',
      '    <div class="legend" id="legendM"></div>',
      '    <div class="dow"><div>일</div><div>월</div><div>화</div><div>수</div><div>목</div><div>금</div><div>토</div></div>',
      '    <div class="grid" id="calGrid"></div>',
      '  </section>',
      '  <section class="card">',
      '    <div class="sec-head"><h2 id="listTitle"></h2><button type="button" class="clear-btn" id="clearBtn" style="display:none">전체 보기</button></div>',
      '    <div class="filters" id="calFilters"></div>',
      '    <div id="calList"></div>',
      '  </section>',
      '</div>'
    ].join("");

    var $ = function (id) { return document.getElementById(id); };

    function cats() { return cfg.cats || []; }
    function evY(e) { return e.year != null ? Number(e.year) : Number(state.data.year); }
    function evM(e) { return e.month != null ? Number(e.month) : Number(state.data.month); }
    function evYM(e) { return evY(e) * 12 + evM(e); }
    function viewYM() { return state.view.y * 12 + state.view.m; }
    function viewToday() {
      var k = kstToday();
      return (k.y === state.view.y && k.m === state.view.m) ? k.d : 0;
    }
    function monthsList() {
      var seen = {}, arr = [];
      (state.data.events || []).forEach(function (e) {
        var k = evY(e) + "-" + evM(e);
        if (!seen[k]) { seen[k] = 1; arr.push({ y: evY(e), m: evM(e) }); }
      });
      var defk = Number(state.data.year) + "-" + Number(state.data.month);
      if (!seen[defk]) arr.push({ y: Number(state.data.year), m: Number(state.data.month) });
      arr.sort(function (a, b) { return a.y - b.y || a.m - b.m; });
      return arr;
    }
    function weeksForView() {
      return (state.data.weeks || []).filter(function (w) {
        return w.year == null || (Number(w.year) === state.view.y && Number(w.month) === state.view.m);
      });
    }
    function byDay(d) {
      return (state.data.events || []).filter(function (e) {
        return Number(e.day) === Number(d) && evY(e) === state.view.y && evM(e) === state.view.m;
      });
    }
    function resetWeekIdx() {
      var ws = weeksForView(); state.weekIdx = 0;
      for (var i = 0; i < ws.length; i++) {
        if ((ws[i].days || []).indexOf(state.data.today) >= 0) { state.weekIdx = i; break; }
      }
      if (ws.length && !(state.data.today > 0)) {
        var k = kstToday(), curM = k.y * 12 + k.m;
        state.weekIdx = (viewYM() < curM) ? ws.length - 1 : 0;
      }
    }
    function changeMonth(delta) {
      var ml = monthsList(), idx = -1;
      for (var i = 0; i < ml.length; i++) { if (ml[i].y === state.view.y && ml[i].m === state.view.m) idx = i; }
      var ni = idx + delta;
      if (idx < 0 || ni < 0 || ni >= ml.length) return;
      state.view = { y: ml[ni].y, m: ml[ni].m };
      state.selected = null;
      state.data.today = viewToday();
      resetWeekIdx();
      renderAll();
    }

    function legendHtml() {
      return cats().map(function (c) {
        return '<span><i class="dot cat-' + esc(c.key) + '"></i>' + esc(c.label) + "</span>";
      }).join("");
    }

    function renderHead() {
      var lab = state.data.label || "";
      var suffix = lab.indexOf(" · ") >= 0 ? lab.slice(lab.indexOf(" · ")) : "";
      if (Number(state.data.year) === state.view.y && Number(state.data.month) === state.view.m) {
        $("calEyebrow").textContent = lab;
      } else {
        $("calEyebrow").textContent = state.view.y + "년 " + state.view.m + "월" + suffix;
      }
      $("calTitle").textContent = state.data.title || "";
      var ml = monthsList(), mi = -1;
      for (var i = 0; i < ml.length; i++) { if (ml[i].y === state.view.y && ml[i].m === state.view.m) mi = i; }
      $("monthNav").style.display = ml.length > 1 ? "flex" : "none";
      $("monthCur").textContent = state.view.y + "년 " + state.view.m + "월";
      $("prevMonth").disabled = (mi <= 0);
      $("nextMonth").disabled = (mi < 0 || mi >= ml.length - 1);
      $("legendW").innerHTML = legendHtml();
      $("legendM").innerHTML = legendHtml();
      $("calNotice").textContent = state.data.notice || cfg.notice || "";

      var hasWeeks = !!(state.data.weeks && state.data.weeks.length);
      $("modeBar").style.display = hasWeeks ? "grid" : "none";
      if (hasWeeks) {
        Array.prototype.forEach.call($("modeBar").querySelectorAll(".mbtn"), function (b) {
          b.classList.toggle("active", b.getAttribute("data-mode") === state.mode);
        });
        $("weekCard").style.display = state.mode === "week" ? "block" : "none";
        $("monthWrap").style.display = state.mode === "month" ? "" : "none";
      } else {
        $("weekCard").style.display = "none";
        $("monthWrap").style.display = "";
      }
    }

    function renderWeek() {
      var ws = weeksForView();
      var w = ws[state.weekIdx];
      if (!w) { $("weekList").innerHTML = '<p class="empty-msg">이 달에는 등록된 일정이 없어요.</p>'; $("prevWeek").disabled = true; $("nextWeek").disabled = true; return; }
      $("weekTitle").textContent = weekLabel(ws, state.weekIdx, viewToday()) || w.label || "";
      $("prevWeek").disabled = state.weekIdx === 0;
      $("nextWeek").disabled = state.weekIdx === ws.length - 1;
      var Y = state.view.y, M = state.view.m;
      var html = "";
      (w.days || []).forEach(function (d) {
        var dow = new Date(Y, M - 1, d).getDay();
        var hn = holName(HS, Y, M, d);
        var of = offName(MOS, Y, M, d);
        var evs = byDay(d);
        var hasHolEv = evs.some(function (e) { return e.cat === "hol"; });
        var dcls = "wday-date" + (dow === 0 ? " sun" : (dow === 6 ? " sat" : "")) + (hn ? " hol" : "");
        html += '<div class="wday"><div class="wday-head"><span class="' + dcls + '">' + M + "월 " + d + "일(" + DOW[dow] + ")" + (hn ? " · " + esc(hn) : "") + "</span>";
        if (of) html += '<span class="mkt-off" title="' + esc(of) + ' (공휴일 아님 · 증시 휴장)">휴장</span>';
        if (Number(d) === Number(viewToday())) html += '<span class="today-pill">오늘</span>';
        html += "</div>";
        if (!evs.length) {
          html += '<div class="wday-empty">예정된 공식 일정 없음</div>';
        } else {
          evs.forEach(function (e) {
            html += '<div class="ev"><span class="ev-badge cat-' + esc(e.cat) + '">' + esc(e.catLabel || "") + "</span>";
            html += '<div class="ev-body"><div class="ev-title">' + esc(e.title) + "</div>";
            if (e.time) html += '<div class="ev-meta">' + esc(e.time) + "</div>";
            if (e.note) html += '<div class="ev-note">' + esc(e.note) + "</div>";
            if (e.impact) html += '<span class="ev-impact">관련 업종 · ' + esc(e.impact) + "</span>";
            html += stocksHtml(e.stocks);
            html += companiesHtml(e.companies);
            html += "</div></div>";
          });
        }
        html += "</div>";
      });
      $("weekList").innerHTML = html || '<p class="empty-msg">이 주에는 등록된 일정이 없어요.</p>';
    }

    function renderGrid() {
      var Y = state.view.y, M = state.view.m, TODAY = Number(viewToday());
      var firstDow = new Date(Y, M - 1, 1).getDay();
      var daysInMonth = new Date(Y, M, 0).getDate();
      var html = "";
      for (var i = 0; i < firstDow; i++) html += '<div class="cell empty"></div>';
      for (var d = 1; d <= daysInMonth; d++) {
        var dow = (firstDow + d - 1) % 7;
        var hn = holName(HS, Y, M, d);
        var of = offName(MOS, Y, M, d);
        var cls = "cell";
        if (dow === 0) cls += " sun";
        if (dow === 6) cls += " sat";
        if (hn) cls += " hol";
        if (of) cls += " mkt-closed";
        if (d < TODAY) cls += " past";
        if (state.selected === d) cls += " selected";
        var evs = byDay(d);
        /* 휴장 표시는 날짜 숫자 바로 옆에 붙이므로, 같은 뜻의 휴장 태그는 그 날 칸에서 뺀다 */
        var tagEvs = of ? evs.filter(function (e) { return e.cat !== "hol"; }) : evs;
        html += '<button type="button" class="' + cls + '" data-day="' + d + '">';
        html += '<div class="dnum"' + (hn ? ' title="' + esc(hn) + '"' : (of ? ' title="' + esc(of) + '(공휴일 아님)"' : '')) + '><span class="dnum-n">' + d +
          (of ? '<span class="mkt-off">휴장</span>' : '') + "</span>";
        if (d === TODAY) html += '<span class="today-pill">오늘</span>';
        html += "</div>";
        if (tagEvs.length) {
          html += '<div class="tags">';
          tagEvs.slice(0, 3).forEach(function (e) {
            html += '<span class="tag cat-' + esc(e.cat) + '">' + esc(e.short || e.catLabel || "") + "</span>";
          });
          if (tagEvs.length > 3) html += '<span class="tag cat-hol">+' + (tagEvs.length - 3) + "건</span>";
          html += "</div>";
        }
        html += "</button>";
      }
      $("calGrid").innerHTML = html;
      Array.prototype.forEach.call($("calGrid").querySelectorAll(".cell[data-day]"), function (el) {
        el.addEventListener("click", function () {
          var d = Number(el.getAttribute("data-day"));
          state.selected = (state.selected === d) ? null : d;
          renderGrid(); renderList();
        });
      });
    }

    function renderFilters() {
      var html = '<button type="button" class="fbtn ' + (state.cat === "all" ? "active" : "") + '" data-cat="all">전체</button>';
      cats().forEach(function (c) {
        html += '<button type="button" class="fbtn ' + (state.cat === c.key ? "active" : "") + '" data-cat="' + esc(c.key) + '">' + esc(c.label) + "</button>";
      });
      $("calFilters").innerHTML = html;
      Array.prototype.forEach.call($("calFilters").querySelectorAll(".fbtn"), function (btn) {
        btn.addEventListener("click", function () {
          state.cat = btn.getAttribute("data-cat");
          renderFilters(); renderList();
        });
      });
    }

    function renderList() {
      var M = state.view.m, Y = state.view.y;
      var items = (state.data.events || []).filter(function (e) {
        if (evY(e) !== state.view.y || evM(e) !== state.view.m) return false;
        if (state.selected !== null && Number(e.day) !== state.selected) return false;
        if (state.cat !== "all" && e.cat !== state.cat) return false;
        return true;
      });
      var nextItems = (state.data.events || []).filter(function (e) {
        return evYM(e) > viewYM() && (state.cat === "all" || e.cat === state.cat);
      }).sort(function (a, b) { return evYM(a) - evYM(b) || Number(a.day) - Number(b.day); });

      if (state.selected !== null) {
        var dow = new Date(Y, M - 1, state.selected).getDay();
        $("listTitle").textContent = M + "월 " + state.selected + "일(" + DOW[dow] + ") 일정";
        $("clearBtn").style.display = "inline-block";
      } else {
        $("listTitle").textContent = M + "월 주요 일정 (" + items.length + "건" + (nextItems.length ? " + 다음 달 " + nextItems.length + "건" : "") + ")";
        $("clearBtn").style.display = "none";
      }

      if (!items.length && !nextItems.length) {
        $("calList").innerHTML = '<p class="empty-msg">선택한 날짜·분류에 예정된 주요 일정이 없어요.</p>';
        return;
      }
      var html = "";
      items.forEach(function (e) {
        html += '<div class="ev"><span class="ev-badge cat-' + esc(e.cat) + '">' + esc(e.catLabel || "") + "</span>";
        html += '<div class="ev-body"><div class="ev-title">' + esc(e.title) + "</div>";
        html += '<div class="ev-meta">' + M + "/" + e.day + (e.wd ? "(" + esc(e.wd) + ")" : "") + (e.time ? " · " + esc(e.time) : "") + "</div>";
        if (e.note) html += '<div class="ev-note">' + esc(e.note) + "</div>";
        if (e.impact) html += '<span class="ev-impact">관련 업종 · ' + esc(e.impact) + "</span>";
        html += stocksHtml(e.stocks);
        html += companiesHtml(e.companies);
        html += "</div></div>";
      });
      if (nextItems.length) {
        html += '<div class="ev" style="border-top:0;padding-top:14px"><div class="ev-body"><div class="ev-title" style="color:var(--muted);font-size:13px">다음 달 예정 (' + esc(nextItems[0].year) + "년 " + esc(nextItems[0].month) + "월)</div></div></div>";
        nextItems.forEach(function (e) {
          html += '<div class="ev"><span class="ev-badge cat-' + esc(e.cat) + '">' + esc(e.catLabel || "") + "</span>";
          html += '<div class="ev-body"><div class="ev-title">' + esc(e.title) + "</div>";
          html += '<div class="ev-meta">' + esc(e.year) + "/" + esc(e.month) + "/" + esc(e.day) + (e.wd ? "(" + esc(e.wd) + ")" : "") + (e.time ? " · " + esc(e.time) : "") + "</div>";
          if (e.note) html += '<div class="ev-note">' + esc(e.note) + "</div>";
          if (e.impact) html += '<span class="ev-impact">관련 업종 · ' + esc(e.impact) + "</span>";
          html += stocksHtml(e.stocks);
          html += companiesHtml(e.companies);
          html += "</div></div>";
        });
      }
      $("calList").innerHTML = html;
    }

    function renderAll() {
      renderHead();
      if (state.data.weeks && state.data.weeks.length && state.mode === "week") renderWeek();
      renderGrid();
      renderFilters();
      renderList();
    }

    $("modeBar").addEventListener("click", function (e) {
      var b = e.target.closest(".mbtn");
      if (!b) return;
      state.mode = b.getAttribute("data-mode");
      renderHead();
      if (state.mode === "week") renderWeek();
    });
    $("prevWeek").addEventListener("click", function () { if (state.weekIdx > 0) { state.weekIdx--; renderWeek(); } });
    $("nextWeek").addEventListener("click", function () {
      if (state.weekIdx < weeksForView().length - 1) { state.weekIdx++; renderWeek(); }
    });
    $("prevMonth").addEventListener("click", function () { changeMonth(-1); });
    $("nextMonth").addEventListener("click", function () { changeMonth(1); });
    $("clearBtn").addEventListener("click", function () {
      state.selected = null; renderGrid(); renderList();
    });

    state.data.today = viewToday();
    resetWeekIdx();
    renderAll();

    if (cfg.dataUrl) {
      fetch(cfg.dataUrl, { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("no"); return r.json(); })
        .then(function (d) {
          if (d && d.events && d.events.length) {
            state.data = applyToday(d);
            state.view = { y: Number(d.year), m: Number(d.month) };
            state.selected = (Number(d.today) > 0 ? Number(d.today) : null);
            resetWeekIdx();
            renderAll();
          }
        })
        .catch(function () {});
    }
  }

  window.CalendarPage = { init: init };
})();
