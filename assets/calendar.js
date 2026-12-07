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

  function init(cfg) {
    var root = document.getElementById("app");
    if (!root) return;
    var state = { data: cfg.fallback, mode: cfg.fallback.weeks ? "week" : "month", weekIdx: 0, selected: null, cat: "all" };

    root.innerHTML = [
      '<header class="cal-head">',
      '  <div><p class="eyebrow" id="calEyebrow"></p><h1 id="calTitle"></h1></div>',
      '  <span class="tz">한국시간 (KST)</span>',
      '</header>',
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
    function byDay(d) {
      return (state.data.events || []).filter(function (e) { return Number(e.day) === Number(d); });
    }

    function legendHtml() {
      return cats().map(function (c) {
        return '<span><i class="dot cat-' + esc(c.key) + '"></i>' + esc(c.label) + "</span>";
      }).join("");
    }

    function renderHead() {
      $("calEyebrow").textContent = state.data.label || "";
      $("calTitle").textContent = state.data.title || "";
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
      var w = (state.data.weeks || [])[state.weekIdx];
      if (!w) return;
      $("weekTitle").textContent = w.label || "";
      $("prevWeek").disabled = state.weekIdx === 0;
      $("nextWeek").disabled = state.weekIdx === (state.data.weeks || []).length - 1;
      var Y = state.data.year, M = state.data.month;
      var html = "";
      (w.days || []).forEach(function (d) {
        var dow = new Date(Y, M - 1, d).getDay();
        var dcls = "wday-date" + (dow === 0 ? " sun" : (dow === 6 ? " sat" : ""));
        var evs = byDay(d);
        html += '<div class="wday"><div class="wday-head"><span class="' + dcls + '">' + M + "월 " + d + "일(" + DOW[dow] + ")</span>";
        if (Number(d) === Number(state.data.today)) html += '<span class="today-pill">오늘</span>';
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
            html += "</div></div>";
          });
        }
        html += "</div>";
      });
      $("weekList").innerHTML = html || '<p class="empty-msg">이 주에는 등록된 일정이 없어요.</p>';
    }

    function renderGrid() {
      var Y = state.data.year, M = state.data.month, TODAY = Number(state.data.today);
      var firstDow = new Date(Y, M - 1, 1).getDay();
      var daysInMonth = new Date(Y, M, 0).getDate();
      var html = "";
      for (var i = 0; i < firstDow; i++) html += '<div class="cell empty"></div>';
      for (var d = 1; d <= daysInMonth; d++) {
        var dow = (firstDow + d - 1) % 7;
        var cls = "cell";
        if (dow === 0) cls += " sun";
        if (dow === 6) cls += " sat";
        if (d < TODAY) cls += " past";
        if (state.selected === d) cls += " selected";
        var evs = byDay(d);
        html += '<button type="button" class="' + cls + '" data-day="' + d + '">';
        html += '<div class="dnum"><span>' + d + "</span>";
        if (d === TODAY) html += '<span class="today-pill">오늘</span>';
        html += "</div>";
        if (evs.length) {
          html += '<div class="tags">';
          evs.slice(0, 3).forEach(function (e) {
            html += '<span class="tag cat-' + esc(e.cat) + '">' + esc(e.short || e.catLabel || "") + "</span>";
          });
          if (evs.length > 3) html += '<span class="tag cat-hol">+' + (evs.length - 3) + "건</span>";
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
      var M = state.data.month;
      var items = (state.data.events || []).filter(function (e) {
        if (state.selected !== null && Number(e.day) !== state.selected) return false;
        if (state.cat !== "all" && e.cat !== state.cat) return false;
        return true;
      });

      if (state.selected !== null) {
        var dow = new Date(state.data.year, M - 1, state.selected).getDay();
        $("listTitle").textContent = M + "월 " + state.selected + "일(" + DOW[dow] + ") 일정";
        $("clearBtn").style.display = "inline-block";
      } else {
        $("listTitle").textContent = M + "월 주요 일정 (" + items.length + "건)";
        $("clearBtn").style.display = "none";
      }

      if (!items.length) {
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
        html += "</div></div>";
      });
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
      if (state.weekIdx < (state.data.weeks || []).length - 1) { state.weekIdx++; renderWeek(); }
    });
    $("clearBtn").addEventListener("click", function () {
      state.selected = null; renderGrid(); renderList();
    });

    renderAll();

    if (cfg.dataUrl) {
      fetch(cfg.dataUrl, { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("no"); return r.json(); })
        .then(function (d) {
          if (d && d.events && d.events.length) {
            state.data = d;
            state.weekIdx = 0;
            (d.weeks || []).forEach(function (w, i) {
                if (w.days && w.days.indexOf(Number(d.today)) >= 0) state.weekIdx = i;
            });
            renderAll();
          }
        })
        .catch(function () {});
    }
  }

  window.CalendarPage = { init: init };
})();
