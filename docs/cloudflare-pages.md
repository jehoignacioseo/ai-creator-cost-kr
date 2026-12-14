# Cloudflare Pages 무료 연결 (약 1분)

이 저장소는 정적 HTML만 나오므로 Cloudflare Pages 무료 플랜으로 그대로 배포됩니다.
(무료 한도: 빌드 500회/월, 파일 2만 개, 파일당 25MiB — 이 사이트는 17개 파일·276KB)

## 준비물
- Cloudflare 계정(무료) — 없으면 dash.cloudflare.com 에서 이메일로 가입
- 이 GitHub 저장소가 공개(public) 상태일 것

## 방법 A — GitHub 저장소 연결 (권장, 매일 자동 반영)

1. https://dash.cloudflare.com → 왼쪽 **Workers & Pages** → **Create** → **Pages** → **Connect to Git**
2. GitHub 계정을 연결하고 이 저장소(`ai-creator-cost-kr`)를 선택 → **Begin setup**
3. 아래 값을 그대로 입력
   - **Project name**: `ai-creator-cost-kr` (주소가 `ai-creator-cost-kr.pages.dev` 가 됩니다)
   - **Production branch**: `main`
   - **Framework preset**: `None`
   - **Build command**: `pip install jinja2 && python3 scripts/build.py`
   - **Build output directory**: `dist`
4. **Save and Deploy** → 1~2분 뒤 `https://ai-creator-cost-kr.pages.dev` 가 열립니다.

이후 매일 06:00(KST) 자동 커밋이 올라오면 Cloudflare가 자동으로 다시 빌드합니다.

### 빌드가 파이썬을 못 찾을 때
환경 변수에 `PYTHON_VERSION = 3.12` 를 추가하면 됩니다.
(또는 **Build command**를 비우고 `dist` 폴더를 그대로 배포하는 “직접 업로드” 모드로 바꿔도 됩니다 — 이 저장소는 `dist/`가 커밋되어 있습니다.)

## 방법 B — 빌드 없이 폴더 그대로 올리기

1. **Workers & Pages** → **Create** → **Pages** → **Upload assets**
2. 프로젝트 이름 입력 → 이 저장소의 `dist` 폴더를 통째로 끌어다 놓기 → **Deploy**

단, 이 방식은 자동 갱신이 없어서 데이터가 바뀌면 다시 올려야 합니다.

## 배포 후 할 일
1. `data/meta.json` 의 `site_url` 을 실제 주소로 바꿉니다(예: `https://ai-creator-cost-kr.pages.dev`).
   → canonical·sitemap 주소가 함께 바뀝니다.
2. 검색엔진 등록: Google Search Console / 네이버 서치어드바이저에 `sitemap.xml` 제출.
3. 커스텀 도메인을 붙이려면 Pages 프로젝트 → **Custom domains** (무료 100개까지).

## 주의
- GitHub Pages는 약관상 상업 사이트 호스팅이 제한되므로 이 프로젝트는 Cloudflare Pages를 씁니다.
- 제휴 링크를 붙일 때는 `data/tools/*.json` 의 `affiliate` 항목과 사이트 푸터 고지를 함께 갱신하세요.
