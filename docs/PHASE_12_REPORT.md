# Phase 12 운영 자동화 검토 최종 보고

정책 확인 및 검증일은 2026-12-28 KST다.

기준 main은 v0.2.0 `d15a28ee8c63a7d26fc9a78a0d89b3f4d30aaa86`이다. 작업 브랜치는 `feature/phase-12-autonomous-operations`다. 승인 SHA `512ea47fe463babac8e16cf08085acad0615cba8`를 원격 feature 브랜치에 push했다.

## 정책 근거와 해석

### Codex CLI 비대화형 실행

[OpenAI Codex 비대화형 실행 문서](https://learn.chatgpt.com/docs/non-interactive-mode)는 `codex exec`를 CI, 파이프라인과 예약 작업에서 사용하는 방식을 명시한다. CLI 문서는 ChatGPT 계정 로그인이 가능하다고 설명하고, 비대화형 실행은 저장된 CLI 인증을 기본 재사용한다고 설명한다. 따라서 Codex Plus 인증을 통한 `codex exec` 자체가 기술적으로 지원되는 비대화형 실행 방식이다.

인증 지원과 개인 NAS의 장기 무인 서비스 지속성은 별개다. 같은 문서는 ChatGPT 관리 인증을 쓰는 고급 CI/CD 절차를 별도로 설명하고, `auth.json`을 토큰이 든 비밀번호처럼 취급하며 공개·오픈소스 저장소에서는 그 CI/CD 절차를 사용하지 말라고 한다. BlogPilot NAS의 예약 작업은 GitHub Actions가 아니며 CodexProvider는 임시 Git 작업 디렉터리에서 실행한다. 그러므로 이 제한만으로 NAS 작업이 금지된다고 단정할 수 없다. 반대로 문서가 개인 Plus의 상시 예약 서비스 수준 보장이나 모든 NAS 운영 조건을 확인해 주는 것도 아니다.

문서에는 `codex exec` 출력을 JSON Lines, 파일, 파이프로 다른 도구에 전달하는 예시가 있다. 한편 현재 [OpenAI 이용약관](https://openai.com/policies/row-terms-of-use/)은 자동 또는 프로그램 방식의 데이터·출력 추출을 금지한다고 적고 있으며, 출력은 사용하거나 공유하기 전에 적절한 정확성·적합성 검토를 하도록 한다. 두 문서의 적용 범위를 이 보고서에서 법률적으로 확정하지 않는다. CLI가 문서화한 파이프라인 사용과 생성 원고를 BlogPilot DB에 저장하는 흐름이 이 조항에 어떻게 적용되는지는 OpenAI 확인이 필요하다.

Codex와 ChatGPT의 도움말은 Plus의 사용량이 플랜별로 달라지고, Plus 공유 사용량에 5시간 및 주간 한도가 있음을 안내한다. 한도에 걸린 현재 작업은 공정 사용 제한을 전제로 계속될 수 있고, 이후에는 계정에 표시되는 대기, reset, upgrade 또는 credit 구매 선택지가 적용될 수 있다. 사용자가 확인한 추가 credit 0과 자동 충전 OFF는 이 보고서에서 계정 화면으로 재확인하지 않았다. BlogPilot은 자동 credit 구매와 API-key fallback을 설정 검증에서 차단한다. 현재 앱의 2회/일 제한은 앱이 등록하는 작업 수 제한이며 OpenAI 계정의 실제 잔여 사용량을 측정하지 않는다.

참고 문서는 [ChatGPT 플랜의 Codex 사용 안내](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)와 [Codex CLI 가이드](https://learn.chatgpt.com/docs/codex/cli)다.

### 블로그 원고 생성 목적

확인한 OpenAI 문서는 Codex를 코딩 작업 중심 도구로 소개한다. 블로그 원고 작성 자체를 명시적으로 허용하거나 금지하는 별도 규정은 확인하지 못했다. 약관은 사용자가 입력과 출력에 책임지고, 출력의 정확성과 적합성을 평가하며, AI 결과를 사람이 작성한 것처럼 표시하지 않도록 요구한다. 그래서 블로그 초안 생성이 허용된다고 단정하지 않고, 사람의 사실 검토와 AI 작성물의 정직한 취급을 운영 요건으로 둔다.

### Tistory 게시 자동화

[Tistory 운영정책](https://www.tistory.com/info/policy)은 게시와 이용 제한에 관한 일반 규칙을 둔다. 확인된 운영정책과 [이용약관](https://www.tistory.com/info/contract/20190725)에는 Playwright를 이용한 공개 게시를 명시적으로 허용하는 조항이 보이지 않았다. 정책이 자동화 게시를 명시적으로 금지한다고 결론 내릴 근거도 확인하지 못했다.

Tistory 공식 문서 저장소의 [Open API 소개](https://tistory.github.io/document-tistory-apis/apis/)와 [과거 글 작성 API 설명](https://tistory.github.io/document-tistory-apis/apis/v1/post/write.html)은 남아 있지만 두 페이지 모두 상단에 “공지 아래 API는 종료되었습니다”라고 표시한다. 이 문서만으로 현재 동작하는 공식 공개 게시 API가 제공된다고 볼 수 없다. 현행으로 확인 가능한 방식은 공식 웹 에디터의 대화형 사용이며, Playwright 입력과 자동 공개 발행 허용은 확인되지 않았다. 공개 자동 발행은 계속 비활성화한다.

고객센터에 문의할 내용은 아래와 같다.

- 관리자 본인이 작성·검토한 게시글을 공식 웹 에디터에 Playwright로 자동 입력하는 것이 운영정책상 허용되는지 묻는다.
- 자동화가 허용된다면 저장까지만 수행하는 경우와 공개 발행까지 수행하는 경우의 조건, 제한, 계정 확인 절차를 묻는다.
- 현재 새 글 작성에 사용할 수 있는 공식 API가 있는지, 과거 Open API 종료 공지가 현재도 유효한지 묻는다.
- 자동화 또는 요청 빈도에 대한 계정 제한, CAPTCHA, 추가 인증, 차단 기준을 묻는다.

## 현재 자동화 흐름의 코드 상태

| 단계 | 구현과 조건 | 관리자 개입 및 검증 한계 |
| --- | --- | --- |
| RSS 수집 | APScheduler 수집 경로와 06:00, 18:00 KST 기본 시간이 있다. 기본 비활성화이고 관리자가 켜야 한다. | 활성화 뒤에는 일정별 자동 수집이 가능하다. 이번 실행에서 NAS의 실제 timer나 feed 상태는 확인하지 않았다. |
| 소재 자동 선정 | 예약 생성 시 최근 72시간, 추천 65점 이상, 기존 작업·중복 제외 규칙으로 한 소재를 선정한다. | 예약 AI 생성과 지원 확인 설정을 관리자가 켜야 한다. 매 실행마다 사람이 고를 필요는 없다. |
| 생성 요청 등록 | 슬롯 idempotency, 동시 실행 확인, 로컬 일일 상한을 거쳐 기존 Codex 큐에 요청을 등록한다. 예약 경로는 `approved_for_queue`를 설정한다. | 이는 생성 작업을 worker 큐에서 처리하도록 승인한 값이다. 게시글 승인이나 사실 확인 기록이 아니다. 설정과 worker 상태가 먼저 충족되어야 한다. |
| Codex Worker | host worker와 `CodexProvider`가 공식 CLI, 기존 ChatGPT 로그인, read-only sandbox, timeout으로 원고를 생성한다. 실패 작업은 재시도하지 않는다. 명시적 quota/rate-limit 문자열은 영속 `LIMIT_REACHED`, 네트워크/미분류 오류는 `PAUSED`로 기록한다. | 공식 CLI 문서는 안정적인 한도 종료 코드 목록을 제공하지 않는다. 한도 문구 분류는 최선 노력이며, 모호하면 큐를 안전 정지한다. 계정 잔여량은 조회하지 않는다. |
| 원고 저장과 검증 | 완료된 원고와 자동 형식·출처 검증 결과를 저장한다. 기본 생성 상태는 `REVIEW_PENDING`이며 `fact_checked_at`은 비어 있다. | 자동 검증은 사실 검토 완료를 의미하지 않는다. |
| 자동 승인 | `AUTO_APPROVAL_ENABLED=false`가 기본값이다. 켜도 공식 원문 접근, 필수 출처, 제목-본문 일치, 중복·품질 검사, 모든 제출된 주요 주장과 원문 인용구의 정확 일치가 필요하다. `AUTO_APPROVED_AUTOMATED` 이력을 별도로 남긴다. | 기계 검사는 주장 목록의 완전성을 증명하지 않으며 관리자 원문 대조가 아니다. `fact_checked_at`은 설정하지 않는다. |
| Publisher 대기열 | `publisher_auto_queue_enabled`는 기본 false다. 자동 승인 글은 강한 검증 통과 시에만 attended editor 입력 대기열로 연결된다. | 에디터 입력은 공개 발행이 아니다. 최종 저장·공개는 사용자 확인이 필요하고 정책 불명확 상태를 유지한다. |
| 공식 에디터 입력 | 별도 host Publisher가 persistent Chromium에서 제목·본문·카테고리·태그를 입력하고 검증할 수 있다. watch 및 자동 queue는 opt-in이고 인증된 worker가 필요하다. 입력 함수는 save/publish 버튼을 누르지 않는다. | 기존 사용자 보고에는 실제 에디터 입력 검증이 있다. 이번 검토에서는 Chromium 또는 티스토리 계정을 실행하지 않았다. 최종 저장은 사용자가 공식 편집기에서 수행해야 한다. |
| 공개 발행 | live Playwright 공개 발행은 구현되어 있지 않다. 설정은 기본 false이고 환경 설정 검증도 auto publish true를 거부한다. | 관리자가 Tistory 공식 UI에서 공개하고 URL을 입력해야 한다. |
| URL 검증 및 결과 기록 | 관리자가 입력한 URL을 제한된 HTTPS Tistory 도메인에서 조회하고 HTTP 상태, 로그인·비공개·삭제 징후와 제목을 비교한 뒤 `PUBLISHED`를 기록하는 경로가 있다. | 이 검증은 관리자가 실제 게시 여부를 먼저 확인하고 결과를 제출하는 흐름이다. Mock URL 성공은 `SIMULATED_PUBLIC_PUBLISHED`로 분리한다. |

완전 무인 공개 파이프라인은 구현되어 있지 않다. 자동 승인 경로는 opt-in이며, 공개 발행은 구성 검증에서 계속 차단된다. 자동 승인은 관리자 팩트체크 완료로 기록되지 않는다.

## 운영 한도와 설정 확인

- 예약 생성 요청은 KST 날짜별 1건으로 제한한다. 요청을 만들고 원본 소재를 claim한 뒤 실패해도 그날 재사용하지 않는다.
- 전체 Codex 요청은 KST 날짜별 2건, 동시 1건으로 SQLite claim transaction에서 제한한다. 예약 요청 수와 전체 실행 수를 분리한다.
- 자동 공개 발행은 계속 비활성화한다. 격리 fixture의 simulated public 결과는 KST 날짜별 최대 1건이며 실제 `PUBLISHED`와 다른 상태로 저장된다.
- 추천 하한은 65점이고 소재 조회 기간은 72시간이다.
- 실패한 생성·중단된 실행·불확실 발행은 자동 재시도하지 않는다. 중단된 AI 실행은 재시작 정리 후 큐를 `PAUSED`로 잠근다.
- 외부 API, 유료 API fallback, 자동 결제, 본문 이미지 생성 설정은 거부된다.
- 저장소 경로 설정은 건드리지 않았다. 기존 SSD/HDD 구성을 바꾸는 작업은 수행하지 않았다.
- PublicHub와 Immich에는 접근하거나 변경하지 않았다.

## 검증 결과와 후속 조치

날짜 fixture를 실행 기준 시각 1시간 전으로 고정한 커밋 `22db7659a810dd55588b308affe122e498b44fef`의 GitHub Actions run [52205846508](https://github.com/bangcepslabs/BlogPilot/actions/runs/52205846508)은 전체 이력 Gitleaks, 두 lockfile pip-audit, Ruff, Linux worker entrypoint, Pytest **199 passed**, Compose, Docker build와 Trivy HIGH/CRITICAL 검사를 모두 통과했다. 승인 SHA `22db765`는 원격 feature 브랜치에 push했다.

2026-12-28 후속 구현은 로컬 변경이며 아직 별도 커밋/원격 CI가 없다. 신규 구현 검증 결과는 아래 addendum에 기록한다.

승인 SHA 작업에서 앞서 수행한 로컬 Compose 검사와 Docker build, Trivy HIGH/CRITICAL 0건, Gitleaks source scan 누출 0건도 확인했다. GitHub Actions의 전체 이력 Gitleaks는 pass다. 실제 Codex 요청, 실제 Tistory 저장·공개 발행, NAS 배포와 운영 DB 변경은 없었다.

## 2026-12-28 안전장치 구현 addendum

- Codex CLI의 공식 `codex exec` 문서는 스크립트·CI·예약 실행 및 JSONL `error`/`turn.failed` 이벤트를 설명하지만, 안정적인 rate-limit 종료 코드/문구 enum은 공개하지 않는다. BlogPilot은 알려진 한도 문구/HTTP 429만 `LIMIT_REACHED`로 분류한다. 네트워크 오류는 `network`, 그 외는 `unknown`이며 모두 현재 요청을 `FAILED_NO_RETRY`로 마감한다. 네트워크·unknown은 `PAUSED`, 한도는 `STOP_ON_RATE_LIMIT=true`일 때 `LIMIT_REACHED`로 영속 저장한다. 한도·중지 상태는 정상 heartbeat와 서버 재시작으로 지워지지 않으며 관리자 확인 API로만 해제한다. 잔여 사용량은 추정하지 않는다.
- 예약 생성의 KST 일일 최대 1회는 `ScheduledRun`의 원본 소재 claim 기록으로 강제한다. 전체 실행 2회/일과 동시 1회는 기존 `DailyAIUsage` 및 SQLite claim lock을 사용한다. 중단된 실행은 재시작 시 no-retry 상태와 큐 `PAUSED`로 정리한다.
- `AUTO_APPROVAL_ENABLED` 기본값은 false다. opt-in 시 공식 원문 발췌와 제출된 각 주요 사실 주장의 원문 인용을 정확히 대조하고, 원문 접근·출처·제목/본문·중복·형식 검사 모두 통과해야 한다. 별도 `AUTO_APPROVED_AUTOMATED` 이력을 남기며 `fact_checked_at`은 비워 둔다. 기계 검사는 주장 목록의 완전성을 증명하지 못하므로 사람의 사실검증과 같다고 기록하지 않는다.
- 검증 통과 원고는 기존 `publisher_auto_queue_enabled`가 켜져 있고 전체 자동화가 멈춰 있지 않을 때만 공식 에디터 입력 대기열로 연결한다. 공개 발행 설정은 계속 false다. Mock public 결과는 실제 완료 상태와 분리하고 KST 하루 1건 제한을 적용한다.
- 자동 테스트는 Mock/격리 SQLite를 사용했다. Codex CLI, Tistory, 운영 DB, NAS와 PublicHub/Immich는 호출·변경하지 않았다.
- 검증: clean Linux 격리 checkout에 현재 변경 patch를 적용해 Pytest **210 passed**, Ruff 전체 검사 통과. `requirements.lock` 및 `requirements-publisher.lock` pip-audit 모두 취약점 0건. Docker Compose 설정 검사와 현재 소스 기준 이미지 빌드 통과, 해당 이미지 Trivy HIGH/CRITICAL 0건. 변경된 `app`, `tests`, `docs`, `.env.example`, `README.md`에 대한 Gitleaks source scan 누출 0건. 전체 Git 이력 scan은 승인 SHA의 CI에서 통과했으며, 최신 미커밋 변경은 이력에 들어 있지 않다.
- 현지 날짜 fixture는 테스트 기준 `now`를 주입해 KST 자정 경계와 72시간 창을 재현한다. 2026-12-28 이후에도 실행 시각에 따라 선택 결과가 달라지지 않도록 고정했다.
- 이 후속 구현의 커밋은 로컬에만 생성한다. 원격 feature 브랜치에는 승인된 `22db7659a810dd55588b308affe122e498b44fef`까지만 있고, 신규 커밋 push는 별도 승인 전에는 하지 않는다.
