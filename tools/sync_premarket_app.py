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
