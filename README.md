# nadoo-traffic-realestate — 나두 신호등 · 자동차

자동차 유튜브 영상을 AI가 요약하고 신호등(초록 볼 만함 / 노랑 요약으로 충분 / 빨강 건너뛰어도 됨)으로 나누는 피드.
사이트: https://nadoo-traffic-realestate.vercel.app

설정이 끝나면 사람 손 없이 돌아갑니다: **GitHub Actions(2시간마다) → 무료 Gemini → 데이터 커밋 → Vercel 자동 배포.** (Grok 토큰은 쓰지 않아요.)

## 구조

| 경로 | 역할 |
| --- | --- |
| `config/topic.json` | **주제 설정 전부**: 사이트 이름·문구·SEO, 섹션, 채널 목록(RSS), 광고(`monetization`), 연결 링크(`crossLinks`), 한도 |
| `scripts/run.py` | 수집(채널 RSS + 선택 YouTube API 검색) → 자막 → Gemini 기사 작성(JSON) → 옛 요약 기사로 재작성 → 일일 브리핑 → `data/` 저장 → 사이트 생성 |
| `scripts/build_site.py` | `data/*.json` → `site/` 전체(홈, 섹션, 기사, 브리핑, 운영 원칙, 사이트맵). 페이지 마크업이 이 파일에 있어요 |
| `templates/` | 정적 자산: `style.css`(신문 디자인), `app.js`(더 보기·모바일 탭·광고 요일 선택·카운터), `favicon.svg` |
| `data/items.json` | 최근 30일·최대 3000개. 오래된 건 `data/archive/YYYY-MM.json`으로 요약만 보관 |
| `data/briefings.json` | 일일 브리핑(날짜별, 최근 90개) |
| `data/state.json` | 처리한 영상 ID(45일), 일별 처리 수, 마지막 실행 통계 |
| `site/` | Vercel이 그대로 서빙하는 정적 사이트 (`vercel.json`의 outputDirectory) |

### 사이트 구성
- **홈(보이는 화면):** 가로 신호등만 있는 헤더(글·검색 없음) → 초록·노랑·빨강 3열 카드(텍스트만, 썸네일·태그·신뢰도 라벨 없음). 카드를 누르면 영상을 바로 재생해요. 홈 광고는 쿠팡 카드 1~2개(거치대·블랙박스 등, de855b6과 동일).
- **기사 페이지(사이트맵·검색용, 홈에는 안 드러냄):** `/news/<영문-슬러그>-<영상ID>`에 헤드라인·리드·본문, `NewsArticle` JSON-LD, OG/메타, 인라인 영상, 출처 표기, 본문 중간 광고. 섹션 `/section/*`, 일일 브리핑 `/briefing`, 운영 원칙 `/about`, 옛 `/v/<id>`(기사로 이동)도 사이트맵에 남겨 두어요. 파이프라인(기사 작성·점진 재작성·브리핑 생성)은 그대로예요.

### 기사 작성 방식
1. 자막(youtube-transcript-api) → 2. 자막이 막히면 Gemini에 영상 URL을 넣어 앞 10분만 분석(하루 40개, 실행당 4개 한도, 무료 등급의 하루 영상 8시간 제한 안쪽) → 3. 그래도 안 되면 제목·설명만으로 쓰고 `lowConfidence: true`로 저장(화면에는 표시 안 함).
- Gemini가 한 번에 기사 JSON을 돌려줘요: `headline`, `lead`, `body`(3~4문단), `section`, `tags`(차종), `slug`(영문), `light`, `reason`. 영상 문장을 길게 옮기지 않고 자기 말로 쓰게 하고, 출처 문구는 사이트가 붙여요.
- **옛 요약의 점진 변환**: 기사 형식이 없는 항목은 (a) 신뢰도 낮음 → 남는 영상 분석 한도로 영상 기반 재작성, (b) 나머지 → 저장된 요약 메모로 텍스트 호출 재작성(`rewritePerRun`, 영상 한도 안 씀). 변환 전에는 옛 제목·요점으로 보여줘요.
- **일일 브리핑**: 한국시간 `briefingHourKST`(21시) 이후 첫 실행에서 그날 초록 기사로 Gemini 1회 호출 → `data/briefings.json`. 수동 테스트는 `FORCE_BRIEFING=1`.
판정 기준은 신호등 for YouTube 확장과 같아요: GREEN=영상을 직접 볼 가치, YELLOW=요약으로 충분, RED=건너뛰어도 됨(낚시·광고·알맹이 없음).

### 수익화 (`monetization`)
- 기사 본문 중간(2문단 뒤) 1개 + 끝 1개, 최대 2개. 섹션별 `plan`이 어떤 그룹을 쓸지 정해요(비어 있는 그룹은 건너뜀).
- `rent` 장기렌트·리스 CPA(디비센스, `{model}`이 기사 첫 차종으로 바뀜. `days`가 맞는 요일에만 보임), `tire` 타이어 렌탈 CPA, `insurance` 자동차보험 비교(링크가 생기면 `url`만 채우면 바로 적용), `coupang` 쿠팡 파트너스 차량용품.
- **링크는 기존에 실제로 쓰던 것만** 넣어요(`nadoo-ads`의 `ads.json`과 같은 값). 새 URL을 지어내지 않아요. 모든 광고에 「광고」 라벨, `rel="sponsored noopener noreferrer nofollow"`, 고지 문구가 붙어요.
- `crossLinks`는 오토픽스(항상)와 영화·차량 아카이브(기사마다 돌려서)로, 광고가 아닌 자체 추천이에요.

### 필터와 한도 (`limits`)
쇼츠(RSS 링크가 /shorts/ 또는 60초 이하), 이미 처리한 ID, 72시간 지난 영상, 조회수 300 미만(36시간 지나도 낮으면 제외)을 건너뜁니다. 실행당 5개, 하루 50개 상한.

### 비밀값 (GitHub Secrets)
- `GEMINI_API_KEY` (필수, 무료 키)
- `YOUTUBE_API_KEY` (선택) — 넣으면 `searchQueries`로 검색도 함(쿼리당 100유닛, 하루 약 6천 유닛). 없으면 RSS만 씀.

## 다른 주제로 복제하기 (코인·AI·주식 등)
1. 이 저장소를 새 이름으로 복제 (예: `nadoo-traffic-coin`).
2. `config/topic.json`만 바꾸기: `id`, `siteName`, `siteShort`, `siteUrl`, `counterNamespace`, `topicKo`, `tagline`, `description`, `seoKeywords`, `outletKind`, `sections`(섹션 키·이름), `tagLabel`, `tagHint`, `promptTopic`, `searchQueries`, `monetization`(그 주제에 맞는 기존 제휴 링크만, `plan` 포함), `crossLinks`, `contactUrl`, `channels`(`{id, name, lang}` — 채널 ID는 UC로 시작). 코인·AI·주식은 보험·렌트 대신 맞는 그룹 이름으로 바꾸고, `build_site.py`의 `guess_section`(옛 요약용 섹션 추정) 정규식도 주제에 맞게 고쳐요.
3. `data/`를 비우고(`[]`/삭제) `python3 scripts/build_site.py`로 빈 사이트 생성.
4. 스케줄러: `ci/*.yml`을 새 저장소의 `.github/workflows/`에 넣고 `GEMINI_API_KEY` 시크릿 추가 — 또는 nadoo-ops에 `traffic-car-update.yml`을 복제해 저장소 이름·deploy key 시크릿만 바꾸기.
5. Vercel에 저장소 연결(프레임워크 없음, 출력 `site`, `vercel.json` 그대로).
6. 워크플로를 수동 실행(`max_items` 30 정도, 브리핑 테스트는 `force_briefing`)하면 첫 콘텐츠가 채워집니다.
7. 주식 같은 민감 주제는 기사 문구에 투자 권유가 되지 않도록 `prompt()`의 규칙에 한 줄을 더하고, 운영 원칙(`about_page`)에 면책을 보강하세요.

## 장기 무인 운영 (스케줄러 위치)
- 실제 스케줄러는 **`eomjinseong-art/nadoo-ops`의 `.github/workflows/traffic-car-update.yml`** 이에요(2시간마다 UTC 짝수 시 :23 = 한국시간 홀수 시 :23 + 수동 실행). 이 저장소를 쓰기 전용 deploy key(`TRAFFIC_CAR_DEPLOY_KEY`)로 체크아웃해 실행하고 데이터만 푸시해요. nadoo-ops는 이미 주간 keepalive가 돌고 있어 60일 비활성 정지에 걸리지 않아요.
- 실패하면 GitHub 기본 알림 메일이 와요.
- 데이터는 이 저장소에 커밋되므로 Vercel이 푸시마다 다시 배포합니다(빌드 없음).
- `ci/update.yml`, `ci/keepalive.yml`은 복제한 저장소에 workflow를 직접 둘 수 있을 때 `.github/workflows/`로 옮겨 쓰는 템플릿이에요(이때는 GITHUB_TOKEN으로 푸시, 시크릿은 그 저장소에).
