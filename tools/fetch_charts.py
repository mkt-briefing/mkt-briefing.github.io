#!/usr/bin/env python3
"""data/charts/*.json 생성 — 홈페이지 커스텀 캔들 차트용 정적 시세.

브라우저는 CORS 때문에 야후 파이낸스를 직접 부를 수 없으므로,
발행(publish.sh)할 때 서버에서 캔들을 받아 같은 도메인의 정적 JSON으로 저장합니다.
briefing/app.py·premarket/app.py 의 /api/chart 와 같은 규칙(기간·세션 구분·3분봉 집계)을 씁니다.

사용: python3 tools/fetch_charts.py [--verbose]
  - data/briefing.json 의 지수·테마 종목, data/premarket.json 의 종목을 모두 모아
    {SYMBOL}_{interval}.json (1d / 30m / 15m / 3m) 을 만듭니다.
  - data/charts/index.json 에 표시 티커 → 파일 키 매핑과 갱신 시각을 남깁니다.
  - 특정 종목·주기 수집이 실패하면 그 파일은 건드리지 않고(기존 파일 보존) 경고만 남깁니다.
"""

import concurrent.futures
import datetime
import json
import os
import re
import sys
import threading
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
OUT_DIR = os.path.join(DATA_DIR, "charts")

INTERVALS = ("1d", "1w", "1mo", "30m", "15m", "3m")

# 미니앱(briefing/app.py)과 동일: (range, yahoo interval, includePrePost, ttl, 시간 포맷, 최대 봉 수)
INTERVAL_CFG = {
    "1d": ("2y", "1d", "false", 900, "%Y-%m-%d", 520),
    "1w": ("10y", "1wk", "false", 3600, "%Y-%m-%d", 200),
    "1mo": ("20y", "1mo", "false", 3600, "%Y-%m-%d", 120),
    "30m": ("1mo", "30m", "true", 180, "%m-%d %H:%M", 240),
    "15m": ("5d", "15m", "true", 120, "%m-%d %H:%M", 240),
    "3m": ("2d", "1m", "true", 60, "%m-%d %H:%M", 240),
}

# 지수 이름 → 야후 심볼
INDEX_MAP = {
    "다우": "^DJI",
    "다우존스": "^DJI",
    "S&P 500": "^GSPC",
    "S&P500": "^GSPC",
    "나스닥": "^IXIC",
    "나스닥 종합": "^IXIC",
    "필라 반도체": "^SOX",
    "필라델피아 반도체": "^SOX",
    "SOX": "^SOX",
    "유로스톡스50": "^STOXX50E",
    "유로스톡스 50": "^STOXX50E",
    "유로 스톡스 50": "^STOXX50E",
    "유로스탁스50": "^STOXX50E",
    "닛케이225": "^N225",
    "닛케이 225": "^N225",
    "닛케이": "^N225",
    "상해종합": "000001.SS",
    "상하이종합": "000001.SS",
    "나스닥100 선물": "NQ=F",
    "나스닥100선물": "NQ=F",
    "나스닥 100 선물": "NQ=F",
    "WTI 유가": "CL=F",
    "WTI유가": "CL=F",
    "코스피": "^KS11",
    "코스닥": "^KQ11",
    "원/달러": "KRW=X",
    "원달러": "KRW=X",
    "원/달러 환율": "KRW=X",
    "미 10년물": "^TNX",
    "미10년물": "^TNX",
    "미 10년물 국채금리": "^TNX",
}

# 따로 표기해야 하는 종목
SYMBOL_MAP = {
    "SKHY": "000660.KS",       # SK하이닉스 ADR → 국내 본주
    "BTC": "BTC-USD",
    "비트코인": "BTC-USD",
    "WTI": "CL=F",
    "금": "GC=F",
}

UA = {"User-Agent": "Mozilla/5.0 (compatible; mkt-briefing.github.io chart builder)"}
KST = datetime.timezone(datetime.timedelta(hours=9))
try:
    from zoneinfo import ZoneInfo
    NY_TZ = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    NY_TZ = datetime.timezone(datetime.timedelta(hours=-5))


def overnight_periods(meta):
    """야후 meta.tradingPeriods 에 야간('overnight') 구간이 오면 평탄화해 돌려준다."""
    tp = (meta or {}).get("tradingPeriods") or {}
    if not isinstance(tp, dict):
        return []
    out = []
    for p in tp.get("overnight") or []:
        if isinstance(p, list):
            out.extend(x for x in p if isinstance(x, dict))
        elif isinstance(p, dict):
            out.append(p)
    return out


def classify_session(ts, overnight=None):
    """봉 시각(에폭)을 미국 동부시간 세션으로 나눈다.

    night 21:00~03:59 · pre 04:00~09:29 · reg 09:30~15:59 · post 16:00~20:59
    (21:00부터는 다음 날 야간장이므로 post 는 20:59 까지)
    """
    for p in overnight or ():
        try:
            if p["start"] <= ts < p["end"]:
                return "night"
        except Exception:
            continue
    et = datetime.datetime.fromtimestamp(ts, tz=NY_TZ)
    hm = et.hour * 60 + et.minute
    if hm >= 21 * 60 or hm < 4 * 60:
        return "night"
    if hm < 9 * 60 + 30:
        return "pre"
    if hm < 16 * 60:
        return "reg"
    return "post"

VERBOSE = "--verbose" in sys.argv


def log(*a):
    if VERBOSE:
        print(*a)


def safe_key(sym):
    """파일 이름에 쓸 수 있는 키: ^IXIC → _IXIC, 053300.KS → 053300.KS"""
    return re.sub(r"[^A-Za-z0-9._-]", "_", sym).strip("_") or "X"


def get_json(url, params, timeout=12, tries=2):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            if i + 1 < tries:
                time.sleep(0.7 * (i + 1))
    raise last if last else RuntimeError("fetch failed")


def day_bar_from_intraday(sym, bar_day):
    """일봉 o/h/l 이 비어 있을 때 30분봉으로 그날 시·고·저·종가를 다시 만든다."""
    payload = get_json(
        "https://query1.finance.yahoo.com/v8/finance/chart/" + requests.utils.quote(sym, safe=""),
        {"range": "1mo", "interval": "30m", "includePrePost": "false"},
    )
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return None
    payload = result[0]
    ts_list = payload.get("timestamp") or []
    q = (payload.get("indicators") or {}).get("quote", [{}])[0]
    rows = []
    for i, ts in enumerate(ts_list):
        if datetime.datetime.fromtimestamp(ts, tz=KST).date() != bar_day:
            continue
        v = [
            (q.get(k) or [])[i] if i < len(q.get(k) or []) else None
            for k in ("open", "high", "low", "close")
        ]
        if None in v or not v[0]:
            continue
        rows.append([float(x) for x in v])
    if not rows:
        return None
    return (rows[0][0], max(r[1] for r in rows), min(r[2] for r in rows), rows[-1][3])


# ── 한국 개별 종목 분봉 — 네이버 1분봉(api.stock.naver.com) 1차 소스 ──────────────
# 야후(.KS/.KQ) 분봉은 KRX 정규장(09:00~15:30)만 준다. 네이버는 09:00~19:59(NXT 애프터마켓 20:00 마감)를
# 준다(2026-12-25 확인, 최근 약 6거래일까지). briefing/app.py 와 같은 규칙으로 리샘플링한다.
NAVER_MIN_URL = "https://api.stock.naver.com/chart/domestic/item/{code}/minute"
_KR_MIN_RE = re.compile(r"^([0-9][0-9A-Z]{5})(?:\.(?:KS|KQ))?$")
_NAVER_ROWS = {}
_NAVER_LOCK = threading.Lock()
_NAVER_TTL = 60.0


def _kr_code_of(sym):
    m = _KR_MIN_RE.match((sym or "").strip().upper())
    return m.group(1) if m else None


def _naver_fetch_rows(code):
    now = datetime.datetime.now(KST)
    end = now.strftime("%Y%m%d") + "2000"
    start = (now - datetime.timedelta(days=18)).strftime("%Y%m%d") + "0800"
    try:
        r = requests.get(NAVER_MIN_URL.format(code=code),
                         params={"startDateTime": start, "endDateTime": end},
                         headers=UA, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, list) or not data:
        return None
    rows = []
    for x in data:
        if not isinstance(x, dict):
            continue
        ld = str(x.get("localDateTime") or "")
        if len(ld) < 12:
            continue
        try:
            dt = datetime.datetime(int(ld[0:4]), int(ld[4:6]), int(ld[6:8]),
                                   int(ld[8:10]), int(ld[10:12]))
        except ValueError:
            continue
        try:
            o = float(x.get("openPrice")); h = float(x.get("highPrice"))
            l = float(x.get("lowPrice")); c = float(x.get("currentPrice"))
        except (TypeError, ValueError):
            continue
        if not o:
            o = c
        if not h:
            h = c
        if not l:
            l = c
        try:
            v = float(x.get("accumulatedTradingVolume") or 0)
        except (TypeError, ValueError):
            v = 0.0
        rows.append((dt, o, h, l, c, v))
    if not rows:
        return None
    rows.sort(key=lambda b: b[0])
    return rows


def _naver_rows(code):
    now = time.time()
    with _NAVER_LOCK:
        hit = _NAVER_ROWS.get(code)
        if hit and now - hit[0] < _NAVER_TTL:
            return hit[1]
    rows = _naver_fetch_rows(code)
    if rows:
        with _NAVER_LOCK:
            _NAVER_ROWS[code] = (time.time(), rows)
    return rows


def _naver_session(hhmm):
    if 800 <= hhmm < 900:
        return "pre"
    if 900 <= hhmm <= 1530:
        return "reg"
    if 1530 < hhmm <= 2000:
        return "post"
    return "reg"


def fetch_naver_minute(sym, interval):
    """한국 개별 종목 분봉 캔들 — 네이버 1분봉을 3m/15m/30m 으로 리샘플."""
    code = _kr_code_of(sym)
    if not code or interval not in ("3m", "15m", "30m"):
        return None
    rows = _naver_rows(code)
    if not rows:
        return None
    step = {"3m": 3, "15m": 15, "30m": 30}[interval]
    limit = INTERVAL_CFG[interval][5]
    buckets = {}
    by_day, order_days = {}, []
    for b in rows:
        d = b[0].date()
        if d not in by_day:
            by_day[d] = []
            order_days.append(d)
        by_day[d].append(b)
    for d in order_days:
        day_rows = by_day[d]
        vals = [float(b[5] or 0) for b in day_rows]
        nondec = all(vals[i] >= vals[i - 1] for i in range(1, len(vals)))
        if nondec and len(vals) > 2 and vals[-1] > 0:      # 누적값으로 오면 차분
            vols, prev = [], 0.0
            for v in vals:
                vols.append(max(0.0, v - prev)); prev = v
        else:                                               # 실제로는 1분 체결량
            vols = vals
        for (dt, o, h, l, c, _v), v in zip(day_rows, vols):
            bm = (dt.hour * 60 + dt.minute) // step * step
            bdt = datetime.datetime(dt.year, dt.month, dt.day, bm // 60, bm % 60)
            key = (d, bm)
            if key not in buckets:
                buckets[key] = [bdt, o, h, l, c, v]
            else:
                bk = buckets[key]
                bk[2] = max(bk[2], h); bk[3] = min(bk[3], l)
                bk[4] = c; bk[5] += v
    candles = []
    for key in sorted(buckets):
        bdt, o, h, l, c, v = buckets[key]
        candles.append({
            "d": bdt.strftime("%m-%d %H:%M"),
            "s": _naver_session(bdt.hour * 100 + bdt.minute),
            "o": round(o, 2), "h": round(h, 2), "l": round(l, 2), "c": round(c, 2),
            "v": int(round(v)),
        })
    candles = candles[-limit:]
    if not candles:
        return None
    return {
        "symbol": sym,
        "interval": interval,
        "currency": "KRW",
        "price": candles[-1]["c"],
        "candles": candles,
        "src": "naver",
        "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


def fetch_yahoo_candles(sym, interval):
    """briefing/app.py 와 같은 규칙으로 캔들 목록을 만든다."""
    # 한국 개별 종목 분봉(3m·15m·30m)은 네이버 1분봉(NXT 애프터마켓 20:00까지)을 1차 소스로 쓴다
    if interval in ("3m", "15m", "30m") and _kr_code_of(sym):
        nv = fetch_naver_minute(sym, interval)
        if nv and nv.get("candles"):
            return nv
    rng, y_iv, prepost, _ttl, fmt, limit = INTERVAL_CFG[interval]
    payload = get_json(
        "https://query1.finance.yahoo.com/v8/finance/chart/" + requests.utils.quote(sym, safe=""),
        {"range": rng, "interval": y_iv, "includePrePost": prepost},
    )
    if not payload:
        return None
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return None
    payload = result[0]
    meta = payload.get("meta") or {}
    ts_list = payload.get("timestamp") or []
    q = (payload.get("indicators") or {}).get("quote", [{}])[0]
    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    closes = q.get("close") or []
    vols = q.get("volume") or []
    currency = meta.get("currency", "USD")
    overnight = overnight_periods(meta)

    # 야후는 국내·아시아 지수의 마지막 일봉 종가를 비워 두는 때가 있다(값은 meta.regularMarketPrice에 있음).
    # 그 바가 이미 끝난 거래일이면 그 값으로 종가를 채워 마지막 봉이 통째로 사라지지 않게 한다.
    kr_symbol = (
        sym.startswith("^KS") or sym.startswith("^KQ") or sym.endswith(".KS") or sym.endswith(".KQ")
        or sym in ("^N225", "000001.SS")   # 닛케이·상해종합도 마지막 일봉 종가를 비워 두는 때가 있다
    )
    meta_price = meta.get("regularMarketPrice")
    now_kst = datetime.datetime.now(KST)
    today_kst = now_kst.date()
    kr_closed_today = (now_kst.hour, now_kst.minute) >= (16, 0)

    raw_bars = []
    for i, ts in enumerate(ts_list):
        o = opens[i] if i < len(opens) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        c = closes[i] if i < len(closes) else None
        if interval == "1d" and kr_symbol and meta_price and (c is None or not o or not h or not l):
            bar_day = datetime.datetime.fromtimestamp(ts, tz=KST).date()
            if bar_day < today_kst or (bar_day == today_kst and kr_closed_today):
                o, h, l, day_close = day_bar_from_intraday(sym, bar_day) or (meta_price, meta_price, meta_price, meta_price)
                c = c if c is not None else day_close
        if c is None:
            continue
        # ^TNX 같은 금리 지수는 주봉·월봉 마지막 봉의 시·고·저를 0으로 보낸다 — 종가로 채운다
        if not o:
            o = c
        if not h:
            h = c
        if not l:
            l = c
        raw_bars.append((
            int(ts), float(o), float(h), float(l), float(c),
            int(vols[i]) if i < len(vols) and vols[i] else 0,
        ))

    if interval == "3m":
        buckets = {}
        for ts, o, h, l, c, v in raw_bars:
            b = (ts // 180) * 180
            if b not in buckets:
                buckets[b] = [b, o, h, l, c, v]
            else:
                bk = buckets[b]
                bk[2] = max(bk[2], h)
                bk[3] = min(bk[3], l)
                bk[4] = c
                bk[5] += v
        raw_bars = [tuple(buckets[k]) for k in sorted(buckets)]

    candles = []
    for ts, o, h, l, c, v in raw_bars[-limit:]:
        dt = datetime.datetime.fromtimestamp(ts, tz=KST).strftime(fmt)
        sess = "reg"
        if interval in ("3m", "15m", "30m") and currency == "USD":
            sess = classify_session(ts, overnight)
        candles.append({
            "d": dt,
            "s": sess,
            "o": round(o, 2),
            "h": round(h, 2),
            "l": round(l, 2),
            "c": round(c, 2),
            "v": v,
        })

    if not candles:
        return None
    return {
        "symbol": sym,
        "interval": interval,
        "currency": currency,
        "price": meta.get("regularMarketPrice"),
        "candles": candles,
        "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


def ticker_from_stock(st):
    """data/*.json 종목 하나에서 티커를 뽑는다 (name 의 괄호 표기 포함)."""
    t = (st.get("ticker") or "").strip()
    if t:
        return t
    name = str(st.get("name") or "")
    m = re.search(r"\(([A-Za-z0-9.^]{1,12})\)", name)
    if m:
        return m.group(1)
    raw = name.strip()
    if re.fullmatch(r"[A-Z.]{1,6}", raw):
        return raw
    return ""


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def collect():
    """표시 티커 → {'symbol': '^IXIC' | None, 'name': str} 매핑을 모은다."""
    targets = {}

    def add(display, name=""):
        d = (display or "").strip()
        if not d:
            return
        if d not in targets:
            targets[d] = {"name": name or d, "symbol": None}

    briefing = load_json(os.path.join(DATA_DIR, "briefing.json")) or {}
    market = briefing.get("market") or {}
    for item in market.get("items") or []:
        label = (item.get("label") or "").strip()
        if label:
            add(label, label)
    for theme in market.get("themes") or []:
        for st in theme.get("stocks") or []:
            tk = ticker_from_stock(st)
            if tk:
                add(tk, st.get("name") or tk)

    pre = load_json(os.path.join(DATA_DIR, "premarket.json")) or {}
    for theme in pre.get("themes") or []:
        for st in theme.get("stocks") or []:
            tk = ticker_from_stock(st)
            if tk:
                add(tk, st.get("name") or tk)
        for kc in theme.get("kr_cards") or []:
            cd = (kc.get("code") or "").strip()
            if cd:
                suf = ".KS" if kc.get("market") == "코스피" else ".KQ"
                add(cd + suf, kc.get("name") or cd)

    # 국내 테마 브리핑 — 6자리 코드 + 시장 접미사(.KS/.KQ)를 그대로 티커로 쓴다
    kr_theme = load_json(os.path.join(DATA_DIR, "kr-theme.json")) or {}
    for kri in kr_theme.get("kr_indices") or []:
        label = (kri.get("label") or "").strip()
        if label:
            add(label, label)
    for st in kr_theme.get("stocks") or []:
        tk = (st.get("symbol") or st.get("code") or "").strip()
        if tk:
            add(tk, st.get("name") or tk)

    # 특징주·애프터 급등 — 6자리 코드에 시장 접미사를 붙여 넘긴다(국내 종목 차트)
    am = load_json(os.path.join(DATA_DIR, "aftermarket.json")) or {}
    for st in (am.get("today") or []) + (am.get("after") or []):
        code = (st.get("code") or "").strip()
        if not re.fullmatch(r"[0-9A-Z]{6}", code):
            continue
        suffix = "KS" if (st.get("market") or "KS") == "KS" else "KQ"
        add(code + "." + suffix, st.get("name") or code)

    # 🌱 선제 워치 — 국내 픽(6자리 코드 → .KS/.KQ 자동 판별) · 미국 픽 티커도 차트 대상에 넣는다 (2027-01-02)
    pw = (load_json(os.path.join(ROOT, "..", "stock-reviews", "preemptive-watch.json"))
          or load_json(os.path.join(DATA_DIR, "preemptive-watch.json")) or {})
    for it in pw.get("items") or []:
        for kp in it.get("kr_picks") or []:
            code = str(kp.get("code") or "").strip()
            if re.fullmatch(r"[0-9A-Z]{6}", code):
                add(code, kp.get("name") or code)
        for up in it.get("us_picks") or []:
            tk = str(up.get("ticker") or "").strip()
            if re.fullmatch(r"[A-Z0-9.\-]{1,10}", tk):
                add(tk, up.get("name") or tk)

    for display, info in targets.items():
        key = display.strip()
        up = key.upper()
        if key in INDEX_MAP:
            info["symbol"] = INDEX_MAP[key]
            info["kind"] = "index"
        elif up in INDEX_MAP:
            info["symbol"] = INDEX_MAP[up]
            info["kind"] = "index"
        elif up in SYMBOL_MAP:
            info["symbol"] = SYMBOL_MAP[up]
            info["kind"] = "kr" if re.match(r"\d{6}\.", SYMBOL_MAP[up]) else "stock"
        elif re.fullmatch(r"\d{6}", up):
            info["kr_code"] = up
            info["kind"] = "kr"
        elif re.fullmatch(r"[\^A-Z0-9.\-=&]{1,16}", up):
            info["symbol"] = up
            info["kind"] = "stock"
    return targets


def resolve_kr(code):
    """6자리 국내 코드 → .KS / .KQ 중 실제 시세가 있는 심볼.

    두 접미사가 모두 응답하는 경우가 있어(한쪽은 일봉만 채워지는 경우가 있음)
    일봉이 둘 다 있으면 분봉 봉 수가 많은 쪽을 고른다.
    """
    daily = {}
    for suf in (".KS", ".KQ"):
        try:
            res = fetch_yahoo_candles(code + suf, "1d")
        except Exception:
            res = None
        if res and res["candles"]:
            daily[code + suf] = res
    if not daily:
        return None
    if len(daily) == 1:
        return next(iter(daily))
    intraday = {}
    for sym in daily:
        try:
            res = fetch_yahoo_candles(sym, "15m")
        except Exception:
            res = None
        intraday[sym] = len(res["candles"]) if res else 0
    best = max(intraday, key=lambda s: (intraday[s], s.endswith(".KS")))
    return best


def write_chart(sym, interval, res):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"{safe_key(sym)}_{interval}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    return path


def main():
    started = time.time()
    only_kr_minute = "--kr-minute" in sys.argv
    targets = collect()
    if not targets:
        print("차트 대상 종목이 없습니다.")
        return 0

    old_index = load_json(os.path.join(OUT_DIR, "index.json")) or {}
    old_tickers = old_index.get("tickers") or {}

    # 국내 코드는 시장(.KS/.KQ)부터 확정 — 네트워크가 막히면 지난 발행 때 쓴 심볼을 그대로 승계
    for display, info in targets.items():
        code = info.get("kr_code")
        if code and not info.get("symbol"):
            if only_kr_minute:
                # 분봉만 갱신할 때는 시장 판별(야후 호출) 없이 지난 발행의 심볼을 그대로 쓴다
                prev = old_tickers.get(display) or {}
                sym = prev.get("symbol")
            else:
                try:
                    sym = resolve_kr(code)
                except Exception as e:  # noqa: BLE001
                    log(f"  ! {code} 시장 판별 실패: {e}")
                    sym = None
                if not sym:
                    prev = old_tickers.get(display) or {}
                    sym = prev.get("symbol")
            if sym:
                info["symbol"] = sym
                log(f"  · {code} → {sym}")
            else:
                log(f"  ! {code} 시세 없음")

    if only_kr_minute:
        # 한국 종목 분봉(3m·15m·30m)만 네이버 1분봉으로 빠르게 다시 만든다
        kr_symbols = sorted({i["symbol"] for i in targets.values()
                             if i.get("symbol") and _kr_code_of(i["symbol"])})
        tasks = [(sym, iv) for sym in kr_symbols for iv in ("3m", "15m", "30m")]
        workers = 8
        print(f"한국 종목 분봉 생성: 종목 {len(kr_symbols)}개 × 주기 3개 = {len(tasks)}건")
    else:
        symbols = sorted({i["symbol"] for i in targets.values() if i.get("symbol")})
        tasks = [(sym, iv) for sym in symbols for iv in INTERVALS]
        workers = 6
        print(f"차트 생성: 종목 {len(symbols)}개 × 주기 {len(INTERVALS)}개 = {len(tasks)}건")

    results = {}   # (symbol, interval) -> res | None
    lock_errors = []
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_yahoo_candles_safe, sym, iv): (sym, iv) for sym, iv in tasks}
        for fut in concurrent.futures.as_completed(futures):
            sym, iv = futures[fut]
            res = fut.result()
            results[(sym, iv)] = res
            done += 1
            if res:
                try:
                    write_chart(sym, iv, res)
                except Exception as e:  # noqa: BLE001
                    lock_errors.append(f"{sym}/{iv} 저장 실패: {e}")
            else:
                lock_errors.append(f"{sym}/{iv} 수집 실패(기존 파일 유지)")
            if done % 20 == 0 or done == len(tasks):
                print(f"  … {done}/{len(tasks)}")

    # index.json — 이전 파일 메타와 합쳐서 실패한 항목도 계속 열리게 한다
    old_charts = old_index.get("charts") or {}
    charts = dict(old_charts)
    for (sym, iv), res in results.items():
        key = safe_key(sym)
        entry = dict(charts.get(key) or {})
        if res:
            entry[iv] = {
                "file": f"{key}_{iv}.json",
                "price": res.get("price"),
                "currency": res.get("currency"),
                "bars": len(res.get("candles") or []),
                "fetched_at": res.get("fetched_at"),
            }
        elif iv not in entry:
            path = os.path.join(OUT_DIR, f"{key}_{iv}.json")
            if os.path.exists(path):
                prev = load_json(path) or {}
                entry[iv] = {
                    "file": f"{key}_{iv}.json",
                    "price": prev.get("price"),
                    "currency": prev.get("currency"),
                    "bars": len(prev.get("candles") or []),
                    "fetched_at": prev.get("fetched_at"),
                }
        charts[key] = entry

    tickers = {}
    for display, info in targets.items():
        sym = info.get("symbol")
        if not sym:
            continue
        key = safe_key(sym)
        if not (charts.get(key) or {}).get("1d") and not (charts.get(key) or {}):
            continue
        tickers[display] = {
            "symbol": sym,
            "key": key,
            "name": info.get("name") or display,
            "kind": info.get("kind", "stock"),
        }

    index = {
        "updated": datetime.datetime.now(KST).isoformat(timespec="seconds"),
        "intervals": list(INTERVALS),
        "tickers": tickers,
        "charts": charts,
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))

    ok = sum(1 for v in results.values() if v)
    print(f"완료: {ok}/{len(tasks)}건 · 티커 {len(tickers)}개 · {time.time() - started:.1f}초")
    for e in lock_errors:
        print("  ! " + e)
    # 전부 실패하면 발행 스크립트가 알아챌 수 있게 0이 아닌 값으로 끝낸다
    return 0 if ok else 1


def fetch_yahoo_candles_safe(sym, interval):
    try:
        return fetch_yahoo_candles(sym, interval)
    except Exception as e:  # noqa: BLE001
        log(f"  ! {sym} {interval}: {e}")
        return None


if __name__ == "__main__":
    sys.exit(main())
