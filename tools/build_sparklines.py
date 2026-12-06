#!/usr/bin/env python3
"""data/sparks.json 생성 — 종목별 '당일 장중 흐름' 스파크라인 데이터.

홈페이지(index.html·premarket.html)는 종목 행 아래에 당일(프리마켓 → 정규장 → 애프터마켓)
15분봉 흐름을 작은 선그래프로 그립니다. 브라우저는 CORS 때문에 야후를 직접 부를 수 없어
발행(publish.sh) 때 여기서 한 번에 받아 같은 도메인의 정적 JSON 으로 저장합니다.

(국내 테마 페이지의 종가 미니 추세선은 tools/build_sparks.py 가 data/kr-theme.json 에 채웁니다.
 이 스크립트는 미국 프리마켓 흐름용 data/sparks.json 만 만듭니다.)

형식:
    {"updated": "2026-12-07T07:55:00+09:00",
     "interval": "15m",
     "sparks": {"NVDA": [143.93, ...], ...},
     "meta":   {"NVDA": {"day": "2026-12-04", "label": "프리→애프터", "bars": 65, "t0": 1796374800, "t1": 1796432399}, ...}}

사용:
    python3 tools/build_sparklines.py     # data/briefing.json · data/premarket.json 의 종목으로 생성
"""
import datetime
import json
import os
import re
import sys

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
OUT_PATH = os.path.join(DATA_DIR, "sparks.json")

INTERVAL = "15m"
RANGE = "5d"
MAX_POINTS = 48          # 선그래프에 그릴 점 수
BATCH = 20               # 야후 한 번에 요청할 심볼 수
UA = {"User-Agent": "Mozilla/5.0 (compatible; skilee67.github.io spark builder)"}
KST_TZ = datetime.timezone(datetime.timedelta(hours=9))
try:
    from zoneinfo import ZoneInfo
    NY_TZ = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    NY_TZ = datetime.timezone(datetime.timedelta(hours=-5))

# 지수 이름 → 야후 심볼 (fetch_charts.py 와 같은 규칙)
INDEX_MAP = {
    "다우": "^DJI", "다우존스": "^DJI",
    "S&P 500": "^GSPC", "S&P500": "^GSPC",
    "나스닥": "^IXIC", "나스닥 종합": "^IXIC",
    "필라 반도체": "^SOX", "필라델피아 반도체": "^SOX", "SOX": "^SOX",
    "코스피": "^KS11", "코스닥": "^KQ11",
}
SYMBOL_MAP = {"SKHY": "000660.KS", "BTC": "BTC-USD", "비트코인": "BTC-USD"}


def log(*a):
    print(*a)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def ticker_from_stock(st):
    """data/*.json 종목 하나에서 표시 티커를 뽑는다 (fetch_charts.py 와 같은 규칙)."""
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


def collect_targets():
    """표시 티커 → 야후 심볼."""
    display = []

    def add(tk):
        tk = (tk or "").strip()
        if tk and tk not in display:
            display.append(tk)

    briefing = load_json(os.path.join(DATA_DIR, "briefing.json")) or {}
    for theme in (briefing.get("market") or {}).get("themes") or []:
        for st in theme.get("stocks") or []:
            add(ticker_from_stock(st))

    pre = load_json(os.path.join(DATA_DIR, "premarket.json")) or {}
    for theme in pre.get("themes") or []:
        for st in theme.get("stocks") or []:
            add(ticker_from_stock(st))

    targets = {}
    for tk in display:
        up = tk.upper()
        if up in SYMBOL_MAP:
            targets[tk] = SYMBOL_MAP[up]
        elif tk in INDEX_MAP:
            targets[tk] = INDEX_MAP[tk]
        elif up in INDEX_MAP:
            targets[tk] = INDEX_MAP[up]
        elif re.fullmatch(r"[A-Z][A-Z0-9.\-^]{0,11}", up):
            targets[tk] = up
    return targets


def _sess_of(et):
    hm = et.hour * 60 + et.minute
    if hm < 9 * 60 + 30:
        return "프리"
    if hm > 16 * 60:
        return "애프터"
    return "정규"


def _sess_kr(_t):
    return "정규"


def _downsample(vals, n):
    if len(vals) <= n:
        return vals
    step = (len(vals) - 1) / (n - 1)
    idx = sorted({int(round(i * step)) for i in range(n)})
    return [vals[i] for i in idx]


def build_spark(ts_list, closes, tz=NY_TZ, sess_fn=_sess_of):
    """(타임스탬프, 종가) → 마지막 거래일 장중 흐름 (앱 백엔드와 같은 규칙)."""
    by_day = {}
    for ts, c in zip(ts_list, closes):
        if not isinstance(c, (int, float)):
            continue
        t = datetime.datetime.fromtimestamp(int(ts), tz=tz)
        by_day.setdefault(t.date().isoformat(), []).append((int(ts), float(c), sess_fn(t)))
    if not by_day:
        return None
    days = sorted(by_day)
    series = by_day[days[-1]]
    if len(series) < 8 and len(days) > 1:
        series = by_day[days[-2]][-16:] + series
    vals = _downsample([round(c, 2) for _, c, _ in series], MAX_POINTS)
    if len(vals) < 2:
        return None
    first, last = series[0][2], series[-1][2]
    return {
        "v": vals,
        "day": days[-1],
        "label": first if first == last else (first + "→" + last),
        "bars": len(series),
        "t0": series[0][0],
        "t1": series[-1][0],
    }


def fetch_batch(symbols):
    r = requests.get(
        "https://query1.finance.yahoo.com/v7/finance/spark",
        params={
            "symbols": ",".join(symbols),
            "range": RANGE,
            "interval": INTERVAL,
            "includePrePost": "true",
        },
        headers=UA,
        timeout=12,
    )
    r.raise_for_status()
    out = {}
    for item in (r.json().get("spark") or {}).get("result") or []:
        sym = item.get("symbol")
        resp = (item.get("response") or [{}])[0]
        ts_list = resp.get("timestamp") or []
        q = ((resp.get("indicators") or {}).get("quote") or [{}])[0]
        closes = q.get("close") or []
        if not sym or not ts_list or not closes:
            continue
        krw = (resp.get("meta") or {}).get("currency") == "KRW" or sym.endswith((".KS", ".KQ"))
        built = build_spark(ts_list, closes, KST_TZ, _sess_kr) if krw else build_spark(ts_list, closes)
        if built:
            out[sym] = built
    return out


def main():
    targets = collect_targets()
    if not targets:
        log("스파크라인 대상 종목이 없습니다.")
        return 0

    symbols = []
    for sym in targets.values():
        if sym not in symbols:
            symbols.append(sym)

    by_symbol = {}
    for i in range(0, len(symbols), BATCH):
        chunk = symbols[i:i + BATCH]
        try:
            got = fetch_batch(chunk)
        except Exception as e:  # noqa: BLE001
            log(f"  ! 스파크 배치 실패({i // BATCH + 1}): {e}")
            continue
        by_symbol.update(got)
        log(f"  · {i + len(chunk)}/{len(symbols)}")

    sparks, meta = {}, {}
    for display, sym in targets.items():
        built = by_symbol.get(sym)
        if not built:
            continue
        sparks[display] = built["v"]
        meta[display] = {k: built.get(k) for k in ("day", "label", "bars", "t0", "t1")}

    if not sparks:
        # 네트워크가 막히면 기존 파일을 그대로 둔다 (발행 스크립트가 알아챌 수 있게 실패로 끝냄)
        log("스파크라인 데이터를 받지 못했습니다 — 기존 data/sparks.json 을 유지합니다.")
        return 1

    obj = {
        "updated": datetime.datetime.now(KST_TZ).isoformat(timespec="seconds"),
        "interval": INTERVAL,
        "sparks": sparks,
        "meta": meta,
    }
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    log(f"완료: 종목 {len(sparks)}개 → data/sparks.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
