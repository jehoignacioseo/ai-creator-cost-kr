# AI 크리에이터 원가표 (ai-creator-cost-kr)

한국 크리에이터를 위한 **AI 영상·음악 툴 1초당·1곡당 원가** 비교 사이트입니다.
달러 요금제를 원화로 바꾸고 부가세 10%를 더한 **실결제 참고가**로 비교합니다.

- 사이트: `dist/` (정적 HTML)
- 데이터: `data/tools/*.json` (툴 10개) · `data/history/YYYY-MM-DD.json` (일일 스냅샷)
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
