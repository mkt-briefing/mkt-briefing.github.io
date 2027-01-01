# ☕ 오늘의 교양 — 자료 형식과 새 호 올리기

- 페이지: `/culture.html` · 데이터: `/data/culture.json` · 첨부: `/culture/`
- 매일 아침 **명화 1점 · 클래식 1곡 · 상식 1개**를 `archive` 맨 앞에 쌓는다. (`today` = 가장 최신 날짜)
- 페이지는 `data/culture.json` 을 먼저 읽고, 실패하면 `culture.html` 안의 `CULTURE_DATA` fallback 을 쓴다.
  → JSON 을 고친 뒤에는 반드시 `python3 tools/sync_fallbacks.py` (또는 `tools/culture_add.py`) 로 fallback 도 같이 맞춘다.

## 저작권 · 개인정보 원칙 (공개 저장소)

- **명화**: 화가 사후 70년이 지난 **퍼블릭 도메인(PD)** 원작만. (피카소·달리·워홀·마그리트 등 저작권 생존 작가는 사진 없이 설명만)
- **클래식**: 곡은 오래됐어도 **연주 녹음**에 권리가 남을 수 있으므로 **퍼블릭 도메인 · CC0 · CC BY** 녹음만.
- 사진·음원 아래에 **출처 · 라이선스 한 줄**을 반드시 단다.
- 개인정보(이름·전화·주소·개인 메모·미니앱 링크)는 0건. 공개 문화 자료만.

## 파일 규칙

| 항목 | 규칙 |
|---|---|
| 명화 이미지 | `culture/art-YYYY-MM-DD.jpg` — JPEG, 폭 **1,200~1,600px** (위키미디어 공용 표준 썸네일 1280px 권장) |
| 클래식 음원 | `culture/classic-YYYY-MM-DD.mp3` — **15~25초** 하이라이트, 112kbps 내외 스테레오 |
| 유튜브 링크 | `https://www.youtube.com/watch?v=XXXXXXXXXXX` — 공식 오케스트라·방송 채널 전곡 영상 |

## data/culture.json 스키마

```jsonc
{
  "schema": 1,
  "page": "culture.html",
  "title": "☕ 오늘의 교양",
  "updated": "2027-01-01 07:45 KST",   // 자료 갱신 시각 (KST)
  "today": "2027-01-01",              // 현재 올라가 있는 호의 date
  "archive": [                        // 최신 호가 [0]. 오래된 호가 뒤로
    {
      "date": "2027-01-01",
      "issue": 1,                      // 1호부터 1씩 증가
      "art": {
        "emoji": "🎨",
        "artist": "클로드 모네",
        "artist_full": "클로드 모네 (Claude Monet, 1840~1926)",
        "title": "인상, 해돋이",
        "title_en": "Impression, soleil levant",
        "year": "1872",
        "medium": "캔버스에 유채 · 48 × 63 cm",
        "museum": "파리 마르모탕 모네 미술관 (Musée Marmottan Monet)",
        "image": "culture/art-2027-01-01.jpg",
        "image_alt": "그림 설명(대체 텍스트)",
        "image_w": 1280, "image_h": 993,
        "points_title": "왜 유명한지 · 볼 때 포인트",
        "points": ["…", "…", "…"],       // 2~3줄. **굵게** 가능
        "source": {
          "text": "출처 · 라이선스: 퍼블릭 도메인 · 위키미디어 공용",
          "detail": "Wikimedia Commons · File:… (원본 5773×4478, 표시용 1280×993)",
          "url": "https://commons.wikimedia.org/wiki/File:…",
          "license": "퍼블릭 도메인 (Public Domain) — 화가 사후 70년 경과"
        }
      },
      "classic": {
        "emoji": "🎻",
        "title": "교향곡 5번 다단조 Op. 67 — 1악장 '알레그로 콘 브리오' (Allegro con brio)",  // " — " 앞은 제목, 뒤는 부제
        "title_short": "교향곡 5번 '운명'",
        "composer": "루트비히 판 베토벤",
        "composer_full": "루트비히 판 베토벤 (Ludwig van Beethoven, 1770~1827)",
        "year": "1808", "era": "고전파",
        "audio": "culture/classic-2027-01-01.mp3",
        "audio_sec": 22,               // 실제 mp3 길이(초)와 맞출 것
        "audio_range": "0:00~0:22",
        "audio_note": "풀다 교향악단 · 지휘 지몬 신들러 (위키미디어 공용 퍼블릭 도메인)",
        "listen_title": "👂 들을 때 포인트",
        "listen": ["…", "…", "…"],      // 2~3줄
        "story_title": "💡 뒷이야기",
        "story": ["…", "…"],            // 1~2줄
        "summary_title": "📌 한 줄 요약",
        "summary": "…",
        "buttons": { "play": "하이라이트 바로 재생", "youtube": "유튜브에서 전곡 듣기" },
        "youtube": {
          "url": "https://www.youtube.com/watch?v=XXXXXXXXXXX",
          "title": "영상 제목 (채널 확인)",
          "channel": "hr-Sinfonieorchester – Frankfurt Radio Symphony 공식 채널",
          "note": "지휘 … · 2016년 … 실황 (38:27 전곡)"
        },
        "source": {
          "text": "연주: … · 지휘 … · 0:00~0:22 발췌",
          "detail": "Wikimedia Commons · 파일명.ogg",
          "url": "https://commons.wikimedia.org/wiki/File:…ogg",
          "license": "퍼블릭 도메인 (Public Domain) · 위키미디어 공용"
        }
      },
      "knowledge": {
        "emoji": "🧠",
        "field": "역사 · 언어",
        "title": "1월은 왜 '야누스'의 이름을 쓸까?",
        "body": ["…", "…", "…"],        // 2~3줄. **굵게** 가능
        "tip_title": "💡 알면 유익한 포인트",
        "tip": "…",
        "summary_title": "📌 한 줄 요약",
        "summary": "…",
        "sources": [ { "label": "Wikipedia · Janus", "url": "https://en.wikipedia.org/wiki/Janus" } ]
      }
    }
  ]
}
```

## 보관 규칙 — 최근 7일치 보관 (2027-01-02 적용)

- `archive` 는 **최신 7일치만** 보관한다. 8일째부터는 가장 오래된 호의 JSON 항목과 그 호의 `culture/art-YYYY-MM-DD.jpg` · `culture/classic-YYYY-MM-DD.mp3` 파일을 `tools/culture_add.py` 가 자동 삭제한다(기본 `--keep-days 7`).
- 보관 일수를 바꾸려면 `--keep-days` 숫자만 바꾼다(예: `14` · `30`일, `0` 이하면 무제한 보관 — 정리·삭제 안 함).
- `README.md` 등 이름 패턴 밖 파일과 남은 호가 참조하는 자산은 절대 건드리지 않으며, 삭제·유지 건수를 실행 로그로 출력한다.
- 호수(`issue`)는 남은 `archive` 기준으로 오래된 것 1호부터 다시 매긴다.

## 새 호 추가 (07:15 아침 브리핑 뒤)

1. 위키미디어 공용에서 퍼블릭 도메인 명화 **1280px 썸네일**을 받아 `culture/art-YYYY-MM-DD.jpg` 로 저장
   (표준 썸네일 크기만 허용: 250·330·500·960·1280·1920 등. 1400px 같은 임의 크기는 400 오류)
2. 자유 라이선스 음원에서 15~25초를 잘라 `culture/classic-YYYY-MM-DD.mp3` 로 저장
   ```bash
   ffmpeg -i 원본.ogg -t 22 -af "volume=3.5dB,afade=t=in:st=0:d=0.08,afade=t=out:st=20.3:d=1.7" \
     -c:a libmp3lame -b:a 112k -ar 44100 -ac 2 culture/classic-YYYY-MM-DD.mp3
   ffmpeg -v error -i culture/classic-YYYY-MM-DD.mp3 -f null - && echo DECODE_OK
   ```
   유튜브 전곡 링크는 `curl "https://www.youtube.com/oembed?url=<watch URL>&format=json"` 로 200·제목 확인.
3. 하루치 entry JSON 을 만들고:
   ```bash
   python3 tools/culture_add.py --entry /경로/entry-YYYY-MM-DD.json
   ```
   → 검증(이미지 폭·음원 길이·라이선스 표기·유튜브 링크) → `archive` 맨 앞에 추가 → 최신 7일치만 남기고 오래된 호·자산 자동 삭제 → `today`·`updated` 갱신 → `sync_fallbacks.py`
4. `python3 /workspace/tools/verify_all.py --mode site` 통과를 확인하고 `bash tools/publish.sh "☕ 오늘의 교양 YYYY-MM-DD"` 로 배포.
