#!/usr/bin/env python3
"""📈 프리마켓 세션별 등락 추이(trend) 채우기.

각 종목에 trend = {"after":…, "1500":…, "1830":…, "1930":…} 를 붙인다.
값은 모두 **직전 미국 정규장 종가 대비 등락률(%)** 이고, 형식은 {"pct": 1.25, "str": "+1.25%"}
(그 시각 기록이 없으면 null → 화면에는 "-").

사용 예:
    python3 tools/premarket_trend.py --slot after          # 애프터장 종가 % 를 야후에서 계산해 채움
    python3 tools/premarket_trend.py --slot 1500           # 지금 JSON의 pct(야간장 등락률)를 1500에 기록
    python3 tools/premarket_trend.py --slot 1830           # 지금 JSON의 pct(18:30 시세)를 1830에 기록
    python3 tools/premarket_trend.py --slot 1930           # 지금 JSON의 pct(19:30 시세)를 1930에 기록
    python3 tools/premarket_trend.py --show                # 지금 추이를 표로 확인

규칙:
  · 한 번 적은 칸은 지우지 않는다(15:00 이 하루의 첫 기록이므로 그때 1830·1930 만 비운다).
  · 1500·1830·1930 은 JSON에 이미 적혀 있는 pct(= 그 시각에 조사한 등락률)를 그대로 옮겨 적는다.
  · after 는 야후 15분봉(range=5d, includePrePost)에서 '직전에 끝난 정규장'의 마지막 정규장 봉과
    그 뒤 애프터마켓(16:00~20:00 ET) 마지막 봉을 비교해 계산한다. 미국 티커가 아니면 null.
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

SLOTS = ("after", "1500", "1830", "1930")
LABELS = {"after": "애프터", "1500": "15시", "1830": "18:30", "1930": "19:30"}

SYMBOL_MAP = {"SKHY": "000660.KS"}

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


def yahoo_bars(sym, timeout=12):
    import requests
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{sym}?range=5d&interval=15m&includePrePost=true"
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


def apply_slot(data, slot):
    n = 0
    for s in stocks_of(data):
        tr = s.get("trend")
        if not isinstance(tr, dict):
            tr = {}
            s["trend"] = tr
        for k in SLOTS:
            tr.setdefault(k, None)
        v = num(s.get("pct"))
        if v is None:
            continue
        tr[slot] = cell(v)
        if slot == "1500":          # 하루의 첫 기록 — 이전 날 애프터·프리장 값은 비운다
            tr["1830"] = None
            tr["1930"] = None
        n += 1
    return n


def table(data):
    rows = []
    for s in stocks_of(data):
        tr = trend_of(s)
        cells = []
        for k in SLOTS:
            v = num(tr.get(k)) if tr.get(k) is not None else None
            cells.append("-" if v is None else f"{v:+.2f}%")
        rows.append(f"{str(s.get('ticker') or s.get('name') or ''):>9}  {cells[0]:>8}  {cells[1]:>8}  "
                    f"{cells[2]:>8}  {cells[3]:>8}   {s.get('name') or ''}")
    head = f"{'티커':>9}  {'애프터':>8}  {'15시':>8}  {'18:30':>8}  {'19:30':>8}   종목"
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
                    help="기록할 칸 (after / 1500 / 1830 / 1930)")
    ap.add_argument("--file", default=str(DEFAULT_FILE))
    ap.add_argument("--show", action="store_true", help="지금 추이만 표로 보여 주고 끝낸다")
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

    if args.slot == "none":
        ap.print_help()
        return 1

    if args.slot == "after":
        ref = (datetime.date.fromisoformat(args.ref_date) if args.ref_date else None)
        n = fill_after(data, ref_date=ref)
        print(f"애프터장 종가 등락률 {n}건 기록")
    else:
        session = datetime.datetime.now(KST).strftime("%Y-%m-%d")
        back = restore_same_day(data, session)
        if back:
            print(f"같은 날 기록 {back}칸 되살림")
        if not args.no_after:
            ref = (datetime.date.fromisoformat(args.ref_date) if args.ref_date else None)
            fill_after(data, only_missing=True, ref_date=ref)
        n = apply_slot(data, args.slot)
        cleared = " (1830·1930 비움)" if args.slot == "1500" else ""
        print(f"{LABELS[args.slot]} 등락률 {n}건 기록{cleared}")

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
