# AI 크리에이터 원가표 (ai-creator-cost-kr)

한국 크리에이터를 위한 **AI 영상·음악 툴 1초당·1곡당 원가** 비교 사이트입니다.
달러 요금제를 원화로 바꾸고 부가세 10%를 더한 **실결제 참고가**로 비교하고,
상단 통화 버튼으로 **USD · EUR · JPY · CNY** 로 즉시 바꿔 볼 수 있습니다.
영문 사이트(`/en/`)는 같은 데이터를 부가세 제외 표시가로 보여 줍니다.

- 라이브: https://ai-creator-cost-kr.jeho-ignacio-seo.workers.dev
- 사이트: `dist/` (정적 HTML) — 한국어 21쪽 + 영문 21쪽
- 데이터: `data/tools/*.json` (툴 10개) · `data/compare.json` (1:1 비교 정의) · `data/i18n/en.json` (영문 문구) · `data/history/YYYY-MM-DD.json` (일일 스냅샷)
- 자동화: 매일 06:00 KST에 `scripts/fetch.py` → `scripts/build.py` → 커밋·푸시

## 수록 툴 (10)

| 구분 | 툴 | 기준 단가 |
|---|---|---|
| 영상 | Luma (Dream Machine) | Ray3.2 720p 1초 |
| 영상 | Hailuo AI (MiniMax) | H3 768p 1초 |
| 영상 | Higgsfield | Seedance 2.5 720p 1초 |
| 영상 | Runway | Gen-4.5 1초 |
| 영상 | Kling AI | Kling 4.0 720p 10초 |
| 영상 | Dreamina (Seedance) | Seedance 2.5 720p 1초 |
| 음성 | ElevenLabs | TTS 1,000자 |
| 음악 | Suno | 1곡 |
| 음악 | ElevenLabs Music | 3분 곡 1곡 |
| 음악 | LANDR | WAV 마스터 1곡 |

## 크레딧 팩 비교 (`credit_sale`)

구독 요금과 별도로 팩 단가가 훨씬 싼 툴은 `data/tools/*.json` 의 `credit_sale` 블록으로 비교표를 만듭니다.

- `groups[]` — 트랙(단기·장기·비교용). `compare_only: true` 인 트랙은 최저~최고 한 줄로 요약합니다.
- `rate_sub` / `rate_std` — 초당 크레딧(고급 구독 유지 / 해지 후). 팩마다 두 기준의 원/초와
  총 생성 시간, ‘하루 페이스’(유효기간 안에 다 쓰려면 하루 몇 분)를 함께 계산합니다.
- `ends_at` 이 지나면 표시가 자동으로 ‘종료된 특가 · 참고’로 바뀌고, 영상 순위표의 팩 칸도 비워집니다.
- 렌더는 `templates/_packs.html` · `templates/en/_packs.html` (홈 특가 섹션과 툴 페이지에서 같이 씁니다).

## 페이지 구성

| 경로 | 내용 |
|---|---|
| `/` · `/en/` | 대시보드 — 영상 1초·음악 1곡 원가 순위, 특가, 비교 카드, FAQ |
| `/tools/{slug}/` · `/en/tools/{slug}/` | 플랜표, 단위 원가표, 무료·워터마크·상업적 이용, 환불, FAQ |
| `/compare/` · `/en/compare/` | 1:1 비교 허브 |
| `/compare/{a}-vs-{b}/` | 같은 설정·같은 부가세 기준의 맞대결 + 시나리오 금액(5초·10초·60초/1·10·30곡) |
| `/refunds/` · `/en/refunds/` | 환불·해지 조건 한눈에 |
| `/about/` · `/en/about/` | 계산식과 한계 |

비교 페이지는 `data/compare.json` 의 `pairs` 배열에 항목 하나를 추가하면
HTML·사이트맵·내부 링크가 자동으로 생성됩니다.
`a`·`b` 에는 툴 slug와 그 툴의 `metrics[].key` 를 적습니다.

## 다통화·부가세 처리

- 모든 금액은 서버에서 **KRW(부가세 10% 포함)** 로 계산해 `data-krw` 속성에 담습니다.
- JS(`assets/app.js`)가 페이지의 `.money` 를 읽어 선택한 통화로 다시 그립니다.
- KRW는 부가세 포함, 그 밖의 통화는 `KRW ÷ 1.1 ÷ 환율 × 통화환율` = 각 사 **표시가(부가세 제외)**.
- 환율은 `data/meta.json` 의 `fx.usd_krw` 와 `fx.rates`(USD 기준 EUR·JPY·CNY)를 씁니다.
- JS가 없으면 원화 그대로 보이고, 영문 페이지는 서버에서 USD로 미리 그립니다.

## 검색 최적화

- 페이지마다 `title`·`meta description`·Open Graph·Twitter Card·`canonical`
- `hreflang` ko/en/x-default, `sitemap.xml` 에 한국어·영문 URL과 `xhtml:link` 대체 링크
- JSON-LD: `WebSite`, `SoftwareApplication`(툴별 플랜 Offer), `FAQPage`(홈·툴), `BreadcrumbList`, `ItemList`
- OG 이미지: `static/og.png` (1200×630)

## 데이터 원칙

1. **숫자를 지어내지 않습니다.** 확인되지 않은 값은 `미확인` 또는 `—`로 둡니다.
2. 근거의 종류를 구분해 표기합니다.
   - `공식 공개`: 각 사가 요금 페이지·FAQ에 공개한 크레딧/초, 초당 달러
   - `실측`: 실제 계정으로 생성해 확인한 차감량·승인 금액(날짜·플랜 함께 표기)
   - `미확인`: 공개 자료 없음
3. 원화 결제 툴(드리미나)은 **실제 승인 금액**을 그대로 쓰고 부가세를 더하지 않습니다.
4. 달러 결제 툴은 `USD × 환율 × 1.1`(부가세 포함)과 `USD × 환율`(별도)을 함께 표시합니다.

## 로컬 실행

```bash
python3 scripts/fetch.py    # 환율 + 공식 가격 페이지 상태 확인 → data/history/YYYY-MM-DD.json
python3 scripts/build.py    # dist/ 생성 (jinja2 필요)
python3 -m http.server -d dist 8000   # 확인용
```

필요 패키지: `jinja2` (수집기는 표준 라이브러리만 사용)

## 구조

```
data/meta.json            사이트 설정·환율·부가세율·고지문
data/tools/*.json         툴 1개 = 파일 1개 (플랜·단가·특가·환불·제휴·검증 출처)
data/history/*.json       날짜별 환율·페이지 상태 스냅샷
scripts/fetch.py          수집기(환율·페이지 키워드·해시)
scripts/build.py          정적 사이트 생성기
templates/                base / index / tool / refunds / about
static/style.css          단일 스타일시트(외부 폰트·CDN 없음)
.github/workflows/daily.yml  매일 06:00 KST 자동 실행
dist/                     빌드 산출물(커밋됨 — Cloudflare Pages가 그대로 배포 가능)
```

## 배포 (Cloudflare Pages, 무료)

- 프로젝트 루트: 이 저장소
- 빌드 명령: `pip install jinja2 && python3 scripts/build.py`
- 출력 디렉터리: `dist`
- 또는 빌드 없이 `dist`를 그대로 업로드(직접 업로드 모드)

## 면책

가격·크레딧 차감량·프로모션은 예고 없이 바뀝니다. 결제 화면의 금액이 항상 우선입니다.
이 사이트는 제휴 수익으로 운영될 예정이며, 제휴 링크가 붙는 경우 해당 페이지에 표시합니다.
