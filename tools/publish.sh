#!/usr/bin/env bash
# 사이트 갱신 → 커밋 → 푸시 (아침 브리핑 / 프리마켓 / 지금 자동 실행에서 사용)
#   사용: bash tools/publish.sh "☀️ 아침 브리핑 2026-12-06"
set -euo pipefail
cd "$(dirname "$0")/.."

MSG="${1:-chore: 브리핑 사이트 갱신}"

# 1) 차트용 정적 시세(data/charts/*.json) 생성 — 네트워크가 막히면 기존 파일 그대로 두고 진행
if ! python3 tools/fetch_charts.py; then
  echo "⚠️  차트 시세 생성 실패 — 기존 data/charts 파일을 그대로 씁니다."
fi

# 2) 종목별 미니 추세선(스파크라인) — data/kr-theme.json 종목별 최근 종가 (국내 테마 페이지)
python3 tools/build_sparks.py

# 2-1) 🌱 선제 워치 원천(stock-reviews/preemptive-watch.json) → 홈페이지 data·미니앱 데이터·내장 fallback (2026-12-30)
if [ -f /workspace/tools/sync_preemptive_watch.py ]; then
  python3 /workspace/tools/sync_preemptive_watch.py
fi

# 3) data/*.json → 각 페이지 내장 fallback 동기화
python3 tools/sync_fallbacks.py

# 4) JSON 유효성 검사 (깨진 파일을 올리지 않도록)
for f in data/*.json; do
  python3 -c "import json,sys; json.load(open(sys.argv[1],encoding='utf-8'))" "$f"
done
if [ -f data/charts/index.json ]; then
  python3 -c "import json,sys; json.load(open(sys.argv[1],encoding='utf-8'))" data/charts/index.json
fi

# 4-1) 전 앱·페이지 통합 검증 게이트 (실패 시 푸시 차단)
if [ -f /workspace/tools/verify_all.py ]; then
  python3 /workspace/tools/verify_all.py --mode site
fi

# 5) 커밋 & 푸시
git add -A
if git diff --cached --quiet; then
  echo "변경 내용이 없어 커밋하지 않습니다."
  exit 0
fi
git -c user.name="mkt-briefing" -c user.email="mkt-briefing@users.noreply.github.com" \
    commit -q -m "$MSG"
git push -q origin main
echo "푸시 완료: $MSG"
