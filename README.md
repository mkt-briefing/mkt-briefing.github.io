# skilee67.github.io

개인 브리핑 사이트입니다. 매일 아침 브리핑과 평일 저녁 프리마켓 정리가 자동으로 갱신됩니다.

- `/` — 오늘의 아침 브리핑 (날씨 · 미국 증시 · TV 재방송 · 검단 생활 소식)
- `/kr-theme.html` — 국내 테마 (전일 미국 1위 테마의 국내 관련주)
- `/nxt-theme.html` — NXT 강세 테마 (강세 테마 × 넥스트레이드 매매체결대상, 평일 10:30·15:00 갱신)
- `/laggard.html` — 장초반 후발주 포착 (주도 테마 안에서 아직 덜 오른 종목, 평일 09:20 갱신)
- `/premarket.html` — 미국 프리마켓 상승 테마 (평일 19:00 갱신)
- `/us-calendar.html` — 미국 증시 캘린더
- `/kr-calendar.html` — 한국 증시 캘린더
- `/policy-calendar.html` — 정상 · 정책 캘린더

## 갱신 방법

데이터는 `data/*.json` 에 있고, 페이지는 이 JSON 을 먼저 읽고 실패하면 파일 안의 fallback 을 씁니다.

```bash
# data/*.json 수정 후
bash tools/publish.sh "☀️ 아침 브리핑 2026-12-06"
```

`tools/publish.sh` 가 `tools/sync_fallbacks.py` 로 내장 fallback 을 맞추고, JSON 검사를 한 뒤 커밋·푸시합니다.

## 원칙

- 공개 저장소입니다. 이름·전화번호·주소·개인 메모 같은 개인정보는 넣지 않습니다.
- 공개된 정보(날씨, 시장 시세, 방송 편성, 공개 행사, 공식 일정)만 담습니다.
