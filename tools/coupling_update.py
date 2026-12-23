#!/usr/bin/env python3
"""🧭 야간 · 프리 반도체 연동 데이터 생성·갱신.

18:05 · 18:30 · 19:00 · 19:30 · 20:00 다섯 시점의 등락률(%)과
18:00~20:00 선차트 시계열을 아래 9개 순서로 생성한다.
  1. 나스닥 선물 (NQ=F)
  2. 코스피 야간선물 (alphapulse.co.kr 1차 · yagan.picjjang.com 1분봉·백업)
  3. SK하이닉스 (000660 · 국내 NXT 애프터)
  4. 삼성전자 (005930 · 국내 NXT 애프터)
  5. 마이크론 (MU)
  6. SK하이닉스 ADR (SKHY)
  7. 샌디스크 (SNDK)
  8. TSMC (TSM)
  9. 엔비디아 (NVDA)

사용 예:
  python3 tools/coupling_update.py --slot 1930
  python3 tools/coupling_update.py --slot 2000
  python3 tools/coupling_update.py --date 2026-12-15 --slot 2000
"""
import argparse
import datetime
import json
import pathlib
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_FILE = ROOT / "data" / "coupling.json"
SNAP_DIR = pathlib.Path("/workspace/scheduled-actions/📸-종가배팅-실시간-스냅샷/state")
KST = ZoneInfo("Asia/Seoul")
NY = ZoneInfo("America/New_York")

SLOTS = ("1805", "1830", "1900", "1930", "2000")
SLOT_HM = {"1805": (18, 5), "1830": (18, 30), "1900": (19, 0), "1930": (19, 30), "2000": (20, 0)}

ITEMS = [
    {"id": "NQ",     "name": "나스닥 선물",     "sub": "NQ=F · 야간선물",       "group": "index",  "yahoo": "NQ=F", "color": "#2563eb"},
    {"id": "YAGAN",  "name": "코스피 야간선물", "sub": "KOSPI200 · 야간선물",   "group": "index",  "yahoo": None,   "color": "#7c3aed"},
    {"id": "000660", "name": "SK하이닉스",      "sub": "000660 · NXT 애프터",   "group": "kr",     "yahoo": None,   "color": "#e03e36"},
    {"id": "005930", "name": "삼성전자",        "sub": "005930 · NXT 애프터",   "group": "kr",     "yahoo": None,   "color": "#0ea5e9"},
    {"id": "MU",     "name": "마이크론",        "sub": "MU · 미 프리마켓",      "group": "us",     "yahoo": "MU",   "color": "#10b981"},
    {"id": "SKHY",   "name": "SK하이닉스 ADR",  "sub": "SKHY · 미 프리마켓",    "group": "us",     "yahoo": "SKHY", "color": "#f59e0b"},
    {"id": "SNDK",   "name": "샌디스크",        "sub": "SNDK · 미 프리마켓",    "group": "us",     "yahoo": "SNDK", "color": "#ec4899"},
    {"id": "TSM",    "name": "TSMC",            "sub": "TSM · 미 프리마켓",     "group": "us",     "yahoo": "TSM",  "color": "#14b8a6"},
    {"id": "NVDA",   "name": "엔비디아",        "sub": "NVDA · 미 프리마켓",    "group": "us",     "yahoo": "NVDA", "color": "#84cc16"},
]


def fnum(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("%", "").replace("+", "").strip())
    except Exception:
        return None


def fmt_pct(v):
    if v is None:
        return None
    v = round(float(v), 2)
    return {"pct": v, "str": f"{v:+.2f}%"}


def load_snapshots(date_str):
    out = {}
    for s in ("1805", "1830", "1900", "1930", "1950", "2000"):
        p = SNAP_DIR / f"{date_str}_{s}.json"
        if p.exists():
            try:
                out[s] = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    return out


def latest_snapshot_date():
    if not SNAP_DIR.exists():
        return datetime.datetime.now(KST).strftime("%Y-%m-%d")
    dates = sorted({p.name[:10] for p in SNAP_DIR.glob("*_1930.json")})
    return dates[-1] if dates else datetime.datetime.now(KST).strftime("%Y-%m-%d")


def fetch_yahoo_window(sym, date_str):
    """야후 5분봉/1분봉에서 기준 종가 대비 KST 18:00~20:00 시계열과 슬롯별 % 반환."""
    target_date = datetime.date.fromisoformat(date_str)
    # 전일(직전) 정규장 마감가 구하기 (선물은 당일 1d5m chartPreviousClose 사용)
    prev_close = None
    if sym.endswith("=F"):
        try:
            r_1d = requests.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=5m",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10,
            )
            if r_1d.status_code == 200:
                res1 = (r_1d.json().get("chart") or {}).get("result") or []
                if res1:
                    prev_close = fnum((res1[0].get("meta") or {}).get("chartPreviousClose"))
        except Exception:
            pass
    if prev_close is None:
        try:
            r_d = requests.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1mo&interval=1d",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10,
            )
            if r_d.status_code == 200:
                res = (r_d.json().get("chart") or {}).get("result") or []
                if res:
                    ts = res[0].get("timestamp") or []
                    closes = ((res[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
                    for i, t in enumerate(ts):
                        c = closes[i] if i < len(closes) else None
                        if c is None:
                            continue
                        dt_kst = datetime.datetime.fromtimestamp(int(t), tz=KST)
                        # 해당 한국날짜 18:00 이전에 끝난 정규장 종가
                        if dt_kst < datetime.datetime(target_date.year, target_date.month, target_date.day, 18, 0, tzinfo=KST):
                            prev_close = float(c)
                    meta1 = res[0].get("meta") or {}
                    rmt = meta1.get("regularMarketTime")
                    rmp = _fnum(meta1.get("regularMarketPrice"))
                    cutoff_dt = datetime.datetime(target_date.year, target_date.month, target_date.day, 18, 0, tzinfo=KST)
                    if rmt and rmp and datetime.datetime.fromtimestamp(int(rmt), tz=KST) < cutoff_dt:
                        prev_close = rmp
        except Exception:
            pass

    pts = []
    try:
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=5m&includePrePost=true",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        if r.status_code == 200:
            res = (r.json().get("chart") or {}).get("result") or []
            if res:
                meta = res[0].get("meta") or {}
                if prev_close is None:
                    prev_close = fnum(meta.get("chartPreviousClose"))
                ts = res[0].get("timestamp") or []
                closes = ((res[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
                t_start = datetime.datetime(target_date.year, target_date.month, target_date.day, 18, 0, tzinfo=KST)
                t_end = datetime.datetime(target_date.year, target_date.month, target_date.day, 20, 0, tzinfo=KST)
                for i, t in enumerate(ts):
                    c = closes[i] if i < len(closes) else None
                    if c is None or not prev_close:
                        continue
                    dt = datetime.datetime.fromtimestamp(int(t), tz=KST)
                    if t_start <= dt <= t_end:
                        pct = (float(c) / prev_close - 1.0) * 100.0
                        pts.append((dt, round(pct, 2), float(c)))
    except Exception:
        pass
    return prev_close, pts


def pick_slot_from_pts(pts, date_str, slot_key):
    if not pts:
        return None
    h, m = SLOT_HM[slot_key]
    target_date = datetime.date.fromisoformat(date_str)
    cutoff = datetime.datetime(target_date.year, target_date.month, target_date.day, h, m, tzinfo=KST) + datetime.timedelta(minutes=2)
    best = None
    for dt, pct, _px in pts:
        if dt <= cutoff:
            best = pct
    return best


def fetch_naver_minute_window(code, date_str, snaps, max_hm="20:00"):
    """네이버 1분봉 API에서 KST 18:00~20:00 전체 흐름을 전일 종가 대비 %로 반환."""
    # 전일 종가 역산: 스냅샷이나 네이버 basic의 closePrice - compareToPreviousClosePrice
    prev_close = None
    try:
        r_b = requests.get(f"https://m.stock.naver.com/api/stock/{code}/basic", headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        if r_b.status_code == 200:
            bd = r_b.json()
            # basic의 closePrice는 직전 정규장 또는 당일 마감가
            cp = fnum(bd.get("closePrice"))
            ov = bd.get("overMarketPriceInfo") or {}
            op = fnum(ov.get("overPrice")) or cp
            diff = fnum(ov.get("compareToPreviousClosePrice")) or fnum(bd.get("compareToPreviousClosePrice"))
            if op is not None and diff is not None:
                prev_close = op - diff
    except Exception:
        pass
    if prev_close is None:
        for s in ("1950", "1930", "1900", "1830", "1805"):
            if s in snaps:
                sd = (((snaps[s].get("stocks_naver") or {}).get("data") or {}).get(code) or {})
                px = fnum(sd.get("price"))
                pct = fnum(sd.get("pct"))
                if px and pct is not None:
                    prev_close = px / (1.0 + pct / 100.0)
                    break
    if not prev_close:
        return []
    ymd = date_str.replace("-", "")
    out = []
    try:
        r = requests.get(f"https://api.stock.naver.com/chart/domestic/item/{code}/minute", headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code == 200:
            rows = r.json() or []
            for row in rows:
                ldt = str(row.get("localDateTime") or "")
                if not ldt.startswith(ymd) or len(ldt) < 12:
                    continue
                hm = f"{ldt[8:10]}:{ldt[10:12]}"
                if hm < "18:00" or hm > max_hm:
                    continue
                px = fnum(row.get("currentPrice"))
                if px is not None:
                    out.append({"t": hm, "pct": round((px / prev_close - 1.0) * 100.0, 2)})
    except Exception:
        pass
    # 2분 간격 이상으로 깔끔히 정리 (최대 ~60pt)
    if len(out) > 65:
        out = out[::2] + ([out[-1]] if out[-1] != out[::2][-1] else [])
    return out


def fetch_naver_after(code):
    """현재/종료 후 네이버 애프터마켓 등락률(%)."""
    try:
        r = requests.get(
            f"https://m.stock.naver.com/api/stock/{code}/basic",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=8,
        )
        if r.status_code == 200:
            d = r.json()
            ov = d.get("overMarketPriceInfo") or {}
            pct = fnum(ov.get("fluctuationsRatio"))
            if pct is None:
                pct = fnum(d.get("fluctuationsRatio"))
            return pct
    except Exception:
        pass
    return None


def fetch_yagan_live():
    try:
        r = requests.get("https://yagan.picjjang.com/api/quotes.php?action=nightfutures", headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code == 200:
            d = r.json()
            if isinstance(d, dict) and (d.get("price") is not None or d.get("changePct") is not None):
                return d
    except Exception:
        pass
    return None


def fetch_yagan_day_close():
    """주간 코스피200 선물 종가(영웅문·KRX·sonmul.co.kr 공식 기준가) 조회."""
    try:
        r = requests.get("https://yagan.picjjang.com/api/quotes.php?action=kis_futures&type=kospi200", headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        if r.status_code == 200:
            d = r.json()
            px = fnum((d or {}).get("price"))
            if px and px > 100:
                return px
    except Exception:
        pass
    return None


ALPHAPULSE_FLOW = "https://alphapulse.co.kr/api/smart-flow"   # 야선레이더 — KOSPI200 야간선물(KIS OpenAPI)·선물 수급 실시간


def fetch_alphapulse_night():
    """야선레이더(alphapulse) derivativeMatrix[KOSPI200_NIGHT] — 야간선물 현재가·등락률 1차."""
    try:
        r = requests.get(ALPHAPULSE_FLOW, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        if r.status_code == 200:
            d = r.json()
            for it in (d.get("derivativeMatrix") or []):
                if isinstance(it, dict) and it.get("id") == "KOSPI200_NIGHT":
                    px = fnum(it.get("price"))
                    if px is None:
                        return None
                    chg = fnum(it.get("netChange"))
                    pct = fnum(it.get("pctChange"))
                    base = round(px - chg, 2) if chg is not None else None   # 주간선물 종가 기준
                    if pct is None and base:
                        pct = round((px / base - 1.0) * 100.0, 2)
                    upd = str(it.get("updatedAtKst") or d.get("updatedAtKst") or "").strip()
                    if upd.endswith("KST"):
                        upd = upd[:-3].strip()
                    return {"price": px, "pct": pct, "chg": chg, "base": base, "updated": upd or None}
    except Exception:
        pass
    return None


def build_coupling(date_str, slot):
    import os; _pm_p = "/workspace/mkt-briefing.github.io/data/premarket.json"; pm_data = json.load(open(_pm_p, encoding="utf-8")) if os.path.exists(_pm_p) else {}
    pm_trends = {}
    _cp_p = "/workspace/mkt-briefing.github.io/data/coupling.json"
    _old_cp = json.load(open(_cp_p, encoding="utf-8")) if os.path.exists(_cp_p) else {}
    old_series_map = {
        _it["id"]: _it.get("series") or []
        for _it in (_old_cp.get("items") or [])
        if _old_cp.get("date") == date_str
    }
    pm_dt = (pm_data.get("date") or pm_data.get("updated_at") or "")[:10]
    if pm_dt == date_str or (not pm_dt and pm_data):
        for _th in pm_data.get("themes") or []:
            for _st in _th.get("stocks") or []:
                _tk = _st.get("ticker")
                if _tk and isinstance(_st.get("trend"), dict):
                    pm_trends[_tk] = _st["trend"]
    snaps = load_snapshots(date_str)
    allowed_slots = SLOTS if slot == "2000" else ("1805", "1830", "1900", "1930")

    yahoo_syms = [it["yahoo"] for it in ITEMS if it["yahoo"]]
    yahoo_data = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_yahoo_window, sym, date_str): sym for sym in yahoo_syms}
        for fut, sym in futs.items():
            try:
                yahoo_data[sym] = fut.result()
            except Exception:
                yahoo_data[sym] = (None, [])

    rows = []
    for it in ITEMS:
        iid = it["id"]
        slots_out = {s: None for s in SLOTS}
        series = []
        y_meta = None

        if it["yahoo"]:
            _prev, pts = yahoo_data.get(it["yahoo"], (None, []))
            snap_key = iid.lower()
            pm_tk = pm_trends.get(iid)
            for s in allowed_slots:
                val = None
                if pm_tk and isinstance(pm_tk.get(s), dict) and pm_tk[s].get("pct") is not None:
                    val = fnum(pm_tk[s]["pct"])
                if val is None:
                    val = pick_slot_from_pts(pts, date_str, s)
                if val is None and s in snaps:
                    sd = ((snaps[s].get(snap_key) or {}).get("data") or {})
                    val = fnum(sd.get("ext_pct") if sd.get("ext_pct") is not None else sd.get("pct"))
                slots_out[s] = fmt_pct(val)

            # 18:00~20:00 선차트 포인트
            for dt, pct, _px in pts:
                if slot != "2000" and (dt.hour > 19 or (dt.hour == 19 and dt.minute > 35)):
                    continue
                series.append({"t": dt.strftime("%H:%M"), "pct": pct})
            # 스냅샷 시점 보강(야후 프리마켓 빈 구간 메우기)
            if not series:
                for s in ("1805", "1830", "1900", "1930", "1950", "2000"):
                    if s == "2000" and slot != "2000":
                        continue
                    v = slots_out.get(s)
                    if v is not None:
                        lbl = "19:50" if s == "1950" else f"{s[:2]}:{s[2:]}"
                        series.append({"t": lbl, "pct": v["pct"]})

        elif iid == "YAGAN":
            today_str = datetime.datetime.now(KST).strftime("%Y-%m-%d")
            is_today = date_str == today_str
            # 현재가·등락률 1차 — 야선레이더(alphapulse) KOSPI200_NIGHT (주간선물 종가 기준).
            # 1분봉 points와 실패 시 폴백은 기존 yagan + 주간종가 기준 재계산.
            ap = fetch_alphapulse_night() if is_today else None
            ap_pct = fnum((ap or {}).get("pct"))
            yag_live = fetch_yagan_live() if is_today else None
            day_close = fetch_yagan_day_close() if is_today else None
            best_snap = None
            if yag_live and yag_live.get("points"):
                best_snap = yag_live
            else:
                for s in ("2000", "1950", "1930", "1900", "1830", "1805"):
                    if s in snaps and ((snaps[s].get("yagan_futures") or {}).get("data") or {}).get("points"):
                        best_snap = snaps[s]["yagan_futures"]["data"]
                        break
            base_c = fnum((ap or {}).get("base")) or day_close or fnum((best_snap or {}).get("prevClose"))
            for s in allowed_slots:
                val = None
                if s in snaps:
                    sd = ((snaps[s].get("yagan_futures") or {}).get("data") or {})
                    s_px = fnum(sd.get("price"))
                    if s_px is not None and base_c:
                        val = (s_px / base_c - 1.0) * 100.0
                    else:
                        val = fnum(sd.get("changePct"))
                if val is None and best_snap and best_snap.get("points") and base_c:
                    td = datetime.date.fromisoformat(date_str)
                    hh, mm = int(s[:2]), int(s[2:])
                    cut = datetime.datetime(td.year, td.month, td.day, hh, mm, tzinfo=KST)
                    for pt in best_snap["points"]:
                        ts_ms = pt.get("t")
                        px = fnum(pt.get("v") if pt.get("v") is not None else (pt.get("c") if pt.get("c") is not None else pt.get("p")))
                        if ts_ms and px is not None:
                            dt = datetime.datetime.fromtimestamp(ts_ms / 1000.0 if ts_ms > 1e12 else ts_ms, tz=KST)
                            if dt <= cut:
                                val = (px / base_c - 1.0) * 100.0
                if val is None and s == "2000" and "1950" in snaps:
                    sd19 = ((snaps["1950"].get("yagan_futures") or {}).get("data") or {})
                    s_px = fnum(sd19.get("price"))
                    val = ((s_px / base_c - 1.0) * 100.0) if (s_px is not None and base_c) else fnum(sd19.get("changePct"))
                if val is None and s == slot and ap_pct is not None:
                    val = ap_pct
                slots_out[s] = fmt_pct(val)

            if best_snap:
                prev_c = base_c or fnum(best_snap.get("prevClose"))
                target_date = datetime.date.fromisoformat(date_str)
                t_start = datetime.datetime(target_date.year, target_date.month, target_date.day, 18, 0, tzinfo=KST)
                t_end = datetime.datetime(target_date.year, target_date.month, target_date.day, 20 if slot == "2000" else 19, 0 if slot == "2000" else 35, tzinfo=KST)
                seen_hm = set()
                for pt in best_snap.get("points") or []:
                    ts_ms = pt.get("t")
                    px = fnum(pt.get("v") if pt.get("v") is not None else (pt.get("c") if pt.get("c") is not None else pt.get("p")))
                    if not ts_ms or px is None or not prev_c:
                        continue
                    ts_sec = ts_ms / 1000.0 if ts_ms > 1e12 else ts_ms
                    dt = datetime.datetime.fromtimestamp(ts_sec, tz=KST)
                    if t_start <= dt <= t_end:
                        hm = dt.strftime("%H:%M")
                        if hm not in seen_hm:
                            seen_hm.add(hm)
                            series.append({"t": hm, "pct": round((px / prev_c - 1.0) * 100.0, 2)})
            if ap_pct is not None and is_today:
                now_kst = datetime.datetime.now(KST)
                hm_now = now_kst.hour * 60 + now_kst.minute
                if 18 * 60 <= hm_now <= 20 * 60 + 15:
                    cur_hm = "20:00" if (slot == "2000" or hm_now >= 20 * 60) else now_kst.strftime("%H:%M")
                    if not series or series[-1]["t"] < cur_hm:
                        series.append({"t": cur_hm, "pct": round(float(ap_pct), 2)})
            if not series:
                for s in allowed_slots:
                    if slots_out[s] is not None:
                        series.append({"t": f"{s[:2]}:{s[2:]}", "pct": slots_out[s]["pct"]})
            _ap_px = fnum((ap or {}).get("price"))
            y_meta = {"price": _ap_px if _ap_px is not None else fnum((yag_live or {}).get("price")),
                      "src": ("alphapulse" if (ap_pct is not None and _ap_px is not None) else ("yagan" if yag_live else "snapshot"))}

        elif iid in ("000660", "005930"):
            for s in allowed_slots:
                val = None
                if s in snaps:
                    sd = (((snaps[s].get("stocks_naver") or {}).get("data") or {}).get(iid) or {})
                    ov = sd.get("overMarketPriceInfo") or {}
                    val = fnum(ov.get("fluctuationsRatio") if ov.get("fluctuationsRatio") is not None else sd.get("pct"))
                elif s == "2000":
                    today_str = datetime.datetime.now(KST).strftime("%Y-%m-%d")
                    if date_str == today_str:
                        val = fetch_naver_after(iid)
                    if val is None and "1950" in snaps:
                        sd = (((snaps["1950"].get("stocks_naver") or {}).get("data") or {}).get(iid) or {})
                        ov = sd.get("overMarketPriceInfo") or {}
                        val = fnum(ov.get("fluctuationsRatio") if ov.get("fluctuationsRatio") is not None else sd.get("pct"))
                slots_out[s] = fmt_pct(val)

            series = fetch_naver_minute_window(iid, date_str, snaps, max_hm="20:00" if slot == "2000" else "19:35")
            if not series:
                for s in ("1805", "1830", "1900", "1930", "1950", "2000"):
                    if s == "2000" and slot != "2000":
                        continue
                    val = None
                    if s in snaps:
                        sd = (((snaps[s].get("stocks_naver") or {}).get("data") or {}).get(iid) or {})
                        ov = sd.get("overMarketPriceInfo") or {}
                        val = fnum(ov.get("fluctuationsRatio") if ov.get("fluctuationsRatio") is not None else sd.get("pct"))
                    elif s == "2000" and slots_out["2000"] is not None:
                        val = slots_out["2000"]["pct"]
                    if val is not None:
                        series.append({"t": f"{s[:2]}:{s[2:]}", "pct": round(val, 2)})

        # 최신 유효값
        latest = None
        for s in reversed(SLOTS):
            if slots_out[s] is not None:
                latest = slots_out[s]
                break
        if slot == "2000" and slots_out.get("2000") is not None:
            if not series or series[-1]["t"] < "20:00":
                series.append({"t": "20:00", "pct": slots_out["2000"]["pct"]})

        rows.append({
            "id": iid,
            "name": it["name"],
            "sub": it["sub"],
            "group": it["group"],
            "color": it["color"],
            "latest": latest,
            "slots": slots_out,
            "series": series,
            **({"price": y_meta.get("price"), "src": y_meta.get("src")} if y_meta else {}),
        })

    # 9개 시계열 끝 시각을 공통 끝점(가장 최신 시각)으로 정렬해 선 길이를 맞춘다
    end_times = [r["series"][-1]["t"] for r in rows if r.get("series")]
    if end_times:
        common_end = max(end_times)
        for r in rows:
            ser = r.get("series") or []
            if ser and ser[-1]["t"] < common_end:
                ser.append({"t": common_end, "pct": ser[-1]["pct"]})

    return {
        "date": date_str,
        "slot": slot,
        "updated": datetime.datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "slots": list(SLOTS),
        "items": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (기본 오늘, 스냅샷 없으면 최근일)")
    ap.add_argument("--slot", choices=("1930", "2000"), default="2000")
    args = ap.parse_args()

    today_str = datetime.datetime.now(KST).strftime("%Y-%m-%d")
    date_str = args.date or today_str
    if not (SNAP_DIR / f"{date_str}_1805.json").exists() and not args.date:
        date_str = latest_snapshot_date()

    data = build_coupling(date_str, args.slot)
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장 완료: {OUT_FILE} (기준일 {date_str}, 슬롯 {args.slot}, 항목 {len(data['items'])}개)")
    for row in data["items"]:
        vals = " | ".join(f"{s}:{(row['slots'][s] or {}).get('str', '-')}" for s in SLOTS)
        print(f"  {row['name']:<12} [{len(row['series']):>2}pt] {vals}")


if __name__ == "__main__":
    main()
