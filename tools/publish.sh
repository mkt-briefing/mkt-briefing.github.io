#!/usr/bin/env bash
# 사이트 갱신 → 커밋 → 푸시 (아침 브리핑 / 프리마켓 자동 실행에서 사용)
#   사용: bash tools/publish.sh "☀️ 아침 브리핑 2026-12-06"
set -euo pipefail
cd "$(dirname "$0")/.."

MSG="${1:-chore: 브리핑 사이트 갱신}"

# 1) data/*.json → 각 페이지 내장 fallback 동기화
python3 tools/sync_fallbacks.py

# 2) JSON 유효성 검사 (깨진 파일을 올리지 않도록)
for f in data/*.json; do
  python3 -c "import json,sys; json.load(open(sys.argv[1],encoding='utf-8'))" "$f"
done

# 3) 커밋 & 푸시
git add -A
if git diff --cached --quiet; then
  echo "변경 내용이 없어 커밋하지 않습니다."
  exit 0
fi
git -c user.name="skilee67" -c user.email="skilee67@users.noreply.github.com" \
    commit -q -m "$MSG"
git push -q origin main
echo "푸시 완료: $MSG"
