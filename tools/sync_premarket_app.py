#!/usr/bin/env python3
"""data/premarket.json 내용을 프리마켓 미니앱 페이지(premarket/index.html)의 PREMARKET_DATA 에 그대로 반영.

미니앱과 홈페이지가 같은 테마·종목·세션별 추이(trend)를 보여 주도록, JSON 한 곳만 고치고
이 스크립트를 돌려 미니앱 페이지를 맞춘다(홈페이지는 tools/publish.sh 의 sync_fallbacks.py 가 맞춘다).

사용:
    python3 tools/sync_premarket_app.py                 # 기본: ../../premarket/index.html
    python3 tools/sync_premarket_app.py --page /path/to/premarket/index.html
"""
import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from premarket_trend import dumps_pretty, _match_brace  # noqa: E402  (보기 좋은 JSON 형식 공유)

DEFAULT_DATA = ROOT / "data" / "premarket.json"
DEFAULT_PAGE = ROOT.parent / "premarket" / "index.html"
MARK = "const PREMARKET_DATA = "


def find_object_end(text, start):
    """start 위치의 '{' 부터 짝이 맞는 '}' 다음 위치를 돌려준다."""
    return _match_brace(text, start)


REAL_PRE_DV_SRC = ("cnbc_cta", "stockanalysis_epv")


def _backfill_us_dollar_vol(obj):
    """전일 정규장 거래대금(dollar_vol) 보강 + 실측 출처 없는 pre_dollar_vol(추정치) 제거 (2026-12-26).

    · dollar_vol = close_date(전일 정규장) 종가 × 거래량 — 장전 실측이 없을 때 가중 폴백용.
    · pre_dollar_vol 은 pre_dv_src 가 실측 출처(cnbc_cta·stockanalysis_epv)일 때만 남긴다.
      출처가 없는 값(예: 0.15%×정규장·하한 $220만 추정치)은 지운다(가중치로 쓰지 않는다).
    """
    import datetime as _dt
    import zoneinfo as _zi
    from concurrent.futures import ThreadPoolExecutor
    import requests as _req

    changed = False
    stocks = [s for t in (obj.get("themes") or []) for s in (t.get("stocks") or []) if isinstance(s, dict)]
    # 1) 실측 출처 없는 pre_dollar_vol(추정치) 제거
    for s in stocks:
        if s.get("pre_dollar_vol") and str(s.get("pre_dv_src") or "").strip().lower() not in REAL_PRE_DV_SRC:
            s["pre_dollar_vol"] = None       # 추정치 값 제거(키는 유지 — 실측 없음)
            for k in ("pre_vol", "pre_dv_at", "pre_dv_src"):
                s.pop(k, None)
            changed = True
    # 2) dollar_vol 없는 미국 종목 보강
    need = [s for s in stocks if s.get("ticker") and not s.get("dollar_vol")
            and re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", str(s.get("ticker")))]
    if not need:
        return changed
    ym = re.search(r"(20\d\d)", str(obj.get("asof") or ""))
    year = int(ym.group(1)) if ym else _dt.date.today().year
    ny = _zi.ZoneInfo("America/New_York")

    def _one(s):
        try:
            tk = str(s.get("ticker")).upper()
            r = _req.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{tk}?range=1mo&interval=1d",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            if r.status_code != 200:
                return None
            j = r.json()["chart"]["result"][0]
            ts = j.get("timestamp") or []
            q = (j.get("indicators") or {}).get("quote", [{}])[0]
            closes, vols = q.get("close") or [], q.get("volume") or []
            m = re.match(r"(\d{1,2})/(\d{1,2})", str(s.get("close_date") or ""))
            target = f"{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else None
            best = None
            for i, t in enumerate(ts):
                c = closes[i] if i < len(closes) else None
                v = vols[i] if i < len(vols) else None
                if not c or not v:
                    continue
                d = _dt.datetime.fromtimestamp(t, ny).strftime("%Y-%m-%d")
                if target and d > target:
                    continue
                if best is None or d >= best[0]:
                    best = (d, float(c) * float(v))
            if best:
                return s, int(round(best[1]))
        except Exception:
            return None
        return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_one, need):
            if res:
                res[0]["dollar_vol"] = res[1]
                changed = True
    return changed


def _backfill_us_pb_types(obj):
    """미국 종목 pullback:true 인데 pb_type 이 비면 야후 일봉 5일선·20일선 위치로 '5'/'20' 을 채운다(2026-12-24)."""
    import datetime as _dt
    import zoneinfo as _zi
    from concurrent.futures import ThreadPoolExecutor
    import requests as _req

    need = [s for t in (obj.get("themes") or []) for s in (t.get("stocks") or [])
            if s.get("pullback") and not s.get("pb_type") and s.get("ticker") and s.get("price")]
    if not need:
        return False
    ym = re.search(r"(20\d\d)", str(obj.get("asof") or ""))
    year = int(ym.group(1)) if ym else _dt.date.today().year
    ny = _zi.ZoneInfo("America/New_York")

    def _one(s):
        try:
            tk = str(s.get("ticker"))
            r = _req.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{tk}?interval=1d&range=3mo",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            if r.status_code != 200:
                return None
            j = r.json()["chart"]["result"][0]
            ts = j["timestamp"]
            q = j["indicators"]["quote"][0]
            rows = []
            for t, c in zip(ts, q.get("close") or []):
                if c is not None:
                    rows.append((_dt.datetime.fromtimestamp(t, ny).strftime("%Y-%m-%d"), float(c)))
            m = re.match(r"(\d{1,2})/(\d{1,2})", str(s.get("close_date") or ""))
            if not m:
                return None
            cutoff = f"{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
            price = float(str(s.get("price")).replace("$", "").replace(",", ""))
            # data price = 직전 정규장(close_date) 종가 기준. Yahoo에 그 날 봉이 비면 직전 봉들 + price 로 잇는다.
            closes = [c for d, c in rows if d < cutoff] + [price]
            if len(closes) < 20:
                return None
            ma5 = sum(closes[-5:]) / 5.0
            ma20 = sum(closes[-20:]) / 20.0
            above5 = price >= ma5
            above20 = price >= ma20
            d5 = abs(price - ma5) / ma5 if ma5 else 9e9
            d20 = abs(price - ma20) / ma20 if ma20 else 9e9
            if above5 and above20:
                pb = "5" if d5 <= d20 else "20"
            elif above20:
                pb = "20"
            elif above5:
                pb = "5"
            else:
                pb = "5" if d5 <= d20 else "20"
            return s, pb
        except Exception:
            return None

    changed = False
    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_one, need):
            if not res:
                continue
            s, pb = res
            s["pb_type"] = pb
            s["reason"] = re.sub(r",\s*눌림\)", f", {int(pb)}일 눌림)", s.get("reason") or "")
            changed = True
    return changed


def _backfill_kr_pb_types(obj):
    """국내 관련주(kr_cards)에 pb_type 이 없으면 네이버 일봉·거래량으로 5일/20일 눌림을 판별해 채운다(2026-12-24)."""
    from concurrent.futures import ThreadPoolExecutor
    import requests as _req

    cards = [c for t in (obj.get("themes") or []) for c in (t.get("kr_cards") or []) if "pb_type" not in c]
    if not cards:
        return False

    def _rows(code):
        try:
            r = _req.get(f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count=60&requestType=0",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
            out = []
            for mm in re.finditer(r'data="([^"]+)"', r.text):
                p = mm.group(1).split("|")
                if len(p) >= 6 and p[4]:
                    out.append((float(p[4]), float(p[5] or 0)))
            return code, out
        except Exception:
            return code, []

    with ThreadPoolExecutor(max_workers=12) as ex:
        rmap = dict(ex.map(_rows, [c["code"] for c in cards]))
    for c in cards:
        rows = rmap.get(c["code"]) or []
        pb = ""
        if len(rows) >= 20:
            closes = [x[0] for x in rows]
            vols = [x[1] for x in rows]
            last = closes[-1]
            ma5 = sum(closes[-5:]) / 5.0
            ma20 = sum(closes[-20:]) / 20.0
            v20 = sum(vols[-20:]) / 20.0
            vl = vols[-1]
            if v20 > 0 and vl < v20 * 0.95 and last >= ma5 * 0.99 and last >= ma20 * 0.99 and last <= ma5 * 1.035:
                pb = "5" if abs(last - ma5) / ma5 <= abs(last - ma20) / ma20 else "20"
        c["pb_type"] = pb
    return True


KRBA_DATA = ROOT.parent / ".mini-apps" / "fa4c7f93-f73f-4093-8888-0b43e954175d"
THEME_NAME_ALIAS = {"🪙 금·은·구리 · 전략원자재": "🪙 구리 · 금은 · 전략원자재"}


def _normalize_theme_names(obj):
    """RADAR_THEMES 20개 테마명과 어긋난 표기(글자 순서 등)를 정본 이름으로 맞춘다(2026-12-25)."""
    changed = False
    for t in obj.get("themes") or []:
        nm = str(t.get("name") or "")
        if nm in THEME_NAME_ALIAS:
            t["name"] = THEME_NAME_ALIAS[nm]
            changed = True
    return changed


def _backfill_kr_badges(obj):
    """국내 관련주(kr_cards)·국내 선취매 픽(insight_picks)에 NXT·🔥 끼 배지를 공통 모듈 기준으로 채운다(2026-12-25).

    · nxt/nok/nwhy = 넥스트레이드 매매체결대상 목록(tools/kr_badges.py, 다른 앱과 같은 기준)
    · kki/surge20/limit_up = 최근 6개월(+120거래일) 네이버 일봉 +20%↑ 2회 또는 상한가 +29%↑ 1회
    """
    try:
        sys.path.insert(0, str(ROOT.parent / "tools"))
        import kr_badges
        dd = str(KRBA_DATA) if KRBA_DATA.exists() else str(ROOT.parent / "premarket")
        cards = [c for t in (obj.get("themes") or []) for c in (t.get("kr_cards") or [])]
        picks = [x for x in (obj.get("insight_picks") or []) if isinstance(x, dict)]
        codes = [c.get("code") for c in cards if isinstance(c, dict)] + [x.get("code") for x in picks]
        nxt = kr_badges.fetch_nxt(dd)
        nxt_stocks = nxt.get("stocks") or {}
        km = kr_badges.kki_map(codes, dd)
        for row in cards + picks:
            if isinstance(row, dict):
                kr_badges.apply_nxt(row, nxt_stocks)
                kr_badges.apply_kki(row, km)
                kr_badges.apply_crown(row)  # 👑 국내 테마 핵심 대장주(KR_CROWN_LEADERS)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"kr_badges(NXT·끼) 보강 실패(무시): {e}", file=sys.stderr)
        return False


def build_insight_scorecard(obj=None):
    """최근 프리마켓 적중률 배지 — stock-reviews/premarket-snapshots/*.json 의 outcome 을 읽어 집계(2026-12-24 추가).

    · outcome.hit 이 bool 이면 1/1 또는 0/1, 문자열이면 앞의 'n/m'(테마 방향 적중)과 '1순위 … k/j'를 읽는다.
    · outcome 이 null 인 오늘(진행 중) 스냅샷은 아직 채점 전이라 건너뛴다.
    """
    import datetime as _dt
    import glob as _glob
    import re as _re

    snaps = sorted(_glob.glob(str(ROOT.parent / "stock-reviews" / "premarket-snapshots" / "*.json")))
    records = []
    for f in snaps:
        try:
            d = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        date = str(d.get("date") or pathlib.Path(f).stem)[:10]
        o = d.get("outcome")
        if not isinstance(o, dict) or not o:
            continue
        hit = o.get("hit")
        hit_bool, theme_hit, top1_hit = None, None, None
        if isinstance(hit, bool):
            hit_bool = hit
        elif isinstance(hit, str) and hit.strip():
            m = _re.search(r"(\d+(?:\.\d+)?)\s*/\s*(\d+)", hit)
            if m:
                theme_hit = f"{m.group(1)}/{m.group(2)}"
                try:
                    hit_bool = float(m.group(1)) >= float(m.group(2)) / 2.0
                except Exception:
                    pass
            m2 = _re.search(r"1순위.*?(\d+(?:\.\d+)?)\s*/\s*(\d+)", hit)
            if m2:
                top1_hit = f"{m2.group(1)}/{m2.group(2)}"
        elif isinstance(o.get("us_regular_pct"), dict) and o["us_regular_pct"]:
            vals = [v for v in o["us_regular_pct"].values() if isinstance(v, (int, float))]
            if vals:
                theme_hit = f"{sum(1 for v in vals if v > 0)}/{len(vals)}"
                hit_bool = sum(1 for v in vals if v > 0) >= len(vals) / 2.0
        if hit_bool is None and theme_hit is None:
            continue
        records.append({"date": date, "hit": hit_bool, "theme_hit": theme_hit, "top1_hit": top1_hit,
                        "checked_at": o.get("checked_at")})
    if not records:
        return None

    def _num(r):
        if r.get("theme_hit") and "/" in r["theme_hit"]:
            try:
                a, b = r["theme_hit"].split("/", 1)
                return float(a), float(b)
            except Exception:
                pass
        return (1.0 if r.get("hit") else 0.0), 1.0

    tot_a = sum(_num(r)[0] for r in records)
    tot_b = sum(_num(r)[1] for r in records)
    hit_days = sum(1 for r in records if r.get("hit"))
    latest = records[-1]
    md = latest["date"][5:].replace("-", "/")
    parts = [f"최근 {len(records)}거래일 적중 {hit_days}일"]
    if latest.get("theme_hit"):
        parts.append(f"{md} 방향 {latest['theme_hit']}" + (f"(1순위 {latest['top1_hit']})" if latest.get("top1_hit") else ""))
    if tot_b > 0:
        parts.append(f"누적 방향 {tot_a:g}/{tot_b:g}({tot_a / tot_b * 100:.0f}%)")
    asof = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9))).date().isoformat()
    return {
        "asof": asof,
        "scored_days": len(records),
        "hit_days": hit_days,
        "theme_hit_sum": f"{tot_a:g}/{tot_b:g}",
        "latest_date": latest["date"],
        "records": records,
        "label": "📊 " + " · ".join(parts),
    }


def main():
    ap = argparse.ArgumentParser(description="프리마켓 JSON → 미니앱 페이지 PREMARKET_DATA 동기화")
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--page", default=str(DEFAULT_PAGE))
    args = ap.parse_args()

    data_path = pathlib.Path(args.data)
    page_path = pathlib.Path(args.page)
    if not data_path.exists():
        print(f"데이터 파일이 없습니다: {data_path}", file=sys.stderr)
        return 1
    if not page_path.exists():
        print(f"미니앱 페이지가 없습니다: {page_path}", file=sys.stderr)
        return 1

    obj = json.loads(data_path.read_text(encoding="utf-8"))
    # 국내 선취매 픽 카드(insight_picks) — 날짜가 asof 와 다른 전날 픽이 남지 않게 비운다(2026-12-24)
    try:
        m_asof = re.search(r"(20\d\d-\d\d-\d\d)", str(obj.get("asof") or ""))
        pd = str(obj.get("insight_picks_date") or "")
        if obj.get("insight_picks") and pd and m_asof and pd != m_asof.group(1):
            print(f"insight_picks 비움: 날짜 불일치(picks {pd} != asof {m_asof.group(1)})", file=sys.stderr)
            obj["insight_picks"] = []
            data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"insight_picks 날짜 점검 실패(무시): {e}", file=sys.stderr)
    # 시장경보 배지 — warning/data/base.json 의 활성 경보를 data/premarket.json 과 페이지에 함께 싣는다(2026-12-20).
    try:
        sys.path.insert(0, str(ROOT.parent / "premarket"))
        from warnmap import active_warnings
        w = active_warnings()
        # 페이지 분량을 아끼려고 이 프리마켓 자료의 국내 관련주(이름(코드))에 해당하는 경보만 싣는다.
        # (실시간 api/live 응답에는 활성 경보 전체가 실려 새로 추가된 관련주도 바로 배지가 붙는다.)
        ref = set(re.findall(r"\(([0-9A-Z]{6})\)", json.dumps(obj.get("themes") or [], ensure_ascii=False)))
        w["items"] = {k: v for k, v in (w.get("items") or {}).items() if k in ref}
        w["count"] = len(w["items"])
        obj["warnings"] = w
        data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"warnings 동기화 실패(기존 값 유지): {e}", file=sys.stderr)
    # 최근 적중률 성적표 (stock-reviews/premarket-snapshots/*.json outcome 집계, 2026-12-24)
    try:
        sc = build_insight_scorecard(obj)
        if sc:
            obj["insight_scorecard"] = sc
            data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"적중률 성적표: {sc.get('label')}")
    except Exception as e:  # noqa: BLE001
        print(f"적중률 성적표 계산 실패(무시): {e}", file=sys.stderr)
    # 테마명 정본 통일 + 국내 관련주·선취매 픽 NXT·🔥 끼 배지(공통 모듈 단일 기준, 2026-12-25).
    try:
        changed_badge = False
        if _normalize_theme_names(obj):
            changed_badge = True
        if _backfill_kr_badges(obj):
            changed_badge = True
        if changed_badge:
            data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"테마명·배지 동기화 실패(무시): {e}", file=sys.stderr)
    # 눌림 5일/20일 구분(pb_type) 자동 보강 — 미국 pullback 종목 + 국내 kr_cards(2026-12-24).
    try:
        changed_dv = _backfill_us_dollar_vol(obj)
        if changed_dv:
            data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"dollar_vol 보강 실패(무시): {e}", file=sys.stderr)
    try:
        changed_pb = _backfill_us_pb_types(obj)
        changed_pb = _backfill_kr_pb_types(obj) or changed_pb
        if changed_pb:
            data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"pb_type 보강 실패(무시): {e}", file=sys.stderr)
    # 국내 관련주 카드(kr_cards)가 없는 테마가 있으면 네이버 시세·20일 스파크라인을 자동 보강한다(2026-12-23).
    try:
        need = [t for t in (obj.get("themes") or []) if t.get("kr") and not t.get("kr_cards")]
        if need:
            from concurrent.futures import ThreadPoolExecutor
            import requests as _req
            def _fetch_kr(cd):
                try:
                    rb = _req.get(f"https://m.stock.naver.com/api/stock/{cd}/basic", headers={"User-Agent": "Mozilla/5.0"}, timeout=5)
                    if rb.status_code != 200:
                        return None
                    b = rb.json()
                    cp = b.get("closePrice") or "0"
                    pn = int(str(cp).replace(",", "")) if str(cp).replace(",", "").isdigit() else 0
                    pct = float(b.get("fluctuationsRatio") or 0.0)
                    ex_code = str((b.get("stockExchangeType") or {}).get("code") or b.get("market") or "").upper()
                    mkt = "코스피" if ex_code in ("KS", "KOSPI") or "KOSPI" in ex_code else "코스닥"
                    sp = []
                    rf = _req.get(f"https://fchart.stock.naver.com/sise.nhn?symbol={cd}&timeframe=day&count=20&requestType=0", headers={"User-Agent": "Mozilla/5.0"}, timeout=5)
                    if rf.status_code == 200:
                        for m in re.finditer(r'data="([^"]+)"', rf.text):
                            ps = m.group(1).split("|")
                            if len(ps) >= 5 and ps[4]:
                                sp.append(float(ps[4]))
                    return {"code": cd, "name": b.get("stockName") or "", "price": f"{pn:,}원" if pn else str(cp), "pct": round(pct, 2), "pct_str": f"{'+' if pct > 0 else ''}{pct:.2f}%", "market": mkt, "spark": sp[-20:]}
                except Exception:
                    return None
            meta_map, codes = {}, set()
            for t in need:
                lst, seen = [], set()
                for ln in (t.get("kr") if isinstance(t.get("kr"), list) else [t.get("kr")]):
                    txt = ln.get("name", "") if isinstance(ln, dict) else str(ln)
                    left, reason = (txt.split("—", 1)[0], txt.split("—", 1)[1].strip()) if "—" in txt else (txt, "테마 관련주")
                    for m in re.finditer(r"([가-힣A-Za-z0-9&]+)\(([0-9A-Za-z]{6})\)", left):
                        nm, cd = m.group(1).strip(), m.group(2).strip().upper()
                        if cd not in seen:
                            seen.add(cd); codes.add(cd); lst.append((cd, nm, reason))
                meta_map[t.get("id") or id(t)] = lst
            with ThreadPoolExecutor(max_workers=10) as ex:
                qmap = {c: f.result() for c, f in {c: ex.submit(_fetch_kr, c) for c in codes}.items()}
            for t in need:
                cards = []
                for cd, nm, reason in meta_map.get(t.get("id") or id(t), []):
                    q = qmap.get(cd) or {}
                    cards.append({"code": cd, "name": q.get("name") or nm, "price": q.get("price") or "-", "pct": q.get("pct") or 0.0, "pct_str": q.get("pct_str") or "0.00%", "market": q.get("market") or "", "reason": reason, "spark": q.get("spark") or []})
                cards.sort(key=lambda x: x["pct"], reverse=True)
                t["kr_cards"] = cards
            data_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        print(f"kr_cards 동기화 실패(무시): {e}", file=sys.stderr)
    text = page_path.read_text(encoding="utf-8")
    i = text.find(MARK)
    if i < 0:
        print(f"{page_path.name} 에 '{MARK.strip()}' 가 없습니다", file=sys.stderr)
        return 1
    obj_start = text.find("{", i + len(MARK))
    if obj_start < 0:
        print("PREMARKET_DATA 객체 시작을 찾지 못했습니다", file=sys.stderr)
        return 1
    obj_end = find_object_end(text, obj_start)

    new_obj = dumps_pretty(obj).rstrip("\n")
    # 페이지 안에서는 두 칸 들여쓰기 그대로: 첫 줄은 MARK 뒤에 붙고 나머지는 그대로 이어진다.
    updated = text[:obj_start] + new_obj + text[obj_end:]

    # COUPLING_DATA 동기화 (있을 때만)
    c_data = ROOT / "data" / "coupling.json"
    c_mark = "const COUPLING_DATA = "
    ci = updated.find(c_mark)
    if ci >= 0 and c_data.exists():
        cs = updated.find("{", ci + len(c_mark))
        if cs >= 0:
            ce = find_object_end(updated, cs)
            c_obj = dumps_pretty(json.loads(c_data.read_text(encoding="utf-8"))).rstrip("\n")
            updated = updated[:cs] + c_obj + updated[ce:]

    if updated == text:
        print("변경 없음")
        return 0
    page_path.write_text(updated, encoding="utf-8")
    themes = len(obj.get("themes") or [])
    stocks = sum(len(t.get("stocks") or []) for t in obj.get("themes") or [])
    print(f"동기화 완료: {page_path} (테마 {themes} · 종목 {stocks})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
