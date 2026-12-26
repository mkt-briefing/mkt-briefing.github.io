#!/usr/bin/env python3
"""📈 프리마켓 종목의 전일 정규장 마감가·등락률과 세션별 등락 추이(trend) 채우기.

종목 옆에 크게 보이는 숫자(price·pct)는 **직전(전일) 미국 정규장 마감 가격과 그날 정규장 등락률**이다.
각 종목의 trend = {"after":…, "1500":…, "1830":…, "1930":…} 는 모두 **그 전일 정규장 종가 대비 등락률(%)**
이고, 형식은 {"pct": 1.25, "str": "+1.25%"} (그 시각 기록이 없으면 null → 화면에는 "-").

사용 예:
    python3 tools/premarket_trend.py --refresh-close        # price·pct·close_date = 전일 정규장 마감가·등락률(야후 일봉)
    python3 tools/premarket_trend.py --slot after          # 애프터장 종가 % 를 야후에서 계산해 채움
    python3 tools/premarket_trend.py --slot 1500           # 지금(15:00) 시세의 전일 종가 대비 등락률을 1500에 기록
    python3 tools/premarket_trend.py --slot 1830           # 지금(18:30) 시세의 전일 종가 대비 등락률을 1830에 기록
    python3 tools/premarket_trend.py --slot 1930           # 지금(19:30) 시세의 전일 종가 대비 등락률을 1930에 기록
    python3 tools/premarket_trend.py --show                # 지금 추이를 표로 확인

규칙:
  · 한 번 적은 칸은 지우지 않는다(15:00 이 하루의 첫 기록이므로 그때 1830·1930 만 비운다).
  · 1500·1830·1930 은 **그 시각 야후 시세**를 '직전 정규장 종가'와 비교해 계산해 적는다
    (종목 옆 pct 는 전일 정규장 등락률이라 그 값을 그대로 옮겨 적으면 안 된다).
    야후 조회가 안 되면 JSON에 적혀 있는 live_pct 값을 쓰고, 그것도 없으면 그 칸은 비워 둔다.
  · **18:30·19:30 실행은 같은 날 15분봉에서 앞선 슬롯(15:00·18:30)을 자동으로 채운다**
    (그 시각이 지나쳤는데 그 실행이 없었을 때 19:30 한 번으로 세 칸을 맞추기 위해서다.
     이미 값이 있는 칸은 지우지 않는다. 15:00 실행은 예전처럼 1830·1930 을 비운다.)
  · after 는 야후 15분봉(range=5d, includePrePost)에서 '직전에 끝난 정규장'의 마지막 정규장 봉과
    그 뒤 애프터마켓(16:00~20:00 ET) 마지막 봉을 비교해 계산한다. 미국 티커가 아니면 null.
  · refresh-close 는 야후 일봉(range=1mo)에서 '직전에 끝난 정규장'의 종가와 그 앞 정규장 종가를
    비교해 price(예: $104.64)·pct(예: +5.07%)·close_date(예: 12/8)를 채운다.
"""
import argparse
import datetime
import json
import pathlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "data" / "premarket.json"
HISTORY = ROOT / "data" / ".trend_history.json"   # 같은 날 안전판(rewrite 대비, git 제외)
NY = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")

SLOTS = ("after", "1805", "1830", "1900", "1930", "2000")
LABELS = {"after": "애프터", "1805": "18:05", "1830": "18:30", "1900": "19:00", "1930": "19:30", "2000": "20:00"}
# 같은 날 안의 시각 슬롯(15분봉에서 되살릴 수 있는 칸)과 그 KST 시각
SLOT_ORDER = ("1805", "1830", "1900", "1930", "2000")
SLOT_TIMES = {"1805": (18, 5), "1830": (18, 30), "1900": (19, 0), "1930": (19, 30), "2000": (20, 0)}

SYMBOL_MAP = {}

US_TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def num(v):
    """'+5.51%' · '-0.3%' · 5.51 → float (없으면 None)."""
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v if v is not None else "").replace("−", "-"))
    return float(m.group(0)) if m else None


def cell(v):
    """등락률 → {"pct":…, "str":"+1.25%"} (없으면 None)."""
    if v is None:
        return None
    v = round(float(v), 2)
    return {"pct": v, "str": f"{v:+.2f}%"}


def symbol_of(stock):
    """JSON 종목 → 야후 심볼 (미국 티커가 아니면 None)."""
    raw = str(stock.get("ticker") or "").strip().upper()
    if not raw or not US_TICKER.match(raw):
        return None
    return SYMBOL_MAP.get(raw, raw)


def yahoo_daily(sym, timeout=12):
    """야후 일봉에서 '끝난 정규장'들의 (ET 날짜, 종가) 목록과 통화."""
    import requests
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{sym}?range=1mo&interval=1d"
    )
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
    if r.status_code != 200:
        return None
    res = ((r.json().get("chart") or {}).get("result") or [])
    if not res:
        return None
    p = res[0]
    meta = p.get("meta") or {}
    ts = p.get("timestamp") or []
    q = (p.get("indicators") or {}).get("quote") or [{}]
    closes = (q[0] or {}).get("close") or []
    volumes = (q[0] or {}).get("volume") or []
    now = datetime.datetime.now(NY)
    today = now.date()
    mins = now.hour * 60 + now.minute
    out = []
    for i, t in enumerate(ts):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        d = datetime.datetime.fromtimestamp(int(t), tz=NY).date()
        # 오늘 정규장이 아직 안 끝났으면 오늘 봉은 '끝난 정규장'이 아니다.
        if d > today or (d == today and mins < 16 * 60):
            continue
        v = volumes[i] if i < len(volumes) else None
        out.append((d, float(c), float(v) if v else 0.0))
    rmt = meta.get("regularMarketTime")
    rmp = meta.get("regularMarketPrice")
    if rmt and rmp is not None:
        rd = datetime.datetime.fromtimestamp(int(rmt), tz=NY).date()
        if (rd < today or (rd == today and mins >= 16 * 60)) and (not out or rd > out[-1][0]):
            rv = meta.get("regularMarketVolume")
            out.append((rd, float(rmp), float(rv) if rv else 0.0))
    return {"sessions": out, "currency": meta.get("currency") or "USD"}


def prev_close_info(sym):
    """직전(전일) 정규장 종가와 그날 정규장 등락률 — 종목 옆에 크게 보이는 숫자.

    dollar_vol = 전일 정규장 종가 × 그날 거래량 (정규장 거래대금 — 장전 실측이 없을 때 가중 폴백용, 2026-12-26).
    """
    got = yahoo_daily(sym)
    if not got or not got["sessions"]:
        return None
    sessions = got["sessions"]
    d, close, vol = sessions[-1]
    pct = None
    if len(sessions) >= 2 and sessions[-2][1]:
        pct = round((close / sessions[-2][1] - 1) * 100, 2)
    return {"date": d, "close": close, "pct": pct, "volume": vol,
            "dollar_vol": int(round(close * vol)) if vol and close else 0,
            "currency": got["currency"]}


def fmt_price(v, currency="USD"):
    sym = "$" if (currency or "USD") == "USD" else ""
    try:
        return f"{sym}{float(v):,.2f}"
    except (TypeError, ValueError):
        return ""


def live_change(sym, timeout=12):
    """지금 시세의 '직전 정규장 종가' 대비 등락률(%) — 야간장·프리마켓 시세.

    기준 종가는 일봉의 '끝난 정규장' 종가를 쓴다(야후 1일봉 meta 의 chartPreviousClose 는
    범위 시작 전 종가라 야간장에서 이틀치 등락률이 될 수 있다).
    """
    import requests
    info = prev_close_info(sym)
    base = info["close"] if info else None
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{sym}?range=1d&interval=15m&includePrePost=true"
    )
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
    if r.status_code != 200:
        return None
    res = ((r.json().get("chart") or {}).get("result") or [])
    if not res:
        return None
    p = res[0]
    meta = p.get("meta") or {}
    closes = ((p.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    vals = [float(c) for c in closes if c is not None]
    last_bar = vals[-1] if vals else None

    def _f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    full, reg = _f(meta.get("fulldayPrice")), _f(meta.get("regularMarketPrice"))
    # fulldayPrice 가 정규장 종가와 같으면 그 종목은 야간·프리 시세가 아직 없는 것 → 마지막 봉(애프터) 종가를 쓴다.
    price = full
    if price is None or (reg is not None and full is not None and abs(full - reg) < 1e-9):
        price = last_bar if last_bar is not None else (reg or full)
    if price is None or not base:
        return None
    return round((price / base - 1) * 100, 2)


def refresh_prev_close(data):
    """모든 미국 종목의 price·pct·close_date 를 '전일 정규장 마감가·등락률'로 채운다."""
    todo, seen = [], set()
    for s in stocks_of(data):
        sym = symbol_of(s)
        if not sym or sym in seen:
            continue
        seen.add(sym)
        todo.append((s, sym))
    if not todo:
        return 0
    got = {}
    pool = ThreadPoolExecutor(max_workers=min(10, len(todo)))
    futs = {pool.submit(prev_close_info, sym): sym for _, sym in todo}
    for f, sym in futs.items():
        try:
            got[sym] = f.result()
        except Exception:
            got[sym] = None
    pool.shutdown(wait=True)
    n = 0
    for s, sym in todo:
        info = got.get(sym)
        if not info:
            continue
        s["price"] = fmt_price(info["close"], info.get("currency"))
        if info["pct"] is not None:
            s["pct"] = cell(info["pct"])["str"]
        s["close_date"] = f"{info['date'].month}/{info['date'].day}"
        if info.get("dollar_vol"):
            s["dollar_vol"] = int(info["dollar_vol"])  # 전일 정규장 거래대금 — 장전 실측 없을 때 가중 폴백 (2026-12-26)
        n += 1
    return n


def yahoo_bars(sym, timeout=12):
    import requests
    # range=5d 조회는 당일 프리마켓 봉이 빠진 채 전일 애프터장에서 멈추는 경우가 있어(2026-12-24),
    # 최근 7일을 period 로 명시해 오늘 프리마켓 15분봉까지 받는다.
    now_ny = datetime.datetime.now(NY)
    p2 = int(now_ny.timestamp())
    p1 = int((now_ny - datetime.timedelta(days=7)).timestamp())
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{sym}?period1={p1}&period2={p2}&interval=15m&includePrePost=true"
    )
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout)
    if r.status_code != 200:
        return []
    res = ((r.json().get("chart") or {}).get("result") or [])
    if not res:
        return []
    p = res[0]
    ts = p.get("timestamp") or []
    closes = ((p.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    out = []
    for i, t in enumerate(ts):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        out.append((datetime.datetime.fromtimestamp(int(t), tz=NY), float(c)))
    return out


def after_pct(sym, ref_date=None):
    """직전에 끝난 정규장의 애프터마켓 종가 등락률(%) — 정규장 종가 대비.

    ref_date(ET 날짜)를 주면 그날 정규장을 기준으로 계산한다(지난 날짜 데이터를 채울 때).
    """
    bars = yahoo_bars(sym)
    if not bars:
        return None
    days = {}
    for et, c in bars:
        mins = et.hour * 60 + et.minute
        phase = "pre" if mins < 9 * 60 + 30 else ("reg" if mins < 16 * 60 else "post")
        d = days.setdefault(et.date(), {"reg": [], "post": []})
        if phase == "reg":
            d["reg"].append(c)
        elif phase == "post":
            d["post"].append(c)
    now = datetime.datetime.now(NY)
    if ref_date is not None:
        reg, post = days.get(ref_date, {"reg": [], "post": []})["reg"], days.get(ref_date, {"reg": [], "post": []})["post"]
        if reg and post:
            return round((post[-1] / reg[-1] - 1) * 100, 2)
        return None
    for day in sorted(days, reverse=True):
        reg, post = days[day]["reg"], days[day]["post"]
        if not reg or not post:
            continue
        post_end = datetime.datetime.combine(day, datetime.time(20, 0), NY)
        if post_end > now:          # 애프터장이 아직 안 끝났으면 그 앞 정규장을 쓴다
            continue
        return round((post[-1] / reg[-1] - 1) * 100, 2)
    return None


def slot_pcts(sym, timeout=12):
    """당일(KST) 15:00·18:30·19:30 시점의 '전일 정규장 종가 대비' 등락률을 야후 15분봉에서 계산한다.

    19:30 한 번만 돌려도 15:00·18:30 칸을 되살릴 수 있게 하는 계산입니다.
    15분봉이 없는 시각은 그 직전 봉의 종가를 쓴니다(데이터가 아예 없으면 그 칸은 빠짐).
    """
    info = prev_close_info(sym)
    base = info["close"] if info else None
    if not base:
        return {}
    bars = yahoo_bars(sym)
    if not bars:
        return {}
    today = datetime.datetime.now(KST).date()
    out = {}
    for key in SLOT_ORDER:
        hh, mm = SLOT_TIMES[key]
        target = datetime.datetime.combine(today, datetime.time(hh, mm), KST)
        last = None
        for et, c in bars:
            kt = et.astimezone(KST)
            if kt.date() != today:
                continue
            if kt <= target:
                last = c
            else:
                break
        if last is not None:
            out[key] = round((last / base - 1) * 100, 2)
    return out


def stocks_of(data):
    for th in data.get("themes") or []:
        for s in th.get("stocks") or []:
            yield s


def trend_of(s):
    tr = s.get("trend")
    return tr if isinstance(tr, dict) else {}


def fill_after(data, only_missing=False, ref_date=None):
    todo, seen = [], set()
    for s in stocks_of(data):
        tr = trend_of(s)
        if only_missing and tr.get("after"):
            continue
        sym = symbol_of(s)
        if not sym or sym in seen:
            continue
        seen.add(sym)
        todo.append((s, sym))
    if not todo:
        return 0
    got = {}
    pool = ThreadPoolExecutor(max_workers=min(10, len(todo)))
    futs = {pool.submit(after_pct, sym, ref_date): sym for _, sym in todo}
    for f, sym in futs.items():
        try:
            got[sym] = f.result()
        except Exception:
            got[sym] = None
    pool.shutdown(wait=True)
    n = 0
    for s, sym in todo:
        if got.get(sym) is not None:
            s.setdefault("trend", {})
            if not isinstance(s["trend"], dict):
                s["trend"] = {}
            s["trend"]["after"] = cell(got[sym])
            n += 1
    return n


def _key(s):
    return str(s.get("ticker") or s.get("name") or "").strip()


def load_history():
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_history(data, session):
    hist = {"session": session, "trend": {}}
    for s in stocks_of(data):
        k = _key(s)
        if k:
            hist["trend"][k] = trend_of(s)
    try:
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def restore_same_day(data, session):
    """같은 날 먼저 적어 둔 칸을 되살린다(테마 JSON 을 통째로 다시 써도 18:30·19:30 이 살아 있게)."""
    hist = load_history()
    if hist.get("session") != session:
        return 0
    n = 0
    for s in stocks_of(data):
        old = (hist.get("trend") or {}).get(_key(s)) or {}
        tr = s.get("trend")
        if not isinstance(tr, dict):
            tr = {}
        for k in SLOTS:
            if tr.get(k) is None and old.get(k) is not None:
                tr[k] = old[k]
                n += 1
        s["trend"] = tr
    return n


# 실제 프리마켓 체결 거래대금(pre_dollar_vol)을 기록할 슬롯 — 2026-12-24 CNBC 실측 연결
PREMARKET_DV_SLOTS = ("1805", "1830", "1900", "1930", "2000")
CNBC_QUOTE_URL = "https://quote.cnbc.com/quote-html-webservice/quote.htm"
# 실측 출처로 인정하는 값 — 이 출처가 없는 pre_dollar_vol(추정치)은 가중치로 쓰지 않고 삭제·정규장 폴백(2026-12-26)
REAL_PRE_DV_SRC = ("cnbc_cta", "stockanalysis_epv")


def cnbc_premarket_dollar_vols(syms, timeout=8):
    """실제 장전 체결 거래대금 = 프리마켓 누적 체결량 × 프리마켓 현재가 (CNBC 확장시간 시세).

    · ExtendedMktQuote.type == 'PRE_MKT' 이고 last_time 이 오늘(ET)인 종목만 인정(어제·애터마켓 값 배제).
    · volume 은 CTA 통합 테이프 기준 프리마켓 누적 주식 수, last 는 프리마켓 현재가.
    · 실패하면 {}를 돌려주고 기존 pre_dollar_vol 을 그대로 둔다. 단, 실측 출처(pre_dv_src)가 없는
      과거 추정치(0.15%×정규장·$220만 하한 등)는 남아 있으면 지워지고 정규장 dollar_vol 가중으로 폴백한다(2026-12-26).
    """
    import requests
    ticks = [t for t in dict.fromkeys([str(x or "").strip().upper() for x in syms])
             if t and US_TICKER.match(t)]
    out = {}
    if not ticks:
        return out
    today_et = datetime.datetime.now(NY).date().isoformat()
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
           "Accept": "application/json"}
    for i in range(0, len(ticks), 25):
        chunk = ticks[i:i + 25]
        try:
            r = requests.get(CNBC_QUOTE_URL, params={
                "symbols": "|".join(chunk), "requestMethod": "itv", "noform": "1",
                "partnerId": "2", "fund": "1", "exthrs": "1", "output": "json",
            }, headers=hdr, timeout=timeout)
            if r.status_code != 200:
                continue
            qs = ((r.json().get("ITVQuoteResult") or {}).get("ITVQuote")) or []
        except Exception:
            continue
        for q in qs:
            ext = q.get("ExtendedMktQuote") or {}
            if str(ext.get("type") or "").upper() != "PRE_MKT":
                continue
            sym = str(q.get("symbol") or "").upper()
            lt = str(ext.get("last_time") or "")
            if not lt.startswith(today_et):
                continue
            try:
                vol = int(float(str(ext.get("volume") or "0").replace(",", "")))
                px = float(str(ext.get("last") or "0").replace(",", ""))
            except Exception:
                continue
            if vol <= 0 or px <= 0:
                continue
            out[sym] = {"vol": vol, "price": px, "dollar_vol": int(round(vol * px)),
                        "at": lt[11:16] + " ET", "src": "cnbc_cta"}
    return out


def apply_slot(data, slot):
    """지금 시세의 '전일 정규장 종가 대비' 등락률을 그 칸에 적는다.

    18:30·19:30 실행에서는 같은 날 15분봉에서 앞선 슬롯(15:00·18:30) 값을 함께 계산해
    비어 있는 칸을 채운다(이미 값이 있는 칸은 보존).
    종목 옆 pct 는 전일 정규장 등락률이라 그 값을 옮겨 적지 않고, 야후에서 지금 시세를 새로 받아
    '직전 정규장 종가'와 비교한다(조회 실패 시 JSON의 live_pct, 그것도 없으면 그 칸은 비운다).
    """
    todo, seen = [], set()
    for s in stocks_of(data):
        sym = symbol_of(s)
        if sym and sym not in seen:
            seen.add(sym)
            todo.append((s, sym))
    want_past = slot in SLOT_ORDER and SLOT_ORDER.index(slot) > 0

    def _probe(sym):
        got = {"live": live_change(sym), "slots": {}}
        if want_past:
            got["slots"] = slot_pcts(sym)
        return got

    got = {}
    if todo:
        pool = ThreadPoolExecutor(max_workers=min(10, len(todo)))
        futs = {pool.submit(_probe, sym): sym for _, sym in todo}
        for f, sym in futs.items():
            try:
                got[sym] = f.result()
            except Exception:
                got[sym] = None
        pool.shutdown(wait=True)

    # 실제 프리마켓 체결 거래대금(pre_dollar_vol) — 프리마켓 시간대 슬롯에서만, 받은 종목만 갱신
    pre_dv = {}
    if slot in PREMARKET_DV_SLOTS:
        pre_dv = cnbc_premarket_dollar_vols([sym for _, sym in todo])

    n = 0
    filled = 0
    dv_n = 0
    for s in stocks_of(data):
        tr = s.get("trend")
        if not isinstance(tr, dict):
            tr = {}
            s["trend"] = tr
        for k in SLOTS:
            tr.setdefault(k, None)
        sym = symbol_of(s)
        pv = pre_dv.get(sym) if sym else None
        if pv:
            s["pre_dollar_vol"] = int(pv["dollar_vol"])
            s["pre_vol"] = int(pv["vol"])
            s["pre_dv_at"] = pv["at"]
            s["pre_dv_src"] = pv["src"]
            dv_n += 1
        elif s.get("pre_dollar_vol") and str(s.get("pre_dv_src") or "").strip().lower() not in REAL_PRE_DV_SRC:
            # 실측 출처가 없는 장전 거래대금 추정치 — 금지(2026-12-26): 값을 비우고 정규장 dollar_vol 가중으로 폴백
            s["pre_dollar_vol"] = None
            for _k in ("pre_vol", "pre_dv_at", "pre_dv_src"):
                s.pop(_k, None)
        payload = got.get(sym) if sym else None
        v = (payload or {}).get("live")
        if v is None:
            v = num(s.get("live_pct"))
        if v is not None:
            tr[slot] = cell(v)
            if slot == "1805":          # 하루의 첫 기록 — 이전 날 프리장 값은 비운다
                tr["1830"] = None
                tr["1900"] = None
                tr["1930"] = None
                tr["2000"] = None
            n += 1
        # 앞선 시각 슬롯: 비어 있으면 15분봉에서 계산한 값으로 채운다(있으면 보존)
        for k in (SLOT_ORDER[:SLOT_ORDER.index(slot)] if want_past else ()):
            pv = ((payload or {}).get("slots") or {}).get(k)
            if pv is not None and tr.get(k) is None:
                tr[k] = cell(pv)
                filled += 1
    return n, filled, dv_n


def table(data):
    rows = []
    for s in stocks_of(data):
        tr = trend_of(s)
        cells = []
        for k in SLOTS:
            v = num(tr.get(k)) if tr.get(k) is not None else None
            cells.append("-" if v is None else f"{v:+.2f}%")
        close = f"{s.get('price') or '-'} ({s.get('pct') or '-'})"
        rows.append(f"{str(s.get('ticker') or s.get('name') or ''):>9}  {close:>22}  "
                    f"{cells[0]:>8}  {cells[1]:>8}  {cells[2]:>8}  {cells[3]:>8}  {cells[4]:>8}  {cells[5]:>8}   {s.get('name') or ''}")
    head = (f"{'티커':>9}  {'전일 정규장 마감':>22}  {'애프터':>8}  {'18:05':>8}  "
            f"{'18:30':>8}  {'19:00':>8}  {'19:30':>8}   종목")
    return "\n".join([head] + rows)


def _match_brace(text, start):
    """start 위치의 '{' 와 짝이 맞는 '}' 다음 위치."""
    depth, i, n = 0, start, len(text)
    in_str, esc = False, False
    while i < n:
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("JSON 객체의 끝을 찾지 못했습니다")


def dumps_pretty(data):
    """보기 좋은 JSON — 단, 종목별 trend 는 한 줄로 접어 읽기 쉽게."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    out, i = [], 0
    while True:
        j = text.find('"trend": {', i)
        if j < 0:
            out.append(text[i:])
            break
        out.append(text[i:j])
        start = text.index("{", j)
        end = _match_brace(text, start)
        block = json.loads(text[start:end])
        out.append('"trend": ' + json.dumps(block, ensure_ascii=False, separators=(", ", ": ")))
        i = end
    return "".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description="프리마켓 세션별 등락 추이 채우기")
    ap.add_argument("--slot", choices=SLOTS + ("none",), default="none",
                    help="기록할 칸 (after / 1805 / 1830 / 1900 / 1930 / 2000)")
    ap.add_argument("--file", default=str(DEFAULT_FILE))
    ap.add_argument("--show", action="store_true", help="지금 추이만 표로 보여 주고 끝낸다")
    ap.add_argument("--refresh-close", action="store_true",
                    help="price·pct·close_date 를 전일 정규장 마감가·등락률로 채운다")
    ap.add_argument("--no-after", action="store_true", help="after 자동 채우기를 하지 않는다")
    ap.add_argument("--ref-date", default=None,
                    help="after 계산 기준 정규장 날짜(ET, YYYY-MM-DD) — 지난 날 데이터를 채울 때")
    ap.add_argument("--dry-run", action="store_true", help="파일에 쓰지 않는다")
    args = ap.parse_args()

    path = pathlib.Path(args.file)
    if not path.exists():
        print(f"파일이 없습니다: {path}", file=sys.stderr)
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))

    if args.show:
        print(table(data))
        return 0

    if args.refresh_close:
        n = refresh_prev_close(data)
        print(f"전일 정규장 마감가·등락률 {n}건 기록")

    if args.slot == "none" and not args.refresh_close:
        ap.print_help()
        return 1

    if args.slot == "after":
        ref = (datetime.date.fromisoformat(args.ref_date) if args.ref_date else None)
        n = fill_after(data, ref_date=ref)
        print(f"애프터장 종가 등락률 {n}건 기록")
    elif args.slot != "none":
        session = datetime.datetime.now(KST).strftime("%Y-%m-%d")
        back = restore_same_day(data, session)
        if back:
            print(f"같은 날 기록 {back}칸 되살림")
        if not args.no_after:
            ref = (datetime.date.fromisoformat(args.ref_date) if args.ref_date else None)
            fill_after(data, only_missing=True, ref_date=ref)
        n, filled, dv_n = apply_slot(data, args.slot)
        cleared = " (1830·1900·1930 비움)" if args.slot == "1805" else ""
        print(f"{LABELS[args.slot]} 등락률 {n}건 기록{cleared}")
        if filled:
            print(f"앞선 시각 슬롯(15:00·18:30) 자동 복원 {filled}칸")
        if dv_n:
            print(f"실제 프리마켓 거래대금(pre_dollar_vol) {dv_n}종목 실측 갱신 (CNBC 확장시간 체결량×현재가)")

    print(table(data))
    if args.dry_run:
        print("(--dry-run: 파일에 쓰지 않았습니다)")
        return 0
    path.write_text(dumps_pretty(data), encoding="utf-8")
    save_history(data, datetime.datetime.now(KST).strftime("%Y-%m-%d"))
    print(f"저장: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
