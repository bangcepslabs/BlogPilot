# BlogPilot 통합 자동화 검증 보고서

> 릴리스 상태: 현재 정식 릴리스는 v0.4.3이다. 독립 감사 결함 수정은 `feature/unattended-operations` 브랜치의 미릴리스 변경이며, 아래 과거 섹션은 작성 시점의 기록이다. 최신 결과는 [INDEPENDENT_AUDIT_FIXES.md](INDEPENDENT_AUDIT_FIXES.md)에 정리한다.

작성일: 2026-12-30 (KST)

## 기준 및 범위

- 저장소: `bangcepslabs/BlogPilot`
- 브랜치: `feature/unattended-operations`
- 앞선 격리 배포 검증 커밋: `aaf1a92c249d6c51bc24025101a86cef81361063`
- 기준 앱: v0.4.3, Alembic `final_auto_settings_20261229`
- 운영 NAS, 운영 DB, PublicHub, Immich, HomePilot은 접근하거나 변경하지 않았다.
- Codex 추론, Tistory 로그인·입력·발행은 실행하지 않았다.

## 이번 검증에서 추가한 내용

`scripts/verify_disposable_deployment.sh`는 별도 이름이 붙은 Compose 프로젝트, 컨테이너, 볼륨, systemd 서비스와 임시 Git 저장소만 사용해 실제 배포 스크립트를 실행한다. 운영 리소스 이름은 사용하지 않으며, 완료 시 이 검증 도구가 만든 리소스만 제거한다.

격리 테스트에서 실제 Docker Engine, SQLite, Git, systemd 서비스 프로세스와 백업 파일을 사용했다.

1. v0.4.3 fixture 앱과 테스트 게시글 및 비기본 수집 일정을 만들었다.
2. 온라인 DB 백업, SHA-256, 완료 마커, 복원 DB 무결성 및 행 수 검사를 실행했다.
3. 임시 로컬 릴리스 fixture v0.4.4로 앱 이미지를 빌드하고 교체했다.
4. Health check, 앱 버전, migration, 테스트 게시글, 예약 설정, worker/publisher 재시작을 확인했다.
5. 백업 실패를 주입해 배포 전 차단, 자동화 일시정지 원복 및 worker/publisher 복구를 확인했다.
6. Docker build 실패를 주입해 이전 앱 이미지와 Git SHA 복구, DB 보존 및 자동화 복구를 확인했다.
7. 응답하지 않는 health URL을 주입해 health check 실패 후 이전 이미지와 Git SHA 복구 및 worker/publisher 재시작을 확인했다.

긴 health-failure 시도를 사용하던 별도 실행에서는 Windows/WSL 명령 세션이 끊겼다. 이때 app 프로세스는 새 fixture 이미지 상태로 남았고, DB revision은 그대로였으며, 자동화는 pause, worker와 publisher는 정지 상태였다. DB를 건드리지 않고 격리된 rollback 이미지와 Git SHA를 수동 복원한 후 서비스를 재개했다. 따라서 catch 불가능한 프로세스 강제 종료(SIGKILL/세션 강제 종료)는 자동 이미지 rollback이 보장되지 않으며, 안전 정지와 운영자 복구가 필요하다. 정상 TERM/스크립트 오류 경로의 자동 rollback과는 구분한다.

실패 케이스에서도 DB 파일을 자동 복원하거나 덮어쓰지 않았다. 백업 실패와 build 실패는 배포 차단/rollback을, health 실패는 앱 이미지 rollback을 유발했다. 이 테스트의 v0.4.4–v0.4.6 태그와 SHA는 임시 저장소 안에서만 생성한 fixture이며 GitHub 릴리스/CI 검증을 대체하지 않는다.

## 구현 및 검증 상태

| 영역 | 상태 | 확인 내용과 한계 |
|---|---|---|
| 예약 RSS 수집·소재 선택·중복 검사 | 실제 외부 피드 검증 이력 있음 | 기존 공식 피드 수집과 선택 경로는 앞선 테스트에서 수행했다. 모든 피드가 언제나 접근 가능하다는 보장은 없다. |
| Codex 생성 및 계정 인증 | 구현, 실운영 외부 호출 미실행 | CLI worker 및 사용량 중단 로직은 존재한다. 이번 작업에서는 실제 Codex를 호출하지 않았다. ChatGPT 인증의 장기 무인 지속성이 보장된다고 판단하지 않았다. |
| 자동 사실 검증 및 승인 | 부분 구현 | 저장된 근거와 식별자 기반 검증을 적용한다. 의미적 사실 전체를 보장할 수 없어 검증 불확실성은 검토 대기로 남는다. 관리자 직접 팩트체크와 동일하지 않다. |
| Publisher 에디터 입력 | 기존 실 브라우저 테스트 이력 있음 | 실제 티스토리 로그인, 이번 작업의 새 입력 테스트는 하지 않았다. 인증 세션은 재시작 후 유지 여부가 미확인이다. |
| Tistory 브라우저 발행 | 구현 및 격리 fixture 검증 | MANUAL, AUTO_DRAFT, AUTO_PRIVATE, AUTO_PUBLIC 흐름을 구현했다. 관리자 설정과 호스트 `AUTO_PUBLISH` 이중 게이트는 기본 비활성이다. 로컬 fixture에서 버튼 처리, URL 확인, 중복 차단, 실패 및 불확실 상태를 검증했으며 실제 Tistory 호환성과 정책 허용은 미검증이다. |
| 정식 릴리스 감지·정책 확인 | 구현 및 CI/fixture 검증 | GitHub 릴리스, tag/SHA, CI 상태와 허용 버전을 확인한다. 자동 배포 기본 설정은 비활성이다. |
| 배포 및 rollback | WSL/Docker Desktop 격리 환경 실검증 | 정상 교체, 백업 실패, 이미지 빌드 실패, Health check 실패를 실제 격리 리소스로 확인했다. 운영 NAS나 일반 Ubuntu 호스트에서의 검증은 아니다. |
| 관리자 UI 및 서비스 재시작 | 앞선 브라우저/테스트 검증 이력 | 이번 실행은 UI 전체 회귀가 아니다. 관리자 설정의 영속성은 기존 DB·서비스 경로 테스트 범위 내에서 확인되었으며 NAS 재부팅 검증은 아니다. |
| Discord 및 HomePilot | 인터페이스/API 구현, 외부 연동 미검증 | 실제 webhook 수신과 HomePilot 연결은 실행하지 않았다. |

## Linux / Docker 검증 경계

사용자가 Ubuntu WSL 통합과 재시작을 완료한 뒤 WSL Ubuntu 26.04에서 Docker Desktop Engine 29.5.3에 연결해 위 격리 테스트를 수행했다. Docker Desktop이 socket을 제공하므로 WSL 안에 native `docker.service`는 없다. 따라서 이 결과는 NAS나 독립 Ubuntu 호스트의 Docker daemon, AppArmor, systemd 부팅 및 재부팅 동작을 검증한 결과가 아니다.

테스트 리소스는 `blogpilot-disposable-*`로 분리했다. 기존 `blogpilot_app`, `blogpilot_integration_app`, HomePilot 컨테이너와 기존 볼륨은 검증 전후 그대로 유지했다.

## 테스트 및 CI

- Pytest: Python 3.12에서 **284 passed**. Windows bind mount에서는 실행 비트/쓰기 권한이 왜곡되어 Ruff EXE002에 오탐이 있었고, Linux ext4 WSL checkout에서 EXE002 제외 없이 Ruff 전체 검사를 통과했다.
- Playwright 의존성을 설치한 Linux 환경의 브라우저 관련 테스트: **8 passed**.
- Ruff 전체 검사: Linux checkout에서 통과.
- GitHub Actions [52656206281](https://github.com/bangcepslabs/BlogPilot/actions/runs/52656206281) 성공. 전체 이력 Gitleaks, 두 lockfile pip-audit, Ruff, Linux worker entrypoint, Pytest, Compose, Docker image build 및 Trivy HIGH/CRITICAL 검사를 포함한다.
- Actions `52650851805` (`c23f132`)는 Ruff import 정렬 실패로 실패했다. 다음 커밋 `bbb0d5d`에서 수정되었고 Actions `52651436294`는 성공했다.

이번 추가 스크립트에서는 배포 health check 시도 수를 `1..60` 범위에서 선택할 수 있게 했다. 기본값은 운영 동작과 동일하게 60회이며, 격리 테스트에서만 실패 경로를 짧게 재현한다.

## 남은 제한 및 집 PC/NAS 인수 테스트

- NAS에 설치된 root-owned 자동 배포 helper, timer, 권한 및 ACL을 점검해야 한다.
- 실제 NAS에서 정식 GitHub 릴리스 및 필수 CI 검증 후 수동 승인된 배포 절차를 별도로 확인해야 한다. 이 보고서에서 자동 업데이트를 운영에 켜지 않았다.
- 서버 재부팅, 실제 systemd 자동 시작, 인증 유지, 예약 백업 첫 실행과 GPG 암호화 백업은 미검증이다.
- 실제 Codex 호출, 실제 Tistory 인증/편집/공개 발행, HomePilot/Discord 실연동은 미검증이다.
- migration이 롤백 이미지와 호환되지 않으면 DB 자동 복원은 하지 않고 automation pause와 worker 중지 상태에서 운영자 복구가 필요하다.

## 2026-12-30 게시글 파이프라인 후속 감사

저장소 전체를 다시 추적한 결과, 예약 실행에서 Worker까지는 설정이 켜진 경우 per-run 관리자 클릭 없이 이어진다. RSS 수집, 후보 점수/중복 제외, 공식 원문 확보, idempotent generation 슬롯, 승인된 Codex queue claim, 출력 검증 및 SQLite 저장이 연결되어 있다. 자동 승인은 별도 opt-in이며 공식 원문 접근, 인용 URL, 제출된 주장 근거, 제목/본문, 품질 검사를 통과하지 못하면 `REVIEW_PENDING`으로 남는다. 자동 승인 이력은 `AUTO_APPROVED_AUTOMATED`이며 관리자 팩트체크 시각은 기록하지 않는다.

이번 감사에서 자동 승인된 원고도 `GenerationJob.status=REVIEW_PENDING`으로 남아 작업 이력과 article 상태가 어긋나는 문제를 재현했다. 이를 `SUCCEEDED`로 분리했고, 자동 승인된 작업의 AI 예약은 정상적으로 `COMPLETED` 처리한다. 거절/검토가 필요한 원고는 계속 `REVIEW_PENDING`이다. 자동 승인 대기열 작업 페이지에는 수동 `run_codex_job.py` 실행 지시를 보이지 않도록 분리했다. 수동 생성 요청에만 one-shot 명령을 표시한다. 이 수정에는 DB 변경이 없다.

호스트 Publisher는 자동 승인 article을 단일 작업으로 claim해 동일 persistent context에서 제목·본문·서식·카테고리·태그 입력을 확인한다. 편집기 입력 후 상태는 발행 완료가 아니라 `PUBLISH_PENDING`이고, 빈 편집기가 아니면 다음 작업을 claim하지 않는다. 로그인/추가 인증 상태는 `AUTH_REQUIRED`, claim 이후 실패 또는 앱 재시작으로 결과가 애매해진 상태는 `PUBLISH_UNCERTAIN`으로 멈추며 재실행하지 않는다. 이전 실제 티스토리 입력 이력은 사용자 제공 결과이며 이번 감사에서 인증된 브라우저를 열거나 글을 입력하지 않았다.

Tistory가 공식 Open API로 제공했던 글 작성/수정 기능은 2023-12-22 공지에 따라 2024년 2월까지 종료되었고 공지는 에디터에서 직접 관리하라고 안내한다 ([종료 공지](https://notice.tistory.com/2664), [공식 글 작성 API 문서의 종료 안내](https://tistory.github.io/document-tistory-apis/apis/v1/post/write.html)). 최신 [운영정책](https://www.tistory.com/info/policy)은 서비스 이용 및 게시 제한을 규정하지만 Playwright 입력이나 무인 발행 허용 여부를 명시적으로 확인해 주지 않는다. 따라서 공식 UI를 사용하더라도 Playwright 허용으로 간주하지 않으며, 자동 저장/공개 발행은 구현·활성화하지 않는다. 인증, CAPTCHA 또는 플랫폼 제한도 우회하지 않는다. 공개 결과 확인 API 경로는 관리자가 실제 게시 후 결과를 입력하는 용도다.

OpenAI 문서는 `codex exec`를 script/CI 같은 non-interactive 작업에 사용할 수 있다고 설명한다 ([Codex as a platform](https://developers.openai.com/blog/codex-as-a-platform)). 이는 ChatGPT Plus 구독으로 장기 개인 서버 스케줄 실행이 보장되거나 블로그 게시글 생성 목적이 자동으로 허용된다는 뜻은 아니다. ChatGPT plan 사용 가이드는 사용량이 계획/모델/작업에 따라 달라지고, 포함 allowance 및 credits/결제 조건이 적용된다고 안내한다 ([Codex with your ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)). BlogPilot은 계정 잔여량이나 자동 충전 설정을 읽을 수 없으므로 실제 홈 PC 인수 시 사용자가 이를 직접 확인해야 한다. 코드의 일일 제한, 인증 감지와 LIMIT/PAUSED 정지는 계정의 모든 과금/사용 옵션을 대신 통제하지 않는다.

### 집 PC 단일 인수 테스트 절차

1. 별도 clone에서 `.env.example`을 복사해 격리 DB/포트와 관리자 secret을 설정하고 `docker compose up --build -d` 후 `/health`, migration, SQLite integrity를 확인한다. 운영 DB나 운영 Chromium profile은 복사하지 않는다.
2. 공식 Codex CLI에서 `codex login status`를 확인하고 ChatGPT 계정의 포함 사용량, 크레딧, 자동 충전 설정을 직접 점검한다. API-key 로그인이나 fallback은 사용하지 않는다. 사용자가 실제 1회 생성 호출을 승인하지 않으면 이 단계에서 실제 생성을 실행하지 않고 fixture/mock 경로만 검사한다.
3. 별도 테스트 BlogPilot UI에서 collection, scheduled generation, automatic approval, Publisher queue 설정을 확인한다. 실제 예약 생성은 계정 지원/과금 조건 확인과 별도 승인 후에만 켠다. 한 슬롯만 실행되도록 테스트 시간을 지정하고 `scripts/run_codex_job.py --watch`를 시작한다.
4. Publisher lock 설치 후 전용 persistent profile로 `BLOGPILOT_TISTORY_WATCH_ENABLED=1` 및 테스트 블로그 공식 글쓰기 URL을 설정하고 `scripts/run_tistory_publisher.py --watch`를 실행한다. 같은 창에서 사용자가 직접 로그인한다. `AUTH_REQUIRED`, CAPTCHA, 추가 인증 또는 구조 변경이 나타나면 즉시 중단한다.
5. 자동화 설정이 켜졌을 때 예약 slot → 생성 queue → Worker → article/validation → 자동 승인 또는 `REVIEW_PENDING` → Publisher queue → 에디터 입력까지 상태와 이력을 확인한다. 입력된 글은 티스토리에서 저장/발행하지 않고 화면에서 제목·본문·서식·카테고리·태그를 대조한 뒤 테스트 편집기를 폐기한다.
6. BlogPilot 및 Worker 프로세스를 정상 종료/재시작한다. `HOST_CLI_RUNNING`은 `FAILED_NO_RETRY`, claimed Publisher 작업은 `PUBLISH_UNCERTAIN`으로 남는지 확인하고, 둘 다 자동 재호출되지 않는지 확인한다. 인증 상태 및 heartbeat 복구도 확인한다.
7. 테스트 종료 후 fixture 데이터를 포함한 격리 볼륨만 폐기한다. 공개 발행은 진행하지 않는다. 자동 승인 성공률을 위해 사실 검증을 완화하지 않는다.

### 후속 회귀 결과

- 자동 승인 파이프라인 회귀: 예약 요청 → Mock Codex → 자동 검증/승인 → Publisher queue 및 claim 확인.
- 자동 승인 이후 generation job 상태 `SUCCEEDED`, request reservation `COMPLETED`를 검증하고 review-only 경로는 기존 `REVIEW_PENDING`을 유지한다.
- 예약 queue 작업 화면은 수동 실행 명령을 표시하지 않고, 수동 요청은 one-shot 명령을 계속 표시한다.
- 전체 suite: 300 passed (Playwright 설치, Linux bash 포함 격리 Python 3.12 환경). 실제 Tistory 로그인 및 공개 발행은 0회.
- 전체 Ruff 검사에서 `EXE002`를 제외하지 않고 Linux ext4 checkout으로 통과했다. 두 lockfile `pip-audit`에서 취약점이 없었고, Compose 설정 및 Docker 이미지 빌드가 성공했다. Trivy 이미지 아카이브 검사에서 HIGH/CRITICAL은 0건이었다.
- Gitleaks 전체 91 commit 이력 및 추적 working tree 검사는 누출 없이 통과했다. Windows 작업 폴더의 ignored 파일은 Git 검사 대상에 넣지 않았으며, 사용자 로컬 파일을 수정하지 않았다.
- 후속 상태 전환 수정 커밋: `a8940d80cd80a3af8df095010fbc4e00d8dfe7b0`.
- 해당 SHA의 GitHub Actions CI: [run 52663796785](https://github.com/bangcepslabs/BlogPilot/actions/runs/52663796785), 전체 단계 성공.


## Browser-based publication implementation (local change)

The automatic publication schedule is now wired from the persistent administrator controls through the existing APScheduler, durable one-shot `ScheduledRun`, authenticated Publisher claim API, persistent Playwright worker, and publication completion API. It supports `AUTO_DRAFT`, `AUTO_PRIVATE`, and `AUTO_PUBLIC` via visible Tistory editor controls. The previous `MANUAL` editor-entry-only path remains unchanged. The persisted switch and host `AUTO_PUBLISH=true` gate both default off. Daily automatic attempts are capped at one; active, failed, and uncertain outcomes block automatic replay. Public success requires exact title and HTTPS `*.tistory.com` URL verification in the worker and app. An uncertain final action remains `PUBLISH_UNCERTAIN`.

Local isolated Playwright fixture tests verify editor completion, visibility selection, single submission, result extraction, server status transitions, URL verification, auth stop, duplicate claim, and no automatic retry. The official Tistory policy/API notice reviewed previously does not expressly confirm unattended browser publication permission. Keep the NAS host gate off.

## 2026-12-31 live Tistory follow-up

This dated follow-up supersedes earlier report statements that no live Tistory action occurred. A user-authorized synthetic test article was entered in the real `bangceps.tistory.com` editor and publicly submitted once from the dedicated Windows Chromium profile. The editor showed the selected `서버 인프라` category; the Publisher proceeded past its title, body/format, category, and tag-chip assertions. A read-only public request returned HTTP 200 for the resulting article at `/50`. Its exact title and a unique body marker matched, and the public HTML contained bold text, a table, a code block, and a Tistory link.

The worker could not extract the final UI result link/title and conservatively recorded `PUBLISH_UNCERTAIN`. No retry occurred. The public page was then independently checked, and only the isolated test DB was reconciled through the publication result service to `PUBLISHED`; the original uncertain log remains in history. The current branch adds exact `공개 발행` / `비공개 저장` visible-button labels and a bounded same-blog public-index title lookup. That lookup was tested against the live post without another click. The fixed worker's post-click fallback was not exercised by creating another public post, to avoid a duplicate test entry.

The live entry was synthetic and manually seeded/approved in a disposable DB. No RSS-to-Codex generation or automatic approval was exercised, no Codex request was made, and no NAS or production settings were touched. Tistory's policy permission for unattended Playwright publication remains unconfirmed; the NAS `AUTO_PUBLISH` gate stays off.

The user subsequently reported changing the test post to private. An unauthenticated read returned HTTP 200 for the blog index without the test title, while the former article URL returned HTTP 403. This is consistent with private visibility but cannot distinguish it from another access restriction. The disposable BlogPilot DB still records the original verified public success and was not rewritten after the manual visibility change. Future test publication checks will use private registration; public mode remains a separate explicit operating action.

## 2026-12-31 live RSS and source-selection check

A fresh scratch SQLite database in the isolated Linux test container was seeded from the 27-feed official catalog. Four real HTTP collection cycles attempted 7, 7, 7, and 6 sources: all 27 returned parseable feeds, 416 source items were stored, and there were no feed failures. Four duplicate entries and four invalid entries were skipped by normal URL/date validation.

The real-data selector evaluated all 416 items. It excluded 386 outside the 168-hour maximum, 3 possible duplicates, 5 low-relevance items, and 5 items below the 65-point score floor. It selected 17 eligible items in the preferred 72-hour window and used no fallback. The top selected item was `Amazon ElastiCache re:Invent 2026 recap` from AWS Database Blog (score 93; technical relevance 25). A read-only fetch of that item's official source returned HTTP 200 from `aws.amazon.com`, with a page title present and overlapping the feed title.

This check did not register a `GenerationJob`, invoke Codex, or publish anything. The scratch SQLite database is isolated and disposable. The pending end-to-end Codex-to-private-Tistory check still requires the user's one-call approval and a usable authenticated Publisher browser session.
