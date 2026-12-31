#!/usr/bin/env python3
"""data/*.json 내용을 각 HTML 페이지의 내장 fallback 블록에 그대로 반영합니다.

페이지는 먼저 data/*.json 을 fetch 하고, 실패하면 파일 안의 fallback 을 씁니다.
JSON 만 고치고 이 스크립트를 돌리면 두 곳이 항상 같은 내용이 됩니다.

사용:
    python3 tools/sync_fallbacks.py
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

TARGETS = [
    ("data/briefing.json", "index.html", "FALLBACK_BRIEFING"),
    ("data/premarket.json", "premarket.html", "PREMARKET_DATA"),
    ("data/kr-theme.json", "kr-theme.html", "KR_THEME_DATA"),
    ("data/aftermarket.json", "aftermarket.html", "AFTER_DATA"),
    ("data/warning-calendar.json", "warning-calendar.html", "WARNING_DATA"),
    ("data/culture.json", "culture.html", "CULTURE_DATA"),
]

BLOCK = re.compile(r"/\*FALLBACK_START\*/.*?/\*FALLBACK_END\*/", re.S)


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def main():
    changed = []
    for data_rel, page_rel, var in TARGETS:
        data_path = ROOT / data_rel
        page_path = ROOT / page_rel
        if not data_path.exists() or not page_path.exists():
            print(f"건너뜀: {data_rel} 또는 {page_rel} 없음", file=sys.stderr)
            continue
        obj = json.loads(data_path.read_text(encoding="utf-8"))
        text = page_path.read_text(encoding="utf-8")
        block = "/*FALLBACK_START*/\n  var " + var + " = " + dumps(obj) + ";\n  /*FALLBACK_END*/"
        if not BLOCK.search(text):
            print(f"건너뜀: {page_rel} 에 fallback 마커 없음", file=sys.stderr)
            continue
        updated = BLOCK.sub(lambda m: block, text, count=1)
        if updated != text:
            page_path.write_text(updated, encoding="utf-8")
            changed.append(page_rel)

    if changed:
        print("동기화 완료: " + ", ".join(changed))
    else:
        print("변경 없음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
