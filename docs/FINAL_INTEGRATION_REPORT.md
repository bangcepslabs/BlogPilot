# BlogPilot 최종 통합 점검 보고서

## 기준과 범위

- 기준 릴리스: v0.4.2, main `9937c333fe23278da00a2d8d543e0e85319238b7`
- 개발 브랜치: `feature/final-integration` (독립 worktree)
- NAS 접속·배포, 실제 Codex 추론, Tistory 저장·공개 발행은 수행하지 않는다.
- 기존 Phase11 worktree와 다른 worktree의 사용자 변경은 건드리지 않는다.

## 기능 상태 분류

| 단계 | 상태 | 확인 범위 및 경계 |
| --- | --- | --- |
| RSS 수집·중복 제거·추천 | 구현, 격리 테스트 | 공식 피드 파서와 추천 로직은 코드와 Mock HTTP fixture로 검증한다. 운영 NAS 수집은 이 작업에서 재검증하지 않았다. |
| 일정 실행 | 부분 검증 | APScheduler와 DB 일정은 구현되어 있다. 이 환경에서 Ubuntu 재부팅 후 실제 예약 실행은 검증하지 않았다. |
| Codex CLI 생성 | 부분 구현, 운영 의존 | 공식 Codex CLI worker와 예약 job 흐름이 있다. ChatGPT 인증 상태·무인 지속성은 이 개발 PC에서 사용하지 않았으며 실제 추론 0회다. Mock 결과는 실제 Codex 실행이 아니다. |
| 원문 확보·자동 사실/품질 검사 | 구현, 보수적 자동 검사 | URL 접근, 저장 근거, 날짜/식별자 및 제한된 다국어 근거 정렬을 검사한다. 자동 검증은 의미적 사실 전체를 증명하지 못한다. 불확실한 항목은 검토 대기여야 한다. |
| 자동 승인 | 옵트인, 부분 구현 | 환경 설정이 켜진 경우 보수적 게이트를 적용하고 자동 승인 이력을 별도로 기록한다. 관리자 직접 팩트체크 기록을 만들지 않는다. 사용자 승인 경계 자체는 Mock/fixture로만 통과시킬 수 있다. |
| Publisher queue | 구현, 자동화 연결 부분 검증 | 승인 조건을 충족하면 attended editor 입력 queue로 연결된다. 미저장 편집기 감지와 단일 작업 처리 코드는 있다. |
| Tistory 에디터 입력 | 실제 GUI가 필요한 부분 | Playwright는 별도 로그인 프로필을 이용해 공식 편집기 입력 및 구조 검증을 한다. 여기서 사용자 인증/실제 Tistory 요청은 수행하지 않았다. |
| Tistory 저장·발행 | 자동 UI 흐름 구현, fixture 검증 | MANUAL/AUTO_DRAFT/AUTO_PRIVATE/AUTO_PUBLIC 모드와 정상 UI 버튼 처리를 fixture로 확인했다. 실제 계정 호환성 및 정책 허용은 미검증이며 기본값은 비활성이다. |
| 공개 URL 확인 | 독립 fixture만 검증 | SSRF 제한, 제목 확인 로직과 Mock 응답을 시험할 수 있다. 실제 공개 게시 확인은 수행하지 않았다. `SIMULATED_*`는 `PUBLISHED`가 아니다. |
| SQLite 백업·복원 | 격리 DB fixture 검증 | SQLite online backup, 체크섬·integrity 및 isolated restore 코드가 있다. 본 작업 중 운영 DB를 백업하거나 복원하지 않았다. |
| NAS 배포 | 스크립트 준비, 실제 미검증 | 아래 스크립트는 릴리스·CI·백업·작업중지 확인을 fail-closed로 수행하도록 준비했다. NAS에서 실행하지 않았으므로 운영 적합성은 미검증이다. |

## 발견 및 수정

전역 자동화 중지 설정이 `run_generation_once`, 직접 Worker claim, 승인 queue 소비 경로에 모두 적용되지 않았다. 이 경로에 서버 측 차단과 회귀 테스트를 추가했다. 전역 중지는 재개할 수 있는 일시 제어이므로 Worker heartbeat의 영속 `PAUSED` 장애 상태를 덮어쓰지 않도록 처리했다. 인증 만료, 사용량 제한, 불확실한 작업의 영속 안전 상태는 별개로 유지한다.

## 독립 Linux 통합 환경

`docker-compose.integration.yml`은 앱을 `127.0.0.1:18091`과 전용 `blogpilot_integration_data` volume으로 띄운다. 기본값은 외부 AI, API fallback, 자동 크레딧, 자동 공개 발행, 이미지 생성을 끈다.

```bash
cp .env.integration.example .env.integration
# 별도 테스트 비밀번호로 scripts/create_admin_secrets.py를 실행하고
# 출력한 3개 값을 로컬 .env.integration에만 반영한다.
docker compose -f docker-compose.integration.yml config --quiet
docker compose -f docker-compose.integration.yml up -d --build
curl --fail http://127.0.0.1:18091/health
docker compose -f docker-compose.integration.yml ps
```

`.env.integration.example` is a template; Compose reads only local `.env.integration`. This file is not committed. The Playwright publication implementation is covered by local fixture/API tests only; it was not run against a real account or operating NAS. Keep `AUTO_PUBLISH` false until account compatibility and policy permission are confirmed.

```bash
docker compose -f docker-compose.integration.yml down
```

위 down은 통합 Compose project만 대상으로 한다. volume 삭제 옵션은 사용하지 않는다.

## NAS 배포 자동화

`scripts/deploy_release.sh`는 NAS에서 일반 `blogpilot` 소유자로 실행하도록 작성했다. GitHub CLI 인증은 NAS 사용자의 기존 권한만 사용하고 GitHub 토큰을 파일이나 command argument로 전달하지 않는다. release tag 대상 SHA와 전체 check-runs 성공을 확인하고, clean checkout/lock, 전역 pause, 작업 drain, 전용 backup service, restore verification, app-only 교체, health 및 안전 플래그를 확인한다. 사용자 설정을 읽어 이전 pause 값을 복원한다. 배포 실패 시 DB를 자동 덮어쓰거나 restore하지 않는다. migration revision이 바뀌었거나 상태를 읽지 못하면 앱 자동 rollback도 멈추고 worker를 중단 상태로 남긴다.

```bash
cd /opt/blogpilot
export BLOGPILOT_RELEASE_TAG=v0.4.3
export BLOGPILOT_RELEASE_SHA=<40-character-approved-main-sha>
bash scripts/deploy_release.sh
```

스크립트 이름·설계는 준비되었지만 NAS의 sudoers 범위, 실제 Compose image naming, UID/GID, backup mount/service, GitHub CLI 인증 및 systemd 동작을 확인하지 않았다. 그러므로 운영 사용 전 테스트 NAS에서 검증해야 하고 이 보고서는 배포 승인으로 해석되지 않는다. 스크립트는 PublicHub/Immich 명령을 포함하지 않는다.

롤백은 앱 이미지에 한해 지원한다. DB를 이전 파일로 자동 복원하지 않는다. migration revision이 달라지면 자동 이전 이미지 전환을 막고 수동으로 호환성을 검토하게 한다. DB 복구가 필요하면 신규 writes를 멈추고 별도 복원 절차와 데이터 유실 범위를 운영자가 승인해야 한다.

## 정책 출처와 발행 경계

- Tistory Open API 관련 종료 공지: <https://cs.daum.net/notice/5108?selectedCategoryId=60782>
- Tistory 운영정책: <https://www.tistory.com/info/policy>

Open API 종료 공지는 직접 편집기 관리를 안내한다. 현행 정책은 Playwright 및 무인 공개 발행의 허용을 명시적으로 확인시켜 주지 않는다. 코드는 구현했으나 이중 opt-in 게이트를 기본 비활성으로 둔다. 실제 계정 검증 또는 정책 허용으로 간주하지 않으며 인증, CAPTCHA 및 접근 제한을 우회하지 않는다.

## 검증 기록

이 보고서는 구현 범위를 기록하며 검증 결과는 실행 후 채운다. 실제 Codex 요청, 실제 Tistory editor, 실제 공개 발행, NAS 배포/복구, 재부팅, HomePilot 연동은 수행하지 않았다.

## 실행한 최종 검증 (2026-12-29)

- Linux Playwright Python 컨테이너의 전체 Pytest: **260 passed**. 실제 Codex 추론이나 외부 Tistory 요청은 없었다.
- 전역 pause 회귀: 예약 feed 수집 및 generation 요청 등록이 호출되지 않고, direct Codex claim이 423으로 차단되며 Mock provider 호출도 발생하지 않는다. 재개 가능한 global pause가 영속 사용량/인증 장애 상태를 덮어쓰지 않는다.
- Docker Compose 통합 project: 설정 검사 통과, 분리된 `blogpilot_integration_data` volume 및 `127.0.0.1:18091`에서 기동/health 통과, Alembic `0013_operational_events` 확인. 배포 runtime-control helper의 pause/restore를 그 격리 DB에 적용했고, Compose container/network만 내렸으며 volume은 보존했다.
- Ruff 0.17.7: Linux 파일 mode 0644 사본에서 `ruff check app tests migrations scripts` 통과(EXE002 제외하지 않음).
- pip-audit 2.10.1: 두 lockfile 모두 취약점 0건.
- Docker Compose 기본 및 integration config: 통과. Docker image build: 통과.
- Trivy pinned image archive scan: HIGH/CRITICAL 0건.
- Gitleaks: 변경 중인 소스 디렉터리 무노출, GitHub 전체 mirror에서 74 commits 무노출.
- 새 DB migration/lockfile 변경 없음.
- NAS 배포 스크립트는 bash 문법 검증 대상이다. NAS systemd/Docker/backup/실패 롤백 실동작은 미검증이다.

이 검증은 앱과 fixture 경계를 확인한다. Linux host Codex OAuth, 실제 Codex CLI 예약 요청, 사용량 제한 실제 응답, 사용자 로그인된 Chromium, Tistory 실제 editor 입력, 실제 게시 저장/URL 확인, NAS reboot 및 배포 롤백은 검증하지 않았다.

The continuous fixture E2E test chains mocked RSS collection, real candidate selection and source fetch, scheduled request registration, Mock provider execution, automatic quality/evidence gate, attended Publisher queue preparation, and a loopback `SIMULATED_PRIVATE_REGISTERED` result. It does not call Codex or Tistory. Global pause additionally blocks queued Tistory Publisher claims without changing durable worker failure states. The deploy script also updates only `BLOGPILOT_GIT_COMMIT` in `/etc/blogpilot/backup.env` and verifies a post-deploy backup marker SHA; this systemd path has not been run on NAS.

## 집 PC 독립 GUI 및 인증 검증 절차

이 worktree의 최종 구현 커밋은 `796f10c855acc39decaa71749624f369c4c2552d`다. 실제 GUI 검증은 아래 격리 Compose 인스턴스와 테스트 전용 계정/블로그에서만 진행한다. 운영 DB, 운영 브라우저 프로필, 운영 토큰을 복사하지 않는다.

1. Linux 테스트 PC에서 `.env.integration.example`을 복사해 `.env.integration`을 만들고, 테스트 전용 관리자 비밀번호와 무작위 worker token만 설정한다. `docker compose -f docker-compose.integration.yml config --quiet` 후 `up -d --build`를 실행하고 `http://127.0.0.1:18091/health`를 확인한다.
2. 격리 관리자 화면에서 테스트용 UTF-8 게시글을 만들고 승인된 attended editor 입력 작업으로 큐에 넣는다. 공개 발행 기능은 사용하지 않는다. 이 큐 흐름과 mock 파이프라인은 자동 테스트에서 검증됐지만, 실제 티스토리 외부 입력은 이 checkout에서 검증하지 않았다.
3. 별도 Python 3.12 가상환경에서 `requirements-publisher.lock`을 설치하고 `python -m playwright install chromium`을 실행한다. 이 단계는 테스트 PC 전용 Playwright/Chromium을 설치한다.
4. 같은 터미널 세션에 `BLOGPILOT_URL=http://127.0.0.1:18091`, 격리 앱의 worker token을 `BLOGPILOT_WORKER_TOKEN`, 테스트 블로그의 공식 글쓰기 URL을 `BLOGPILOT_TISTORY_EDITOR_URL`, 그리고 별도 프로필 경로를 `BLOGPILOT_TISTORY_PROFILE`로 설정한다. `BLOGPILOT_TISTORY_WATCH_ENABLED=1`은 사용자가 watch 모드를 명시적으로 시험할 때만 설정한다.
5. `python scripts/run_tistory_publisher.py --watch`를 실행한다. 보이는 Chromium 창에서 사용자가 직접 테스트 계정으로 로그인하고 공식 편집기를 연다. 작업 입력 후 공개 발행을 누르지 말고 화면과 결과를 확인한다. CAPTCHA, 추가 인증 또는 접근 제한이 나오면 멈추고 우회하지 않는다. 프로필은 테스트 PC 전용이며 접근 권한을 제한한다.
6. 종료는 터미널에서 `Ctrl+C`로 수행한다. 이 watch 프로세스는 종료 시 persistent context를 닫으므로, 같은 프로세스 안에서 로그인 유지 여부를 확인할 수는 있지만 프로세스 재시작 뒤 세션 유지는 별도의 관찰 항목으로 기록한다. 테스트 후 격리 Compose를 `down`으로 종료한다. 볼륨을 지우는 옵션은 사용하지 않는다.

이 절차는 수동 인증이 필요한 검증 환경을 제공한다. 실제 Codex 생성 요청, 외부 티스토리 에디터 입력, 재시작 후 인증 유지 및 공개 발행은 완료된 검증으로 간주하지 않는다.

## 2026-12-29 full automation completion update

The `feature/final-integration` work now stores the recommendation threshold, source age window, daily generation/scheduled-generation/publication caps, conservative auto-approval toggle, and attended Publisher queue toggle in `scheduler_config`. Alembic revision `final_auto_settings_20261229` (28 characters) follows `0013_operational_events`; existing rows receive safe defaults (auto approval and Discord notifications off, generation caps 2 total / 1 scheduled, publication cap 1, score 65, source age 168 hours). The first scheduler-config initialization migrates the legacy `AUTO_APPROVAL_ENABLED` value once, then the administrator setting is authoritative.

The operations screen now edits these controls with administrator session and CSRF protection and shows the real app version, Publisher heartbeat/queue state, backup event timestamps, and effective limits. Limits remain capped server-side: one scheduled request and two total Codex reservations per KST day, with one active job. A reached quota persists `LIMIT_REACHED` until an attended operator acknowledges it. Automatic approval is conservative, off by default, does not set the human `fact_checked_at`, and is independent of attended editor entry. Automatic public Tistory publishing remains blocked.

Optional Discord webhook notifications are disabled by default. `DISCORD_WEBHOOK_URL` is read only from the protected environment; the configured URL must be an HTTPS Discord webhook URL. Notifications are queued only for committed operational events, sent asynchronously with a short timeout, and contain event kind/severity and an optional internal job ID without prompts, article text, tokens, or detailed errors. A notification failure does not fail the core operation.

The current implementation adds a migration. It has been tested on an isolated SQLite database from the previous head and preserves existing rows. It has not been applied to NAS. Because Phase 11 has an uncommitted separate revision `0014_phase11_publication_settings` in another worktree, bringing both branches together later requires an Alembic merge revision after those changes are reviewed; that worktree was not modified here.

The in-scope code does not implement live public Tistory publication or a GitHub-release self-updater. The deployment script remains an operator-invoked release deployment script, and its failure/rollback behavior still needs a separate disposable Linux host simulation. No live Codex request, Tistory write, production deployment, or external webhook delivery was performed in this update.

## Final implementation and verification status (2026-12-29)

| Capability | Status | Verified boundary / limitation |
| --- | --- | --- |
| Scheduled official feed collection, dedupe, recommendation | IMPLEMENTED_VERIFIED | Isolated real Compose service fetched the configured official feeds into its own SQLite volume: 92 new items and 0 reported failures. No operator database was read or written. |
| Source-page fetch before generation request | IMPLEMENTED_VERIFIED | Existing source validation and isolated fixture/live feed tests pass. Provider evidence is stored before a request is claimable. |
| Scheduled candidate selection and request registration | IMPLEMENTED_VERIFIED | KST caps, 65 score default, 168-hour age default, request/article duplicate checks and no-candidate AI skip are covered by tests. |
| Codex CLI generation | IMPLEMENTED_UNVERIFIED | Queue reservation, one-at-a-time claim, persistence and failure-stop paths are tested. No Codex CLI inference was run on this PC. |
| Factual/content validation and automatic approval | IMPLEMENTED_VERIFIED | Deterministic source/identifier/quality gate is exercised; auto approval is persisted, configurable, off by default, and never writes the human fact-check timestamp. Semantic entailment and complete claim extraction are not guaranteed. Unsupported claims stay in review. |
| Publisher attended editor queue and HTML preparation | IMPLEMENTED_VERIFIED | Browser/fixture tests pass. Queue requires approval policy; no save or publish is submitted by this attended path. |
| Live Tistory login/editor session | IMPLEMENTED_UNVERIFIED | No authenticated Tistory browser session was used in this worktree. |
| Live automatic Tistory publication | BLOCKED_EXTERNAL | No officially confirmed supported automatic-publication method/policy. It remains disabled and there is no path that records a simulated result as live `PUBLISHED`. |
| Public URL verification | IMPLEMENTED_VERIFIED | SSRF restrictions and mock HTTP/fixture outcomes pass. No real new post URL was checked. |
| Persistent admin controls / daily caps / global pause | IMPLEMENTED_VERIFIED | Additive migration and protected admin API/browser tests pass. Actual isolated app settings survived a real container restart. Caps are clamped to 2 total AI requests, 1 scheduled request and 1 publication per KST day; `LIMIT_REACHED` remains durable until attended acknowledgement. |
| Discord notifications | IMPLEMENTED_VERIFIED | Allowlist, secret URL handling, after-commit dispatch, dedupe and fail-open tests pass. No real webhook was configured or delivered. |
| Isolated Docker integration service | IMPLEMENTED_VERIFIED | Port 18091, separate named volume, actual image build/start/health, migration to `final_automation_settings_20261229`, feed writes and container restart persistence passed. Service was later stopped without deleting its dedicated volume. |
| One-command NAS deployment | IMPLEMENTED_UNVERIFIED | `deploy_release.sh` passed syntax and isolated command-shim failure simulations for backup, build and health failure: each failed closed, restored the previous pause state, and never restored/overwrote the DB. Build/health simulation selected the previous-image rollback branch. Real NAS/systemd/Docker deployment and real rollback remain untested. |
| GitHub-release automatic update detector | NOT_IMPLEMENTED | Not required for the operator-invoked deployment script and not implemented in this update. |
| Backup, host reboot recovery and live HomePilot | IMPLEMENTED_UNVERIFIED / BLOCKED_EXTERNAL | Existing backup code and fixture tests remain. This work did not run a NAS timer, reboot a host, or call HomePilot. |

Final local checks: Linux Playwright Python image Pytest **266 passed**; Ruff **all checks passed** after copying into a Linux filesystem and restoring non-executable Python file modes; `pip-audit` found no known vulnerabilities in either lockfile; current-source Gitleaks scan found no leaks; default and isolated Compose configs passed; current app image Trivy scan reported **0 HIGH/CRITICAL**. `bash -n` and Python compilation checks passed. Push CI will additionally run the pinned whole-Git-history Gitleaks job and the full Linux workflow.

Actual isolated service checks: Compose container `/health` returned `{"status":"ok"}` and system status reported version `0.4.2`, migrations at `final_automation_settings_20261229`, and safe defaults. The isolated collector added 92 official-feed items with 0 failures. Admin settings changed in the isolated DB survived an actual app-container restart and were then returned to safe test defaults. The dedicated test container was stopped without `down -v`; the isolated volume remains available for review.

No real Codex inference, Tistory login/input/publication, Discord delivery, NAS deployment, database restore, host reboot, or external monitoring integration was performed. Existing `G:\Bang\BlogPilot` `local-artifacts` and Phase 11 worktree were left untouched. The separate Phase 11 untracked migration still exists; combining its revision and this branch's new migration will require an explicit Alembic merge revision.

## Remote delivery

Implementation commit `55164fe133a562b3832d9c02c25572df95fe6c6b` was pushed to `origin/feature/final-integration`. Local and remote branch SHA matched after fetch. GitHub Actions run [52464272265](https://github.com/bangcepslabs/BlogPilot/actions/runs/52464272265) passed the full workflow: whole-history Gitleaks, both pip-audit lockfiles, Ruff, Linux worker entrypoint checks, Pytest, Compose validation, Docker build and Trivy HIGH/CRITICAL gate. The only annotation is the existing upstream actions Node.js 20 deprecation notice. No PR, main merge, tag, release, or NAS deployment was performed.

## Final operations completion verification (2026-12-29)

This section records the follow-up work after the original 266-test integration snapshot. The implementation adds an administrator-visible stable GitHub release check, exact tag/SHA approval, and a separate-token read-only HomePilot endpoint. The app never executes host deployment commands. The operator runs `scripts/deploy_release.sh` after approval, and that script rechecks the GitHub Release, tag target, and successful check-runs before pausing the pipeline.

| Capability | Result | Evidence and boundary |
| --- | --- | --- |
| GitHub stable release detection | IMPLEMENTED_VERIFIED | The isolated Playwright UI read the real latest release `v0.4.2`, resolved its checks as successful, and showed no update because the app version is also `0.4.2`. Newer-release and failed/incomplete-check paths are fixture-tested. |
| Administrator update approval | IMPLEMENTED_VERIFIED | Session/CSRF-protected UI records the exact release tag and commit SHA only after check success. The host helper rejects a mismatched identity, a SHA already recorded as deployed, and an approval older than a failed attempt. A new approval after failure is required. This sequence was exercised against the isolated SQLite app. No release was approved or deployed in this run. |
| Host deployment | IMPLEMENTED_UNVERIFIED | Actual Docker image build, isolated old-to-new SQLite migration, service health, backup/restore, and a deliberate unhealthy-container state were exercised. `deploy_release.sh` itself was not run end-to-end because this PC's WSL systemd environment does not have Docker Desktop CLI integration and requires interactive sudo. No host/systemd rollback run is claimed. |
| Migration rollback compatibility | IMPLEMENTED_VERIFIED | A real v0.4.2 image was started against an isolated DB upgraded to `final_auto_settings_20261229`. It exited with Alembic `Can't locate revision`; the DB remained at the new revision. An image-only rollback is unsafe after this migration. The deployment script therefore keeps automation paused and workers stopped when the migration differs, then requires attended recovery. |
| HomePilot status API | IMPLEMENTED_VERIFIED | `GET /api/v1/monitoring/homepilot` was called through the isolated UI smoke test with its dedicated token. Missing/wrong-token and redaction behavior are covered by Pytest. A live HomePilot client was not connected. |
| Admin UI | IMPLEMENTED_VERIFIED | Actual Playwright exercised login/logout, dashboard, operations controls, settings save/reload/restore, release check UI, article and generation screens, HomePilot status, and mobile horizontal overflow on a fresh isolated Docker app. |
| Automatic update | PARTIAL | Manual administrator approval plus a host-invoked release script is implemented. Scheduled auto-update is not implemented and stays off. |

The current feature migration is `final_auto_settings_20261229` with `down_revision=0013_operational_events`. It was applied by a real isolated Docker startup while one synthetic article and its `07:13` collection schedule were preserved. SQLite backup verification returned `integrity=ok` with matching row counts, migration version, and checksum. An intentional invalid backup target returned failure while the source DB stayed healthy and recorded `BACKUP_FAILED`.

Final Linux checks on a disposable Linux filesystem copy: Pytest **274 passed**, Ruff passed with EXE002 enabled, and both pinned lockfiles had no known vulnerabilities. Docker Compose config passed for the normal and integration configurations. The final app image built. Trivy reported **0 HIGH/CRITICAL**. Actual Docker build failure and app startup failure were induced and returned nonzero. A deliberately failing health check reached `unhealthy`. Gitleaks scanned the complete local branch bundle across 79 commits and found no leaks. The pushed GitHub Actions whole-history Gitleaks job also passed.

The first Playwright attempt against a reused test volume used a password hash with literal quote characters from Docker's `--env-file` parsing and failed login. A fresh disposable volume was then started with the test hash passed without those wrapper quotes. The full browser smoke passed. No test credential or hash was recorded in this report.

Docker Desktop did not automatically restart a killed test container despite `unless-stopped`; manually starting it recovered health. This is an observed limitation of this test host. systemd worker/publisher restart, service-stop failure rollback, actual backup-service integration, and a full deployment process interruption remain unverified. The test volumes and containers are isolated from the production `blogpilot_app`; no NAS, PublicHub, Immich, or HomePilot repository was changed.

The independent Phase 11 worktree still contains its dirty source changes and untracked `0014_phase11_publication_settings`. This branch's separate revision also follows `0013_operational_events`, so combining the two histories requires a reviewed Alembic merge revision with both heads as parents, tested against a disposable copy before any production action.

## Final remote verification

Commit `e80305828090290452d7969aef7509d0d05fd129` was pushed to `origin/feature/final-integration`; local and remote SHA matched. GitHub Actions [run 52477832364](https://github.com/bangcepslabs/BlogPilot/actions/runs/52477832364) passed the full workflow, including whole-history Gitleaks, both lockfile audits, Ruff, worker entrypoint checks, Pytest, Compose, Docker build, and Trivy. The only annotation was the existing upstream Actions Node.js 20 deprecation notice. No main merge, release, or NAS deployment was performed.

The report-only follow-up is at `6a051b43988b51ec0c00832440751ad0c12c4c51`. GitHub Actions [run 52478218887](https://github.com/bangcepslabs/BlogPilot/actions/runs/52478218887) passed the same full workflow on that documentation commit.


## Local browser publication follow-up

The feature branch adds opt-in scheduler modes for draft save, private registration, and public publication. The default remains `MANUAL` with the persisted switch off and host `AUTO_PUBLISH` gate off. Publication uses visible editor controls only. The worker and app verify public URL/title, and a submit with an unclear result is recorded as uncertain and never retried. The isolated Playwright fixture and API tests cover these paths. Live Tistory account compatibility and the policy status of unattended Playwright remain unverified, so no live publication should be enabled based solely on fixture success.
