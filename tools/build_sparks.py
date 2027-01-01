#!/usr/bin/env python3
"""data/kr-theme.json 의 각 종목에 최근 종가 배열(spark)을 채웁니다.

행마다 그리는 미니 추세선(스파크라인)용으로, 최근 25거래일 일봉 종가만 담습니다.
차트 캐시(data/charts/{SYMBOL}_1d.json)가 있으면 그것을 쓰고, 없으면 야후에서 받습니다.

사용:
    python3 tools/build_sparks.py [json 경로 ...]   # 기본: data/kr-theme.json
"""

import datetime
import json
import os
import re
import sys

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHARTS = os.path.join(ROOT, "data", "charts")
DAYS = 25
SPARK_POINTS = 13  # 저장은 13점(첫·끝 점 유지) — 64KB 여유 확보(2027-01-01)
KST = datetime.timezone(datetime.timedelta(hours=9))


def downsample(arr, m=SPARK_POINTS):
    """최근 종가 배열을 m점으로 줄인다 — 첫 점·끝 점은 정확히 유지, 정수 종가는 int 로(2027-01-01)."""
    if not isinstance(arr, list):
        return arr
    if len(arr) > m:
        n = len(arr)
        arr = [arr[round(i * (n - 1) / (m - 1))] for i in range(m)]
    out = []
    for v in arr:
        try:
            f = float(v)
            out.append(int(f) if f.is_integer() else f)
        except Exception:
            out.append(v)
    return out
UA = {"User-Agent": "Mozilla/5.0 (compatible; mkt-briefing.github.io spark builder)"}


def safe_key(sym):
    return re.sub(r"[^A-Za-z0-9._-]", "_", sym).strip("_") or "X"


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def closes_from_cache(sym, cutoff=None):
    path = os.path.join(CHARTS, f"{safe_key(sym)}_1d.json")
    d = load(path) or {}
    cs = [c.get("c") for c in d.get("candles") or [] if c.get("c") and (not cutoff or str(c.get("d", "")) <= cutoff)]
    return cs[-DAYS:] if len(cs) >= 5 else None


def closes_from_yahoo(sym, cutoff=None):
    try:
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
            params={"range": "3mo", "interval": "1d"},
            headers=UA,
            timeout=10,
        )
        res = (r.json().get("chart") or {}).get("result") or []
        if not res:
            return None
        ts = res[0].get("timestamp") or []
        q = (res[0].get("indicators") or {}).get("quote", [{}])[0]
        closes = q.get("close") or []
        rows = []
        for i, c in enumerate(closes):
            if not c:
                continue
            # 한국시간 날짜로 바꿔 기준일(kr_date)까지만 쓴다 — 장중에 발행해도 오늘 미완성 봉을 넣지 않는다
            day = datetime.datetime.fromtimestamp(ts[i], tz=KST).strftime("%Y-%m-%d") if i < len(ts) else ""
            if cutoff and day > cutoff:
                continue
            rows.append(round(c, 2))
        return rows[-DAYS:] if len(rows) >= 5 else None
    except Exception:
        return None


def main(paths):
    if not paths:
        paths = [os.path.join(ROOT, "data", "kr-theme.json")]
    total_fill = 0
    for path in paths:
        data = load(path)
        if not data:
            print(f"건너뜀: {path} 읽기 실패")
            continue
        # 기준일이 적혀 있으면 그날까지만 쓴다 (장중 발행 시 오늘 미완성 봉 제외)
        cutoff = str(data.get("kr_date") or "").strip() or None
        if cutoff and "/" in cutoff and "-" not in cutoff:
            # "12/24" → "2026-12-24" (연도는 date 필드 또는 올해)
            _y = str(data.get("date") or "").split("-")[0] or str(datetime.datetime.now(KST).year)
            _m, _d = cutoff.split("/")[:2]
            cutoff = f"{_y}-{int(_m):02d}-{int(_d):02d}"
        rows = list(data.get("stocks") or [])
        for th in data.get("themes") or []:
            rows += [x for x in (th.get("stocks") or []) if isinstance(x, dict)]
        filled = 0
        for st in rows:
            sym = (st.get("symbol") or "").strip()
            if not sym:
                code = (st.get("code") or "").strip()
                if re.fullmatch(r"\d{6}", code):
                    kospi = str(st.get("market") or "") == "코스피"
                    sym = code + (".KS" if kospi else ".KQ")
                else:
                    continue
            cs = closes_from_cache(sym, cutoff)
            if not cs:
                alt = sym[:-3] + (".KQ" if sym.endswith(".KS") else ".KS")
                cs = closes_from_cache(alt, cutoff)
            if not cs:
                cs = closes_from_yahoo(sym, cutoff)
            if cs:
                st["spark"] = downsample(cs)
                filled += 1
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        total_fill += filled
        print(f"스파크 {filled}/{len(rows)}종목 · {path}")
    return 0 if total_fill else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
