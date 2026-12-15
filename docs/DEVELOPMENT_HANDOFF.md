# BlogPilot 개발 환경 인수인계

**기준일:** 2026-12-16

**저장소:** `https://github.com/bangcepslabs/BlogPilot.git`

**작업 브랜치:** `feature/phase-3-content-generation`

## 프로젝트 목적

BlogPilot은 공식 기술 RSS/Atom 소재를 수집해 SQLite에 저장하고, 관리자가 출처를 검토해 Markdown 초안을 준비하는 로컬 우선 개발 프로젝트다. AI 생성은 Windows 호스트에서 운영자가 공식 Codex CLI를 직접 실행하는 수동 인계만 지원한다. Tistory 로그인·게시, 무인 생성, Ubuntu 배포는 구현하거나 수행하지 않았다.

AI 추론 요청은 Phase 2의 사용자가 승인한 수동 테스트 1회 이후 Phase 3에서 0회다. 추가 결제나 API 키 fallback을 사용하지 않는다. Codex 구독 사용량·구매 크레딧·자동 충전 설정은 매 실제 실행 전 계정 소유자가 확인해야 한다.

## 현재 개발 상태

현재 단계는 **Phase 3 — 소재 수집 및 검토 대기 초안 기반**이다. 구현과 로컬 검증은 완료했다. 이번 작업에서 Phase 3 변경과 인수인계 자료를 현재 feature 브랜치에 백업하며, GitHub Actions는 push 이후 실행된다. 최종 커밋 SHA와 CI 결과는 작업 완료 보고에 기록한다.

구현 완료:

- 7개 공식 RSS/Atom 피드 수집, URL 중복 방지, 5분별 피드 수집 제한, 72시간 내 소재 우선 정렬
- HTTPS 허용 출처, timeout/응답 크기/redirect 제한, 출처 원문을 비신뢰 데이터로 취급
- 공식 원문 재확인 및 생성 프롬프트/작업 내역 저장
- Mock 기반 검증, 구조화 응답 검사, 인용/날짜/버전/CVE 비교, `NEEDS_REVIEW` 표시
- SQLite 게시글·소재·생성 작업 관리, 관리자 목록·상세·미리보기, 기존 FastAPI 초안 저장
- 수동으로 실행하는 Windows host Codex CLI 인계 스크립트. 웹 앱은 CLI를 실행하지 않고 인증정보도 컨테이너에 복사하지 않는다.
- 게시글은 모두 `REVIEW_PENDING`; 스케줄러, 외부 AI, 자동 게시, 이미지 생성은 비활성

Phase 3 실측 결과:

- 공식 피드 소재 91건 저장: Microsoft Security 9, KISA 10, GitHub Blog 10, Docker Blog 10, Ubuntu Blog 12, OpenAI News 20, Python Insider 20
- Phase 2의 FastAPI Health Check 초안을 SQLite에 저장하고 목록·상세·브라우저 미리보기로 재조회
- Python 3.12.16 컨테이너에서 40개 테스트 통과, Ruff 통과
- `pip-audit` 알려진 취약점 없음, Gitleaks 비밀정보 탐지 없음
- Trivy의 `blogpilot:phase3-local-check` 검사는 0건. 현재 `blogpilot-app` 이미지 재검사는 이미지가 scanner 컨테이너에서 보이지 않아 미검증
- 상세 결과는 [Phase 3 report](PHASE_3_REPORT.md)에 있다.

## 개발 환경 기준

현재 집 PC에서 확인한 버전은 Git 2.52.0.windows.1, Docker Engine 29.7.2, Docker Compose v5.4.0, Python 컨테이너 3.12.16, Node.js v25.2.1, npm 11.6.2, Codex CLI 0.178.0-alpha.5다. 회사 PC에서의 버전은 별도로 확인한다.

Compose 격리 이름:

| 항목 | 이름/값 |
|---|---|
| Compose project | `blogpilot` |
| 서비스/컨테이너 | `app` / `blogpilot_app` |
| 네트워크 | `blogpilot_net` |
| 볼륨 | `blogpilot_data` |
| 관리자 URL | `http://127.0.0.1:8091` |

compose 설정은 저장소 상대 경로를 사용하므로 작업 폴더를 특정 드라이브에 두지 않아도 된다. Docker는 1 CPU, 512 MiB 메모리, PID 100, 10 MiB × 3 로그 제한, non-root, read-only root FS, capability drop 및 loopback 바인딩을 적용한다. Docker socket, privileged, host network는 사용하지 않는다. 관리자 인증은 아직 없어 loopback 외부로 공개하지 않는다.

## 구조

```text
app/api/                 FastAPI 시스템 및 콘텐츠 API
app/models/              SQLAlchemy 모델
app/services/ai/         Disabled/Mock/CodexProvider 경계
app/services/research/   공식 피드 수집 및 초안 검증 파이프라인
app/templates/           대시보드, 소재 상세, 게시글 목록/미리보기
app/static/vendor/       로컬 Bootstrap CSS 및 라이선스
migrations/              Alembic 환경과 스키마 변경
scripts/run_codex_job.py Windows host에서 수동 Codex 작업 1회 실행
tests/                   API, migration, feed, pipeline 및 Codex mock 테스트
drafts/                  기존 FastAPI 초안(비밀정보 없음)
docs/                    설계, 보안, 단계 보고서 및 인수인계
```

## 새 Windows PC에서 clone 및 실행

원하는 상위 폴더에서 PowerShell을 열고 실행한다. `BlogPilot` 폴더는 현재 위치 아래에 만들어진다.

```powershell
git clone --branch feature/phase-3-content-generation https://github.com/bangcepslabs/BlogPilot.git BlogPilot
Set-Location BlogPilot
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://127.0.0.1:8091/health
```

Docker Compose가 시작할 때 컨테이너 명령에서 `alembic upgrade head`를 실행한다. 준비 상태는 `Invoke-WebRequest http://127.0.0.1:8091/ready`로 확인한다. 대시보드의 공식 피드 수집을 눌러 새 PC의 개발용 소재를 준비한다. 실제 SQLite DB와 볼륨은 저장소에 없으므로 clone으로 다른 PC에 복사되지 않는다. 새 환경은 새 `blogpilot_data` 볼륨과 빈 데이터베이스로 시작한다.

중지/재시작:

```powershell
docker compose down       # 컨테이너와 네트워크 종료, 데이터 볼륨 유지
docker compose up -d      # 기존 볼륨으로 다시 시작
docker compose logs --tail 100 app
```

`docker compose down -v`, `docker volume rm`, 전체 prune 명령은 개발 데이터 손실 위험이 있으므로 사용하지 않는다.

## DB 마이그레이션

앱 시작 시 자동 적용되는 현재 스키마 상태:

```powershell
docker compose exec app alembic current
docker compose exec app alembic upgrade head
```

새 PC의 DB는 최초 시작 시 마이그레이션으로 만들어진다. 실제 데이터를 다른 PC로 옮기지 않는다. 마이그레이션 downgrade는 운영/기존 볼륨이 아닌 테스트의 임시 DB에서만 수행한다.

## 테스트 및 정적 검사

Python 3.12 가상환경을 만들어 개발 의존성을 설치한다. `.venv`는 Git ignore 대상이다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pytest -q
ruff check app tests migrations
git diff --check
```

Docker 전용 테스트 대안은 현재 `blogpilot-app` 이미지를 사용하고 프로젝트를 읽기 전용으로 마운트한다. 네트워크 및 앱 데이터 볼륨을 연결하지 않는다.

```powershell
docker run --rm --network none --cpus=1 --memory=512m --read-only `
  --tmpfs /tmp:size=128m,mode=1777 `
  --mount "type=bind,source=${PWD},target=/src,readonly" -w /src `
  blogpilot-app python -m pytest -q -p no:cacheprovider
```

이 환경에서 Phase 3 전체 테스트 40개가 통과했다. Ruff는 host Python 3.12 가상환경에서 실행하는 것을 권장한다. Windows Docker bind mount 파일 모드로 인해 Linux Ruff가 소스 파일을 executable로 오인할 수 있어 기존 검증에서는 임시 컨테이너 사본의 모드를 정규화해 Ruff를 실행했다.

## Codex CLI 설치 및 공식 로그인

Codex CLI는 BlogPilot 앱 컨테이너에 설치하지 않는다. AI 작업이 명시적으로 필요한 경우 Windows host에 Node.js/npm을 준비한 후 OpenAI의 [Codex CLI 설치 및 시작 안내](https://learn.chatgpt.com/docs/codex/cli)를 참고한다.

```powershell
npm install -g @openai/codex
codex --version
codex login
```

대화형 로그인에서 **Sign in with ChatGPT**를 선택하고, 브라우저에서 계정 소유자가 직접 로그인을 완료한다. 상태 확인은 다음과 같다.

```powershell
codex login status
```

API key 방식은 사용하지 않는다. 로그인 상태가 유료 API 사용 방지를 보장하지는 않으므로, 실제 생성 직전에 ChatGPT Codex 사용량, 구매 크레딧, 자동 재충전 상태를 사용자가 직접 확인한다. 사용량이 부족하거나 확인되지 않으면 중단하고 자동 재시도하지 않는다. CLI 로그인 자체는 생성 요청이 아니지만, `codex exec` 또는 BlogPilot host runner 실행은 AI 추론 요청이다. Phase 3에서는 추가 요청을 하지 않았다.

## 보안 및 Git 제외 데이터

Git에는 `.env.example`만 포함하고 실제 `.env`, Codex 로그인 캐시, API key/OAuth token, 계정 정보, Docker 자격증명, 운영 서버 접속정보, SQLite DB/WAL/SHM, 로그, 가상환경, cache, backup, evidence/screenshot을 넣지 않는다. Gitleaks는 현재 작업 트리에서 누출을 찾지 못했다. 기존 FastAPI 초안 `drafts/fastapi-health-check-api-2026-12-15.md`는 검토 결과 비밀정보가 없고 초안 저장/미리보기 회귀 자료라 포함한다.

## Phase 4 계획 및 시작 조건

Phase 4는 운영 준비 및 관리자 검토 기능을 위한 계획 단계다.

1. 관리자 인증과 세션 보호를 설계·구현하고, 기본 loopback 노출 경계를 유지한다.
2. 검토 대기 초안의 편집, 승인/반려, 감사 이력과 마크다운/HTML 내보내기 경로를 구현한다. 승인만으로 Tistory에 게시하지 않는다.
3. DB backup/restore, migration 복구, 접근 제어와 모니터링을 시험하고 문서화한다.
4. CI, 의존성 및 Docker 이미지 스캔을 반복한다. 현재 앱 이미지 Trivy 재검사는 아직 미검증이다.
5. 운영 배포나 게시 연동은 공식 지원 경로, 과금 조건, 승인 범위가 별도 확인될 때까지 진행하지 않는다.

Phase 4 개발 시작 전에는 새 PC에서 올바른 feature 브랜치와 원격 HEAD를 확인하고, Compose health/readiness, 40개 테스트, Ruff를 통과시킨다. Phase 3 CI URL과 현재 이미지 취약점 재검사 결과를 확인한 뒤 남은 보안 항목을 분리해 해결한다. 관리자 인증이 준비되기 전에는 UI를 외부에 노출하지 않는다.
