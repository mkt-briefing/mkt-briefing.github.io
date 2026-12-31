#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""☕ 오늘의 교양 — 하루치(명화 1 · 클래식 1 · 상식 1)를 data/culture.json 에 추가하는 도구.

사용:
  python3 tools/culture_add.py --entry /workspace/.tmp_culture/entry-2027-01-02.json
  python3 tools/culture_add.py --entry entry.json --replace   # 같은 날짜 항목 교체
  python3 tools/culture_add.py --show                        # 오늘 호 요약만 보기

하는 일:
  1) entry 검증 — 날짜 · 명화(이미지 존재, 폭 ≥1,200px, 퍼블릭 도메인 표기) ·
     클래식(음원 존재, 15~25초, 자유 라이선스 표기, 유튜브 링크) · 상식(body·tip·summary)
  2) data/culture.json archive 맨 앞에 추가(최신이 앞) · today = 가장 최신 날짜 · updated = 지금 KST
  3) tools/sync_fallbacks.py 실행 → culture.html 내장 fallback(CULTURE_DATA) 동기화
"""
import argparse
import datetime
import json
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "culture.json"
KST = datetime.timezone(datetime.timedelta(hours=9))
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
YT_RE = re.compile(r"^https://www\.youtube\.com/watch\?v=[\w-]{11}")
FREE_LIC = ("퍼블릭 도메인", "public domain", "cc0", "cc by", "cc-by")


def err(problems, msg):
    problems.append(msg)


def validate(entry, root):
    p = []
    if not isinstance(entry, dict):
        return ["entry 가 JSON 객체가 아닙니다."]
    d = str(entry.get("date") or "")
    if not DATE_RE.match(d):
        err(p, f"date 형식 오류: {d!r} (YYYY-MM-DD)")
    art = entry.get("art") or {}
    cl = entry.get("classic") or {}
    kn = entry.get("knowledge") or {}
    for k, v in (("art", art), ("classic", cl), ("knowledge", kn)):
        if not isinstance(v, dict) or not v:
            err(p, f"{k} 항목이 비어 있습니다.")

    # ── 명화 ──
    if art:
        for k in ("title", "year", "artist_full", "image"):
            if not str(art.get(k) or "").strip():
                err(p, f"art.{k} 누락")
        pts = art.get("points") or []
        if not isinstance(pts, list) or len(pts) < 2:
            err(p, "art.points 는 2~3줄이어야 합니다.")
        img = str(art.get("image") or "")
        ip = root / img
        if not img or not ip.is_file():
            err(p, f"명화 이미지 파일 없음: {img!r} ({ip})")
        else:
            try:
                from PIL import Image
                with Image.open(ip) as im:
                    w, h = im.size
                if w < 1200:
                    err(p, f"명화 이미지 폭 {w}px < 1,200px")
                if w > 1600:
                    err(p, f"명화 이미지 폭 {w}px > 1,600px (표시용으로 줄이세요)")
                if not im.format or im.format.upper() not in ("JPEG", "JPG"):
                    err(p, f"명화 이미지가 JPEG 가 아닙니다: {im.format}")
            except Exception as e:
                err(p, f"명화 이미지 열기 실패: {e}")
        src = art.get("source") or {}
        blob = (str(src.get("license") or "") + " " + str(src.get("text") or "")).lower()
        if not any(x in blob for x in FREE_LIC):
            err(p, "art.source 에 퍼블릭 도메인 표기가 없습니다.")
        if not str(src.get("url") or "").startswith("https://"):
            err(p, "art.source.url (원본 링크) 누락")

    # ── 클래식 ──
    if cl:
        for k in ("title", "composer_full", "year", "era", "audio"):
            if not str(cl.get(k) or "").strip():
                err(p, f"classic.{k} 누락")
        lis = cl.get("listen") or []
        sto = cl.get("story") or []
        if not isinstance(lis, list) or len(lis) < 2:
            err(p, "classic.listen 은 2~3줄이어야 합니다.")
        if not isinstance(sto, list) or len(sto) < 1:
            err(p, "classic.story 가 비어 있습니다.")
        if not str(cl.get("summary") or "").strip():
            err(p, "classic.summary 누락")
        au = str(cl.get("audio") or "")
        ap = root / au
        if not au or not ap.is_file():
            err(p, f"클래식 음원 없음: {au!r}")
        else:
            if ap.stat().st_size < 20000:
                err(p, f"클래식 음원이 너무 작음({ap.stat().st_size:,}B): {au}")
            if not au.lower().endswith(".mp3"):
                err(p, f"클래식 음원은 .mp3 여야 합니다: {au}")
            ff = shutil.which("ffprobe")
            if ff:
                try:
                    r = subprocess.run(
                        [ff, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(ap)],
                        capture_output=True, text=True, timeout=30)
                    dur = float((r.stdout or "0").strip() or 0)
                    if not (15.0 <= dur <= 25.5):
                        err(p, f"클래식 음원 길이 {dur:.1f}초 (15~25초여야 함)")
                    if int(round(dur)) != int(cl.get("audio_sec") or 0):
                        err(p, f"classic.audio_sec({cl.get('audio_sec')}) != 실제 길이({round(dur)})")
                except Exception as e:
                    err(p, f"음원 길이 확인 실패: {e}")
        src = cl.get("source") or {}
        blob = (str(src.get("license") or "") + " " + str(src.get("text") or "")).lower()
        if not any(x in blob for x in FREE_LIC):
            err(p, "classic.source 에 라이선스 표기(퍼블릭 도메인·CC0·CC BY)가 없습니다.")
        if not str(src.get("url") or "").startswith("https://"):
            err(p, "classic.source.url (원음원 링크) 누락")
        yt = (cl.get("youtube") or {}).get("url") or ""
        if not YT_RE.match(yt):
            err(p, f"classic.youtube.url 형식 오류: {yt!r}")

    # ── 상식 ──
    if kn:
        if not str(kn.get("title") or "").strip():
            err(p, "knowledge.title 누락")
        if not isinstance(kn.get("body") or [], list) or len(kn.get("body") or []) < 2:
            err(p, "knowledge.body 는 2~3줄이어야 합니다.")
        if not str(kn.get("tip") or "").strip():
            err(p, "knowledge.tip 누락")
        if not str(kn.get("summary") or "").strip():
            err(p, "knowledge.summary 누락")
    return p


def show(data):
    today = data.get("today")
    arch = data.get("archive") or []
    print(f"data/culture.json — today={today} · 아카이브 {len(arch)}호 · updated={data.get('updated')}")
    for e in arch[:5]:
        a = e.get("art") or {}
        c = e.get("classic") or {}
        k = e.get("knowledge") or {}
        print(f"  {e.get('date')} ({e.get('issue')}호) · 🎨 {a.get('title')} / 🎻 {c.get('title')} / 🧠 {k.get('title')}")


def main():
    ap = argparse.ArgumentParser(description="☕ 오늘의 교양 — data/culture.json 에 하루치 추가")
    ap.add_argument("--entry", help="오늘 하루치 entry JSON 파일 경로 (date·art·classic·knowledge)")
    ap.add_argument("--data", default=str(DATA), help="culture.json 경로 (기본 data/culture.json)")
    ap.add_argument("--root", default=str(ROOT), help="이미지·음원 상대경로 기준 폴더 (기본 사이트 루트)")
    ap.add_argument("--replace", action="store_true", help="같은 날짜 항목이 있으면 교체")
    ap.add_argument("--no-sync", action="store_true", help="sync_fallbacks.py 실행 안 함")
    ap.add_argument("--show", action="store_true", help="현재 호 요약만 출력")
    args = ap.parse_args()

    dpath = pathlib.Path(args.data)
    root = pathlib.Path(args.root)
    try:
        data = json.loads(dpath.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"❌ {dpath} 읽기 실패: {e}", file=sys.stderr)
        return 1
    if not isinstance(data.get("archive"), list):
        data["archive"] = []

    if args.show:
        show(data)
        return 0
    if not args.entry:
        ap.error("--entry 또는 --show 가 필요합니다.")

    try:
        entry = json.loads(pathlib.Path(args.entry).read_text(encoding="utf-8"))
    except Exception as e:
        print(f"❌ entry 읽기 실패: {e}", file=sys.stderr)
        return 1

    problems = validate(entry, root)
    if problems:
        print("❌ 검증 실패 — data/culture.json 을 바꾸지 않았습니다:")
        for x in problems:
            print("  -", x)
        return 2

    arch = [e for e in data["archive"] if isinstance(e, dict)]
    same = [e for e in arch if str(e.get("date")) == str(entry["date"])]
    if same and not args.replace:
        print(f"❌ {entry['date']} 항목이 이미 있습니다. 교체하려면 --replace 를 붙이세요.", file=sys.stderr)
        return 2
    arch = [e for e in arch if str(e.get("date")) != str(entry["date"])]
    arch.append(entry)
    arch.sort(key=lambda e: str(e.get("date") or ""), reverse=True)   # 최신이 앞
    for i, e in enumerate(arch):                                       # 호수(issue): 오래된 것 1호
        e["issue"] = len(arch) - i
    data["archive"] = arch
    data["today"] = arch[0]["date"]
    now = datetime.datetime.now(KST)
    data["updated"] = now.strftime("%Y-%m-%d %H:%M KST")
    data.setdefault("schema", 1)
    data.setdefault("page", "culture.html")
    data.setdefault("title", "☕ 오늘의 교양")

    dpath.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"✅ {entry['date']} ({entry.get('issue') or len(arch)}호) 추가 · today={data['today']} · 아카이브 {len(arch)}호")

    if not args.no_sync and dpath.resolve() == DATA.resolve():
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_fallbacks.py")], cwd=str(ROOT),
                           capture_output=True, text=True)
        print("   sync_fallbacks:", (r.stdout or r.stderr).strip())
        if r.returncode != 0:
            print("❌ sync_fallbacks.py 실패", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
