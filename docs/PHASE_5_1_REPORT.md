# BlogPilot Phase 5-1 실행 보고서

## 결과 요약

- 작업 브랜치: `feature/phase-5-automation`
- 기준 커밋: `aea12fd54ddc551cca79ffc2a677013ab6e58629`
- 로컬 관리자 서비스: `http://127.0.0.1:8091` (`healthy`)
- DB: SQLite `PRAGMA integrity_check = ok`, Alembic `0003_admin_review`
- 공식 피드 수집: 7개 피드, 신규 소재 91건, 실패 0건, 최근 72시간 소재 19건
- 생성 전 게시글/생성 작업: 각각 0건
- 실제 Codex CLI 추론 요청: **1회**. 사용자가 구독 사용량과 추가 과금 설정을 확인하고 1회 실행을 승인한 뒤 수행했다.
- 추가 API 과금/fallback: 사용하지 않음. 자동 재시도: 0회. 예약 생성: 비활성. Tistory 게시: 수행하지 않음.

## 소재 및 생성 시간

- 선택 소재: GitHub Blog, `How GitHub Copilot Fusion can save energy on coding agent tasks`
- 소재 레코드: `source_item_id=20`, 게시 시각 `2026-12-15 16:00 UTC`
- 생성 요청: `job_id=1`, 요청 시각 `2026-12-16 06:31:59 UTC`
- 생성 완료: `2026-12-16 06:33:02 UTC` (대기열 등록부터 저장까지 약 63초, worker 실행 약 44초)
- Codex CLI 인증 상태 확인 후 호스트 worker가 인증된 작업 API에 연결해 결과를 반환했다. 실패 재시도는 없었다.
- 생성 결과는 SQLite에 저장했고 작업 상태와 게시글 상태 모두 `REVIEW_PENDING`이다.

## 게시글 및 원문 대조

- 최종 제목: `GitHub Copilot Fusion의 코딩 에이전트 에너지 절감 원리`
- 본문: Markdown 1,939자, 한국어 설명체, SEO 설명 및 태그 6개 포함
- 출처: GitHub Blog 원문과 GitHub Docs 문서를 본문 하단과 출처 레코드에 기록
- 공개 상태: `publication_status=NOT_PUBLISHED`; 승인 및 Tistory 발행은 수행하지 않음
- 생성 후 원문 전체를 대조해 에너지 절감 기여도와 입력/캐시 토큰 설명을 보완했다. 이 수정은 게시글 이력에 `EDITED`로 기록했다.

주요 사실은 GitHub 공식 글과 문서에서 대조했다.

- Fusion은 작업마다 모델과 실행 패턴을 선택·조율한다. 공식 문서의 패턴은 Single, Cascade, Critique다.
- Terminal-Bench 4.1 비교는 동일 작업 66개를 구성마다 5회 수행한 330회 시도이며 실패한 시도도 평균에 포함한다.
- 41% 절감은 GitHub가 보고한 **시도당 추정치**다. 직접 텔레메트리 측정값이나 개발자 PC의 실측 전력량으로 표현하지 않았다.
- 원문에 제시된 입력 토큰, 캐시 입력, 모델 조합 기여도는 추정 방식의 일부로 설명했다. 해당 결과를 모든 프로젝트에 일반화하지 않고 배포 환경·하드웨어·동시성 등에 따라 달라질 수 있다고 명시했다.
- 생성 결과의 자동 형식 검증은 실제 팩트체크와 구분했다. 자동 검증 상태는 `AUTOMATED_CHECKS_PASSED`이며, 별도의 사람 검토가 여전히 필요하다.

출처:

- [The GitHub Blog — How GitHub Copilot Fusion can save energy on coding agent tasks](https://blog.github.com/ai-and-ml/github-copilot/how-github-copilot-fusion-can-save-energy-on-coding-agent-tasks/)
- [GitHub Docs — About GitHub Copilot Fusion](https://docs.github.com/en/copilot/concepts/models/copilot-fusion)

## 저장, 미리보기 및 내보내기

- DB 재조회에서 게시글, SEO 설명, 태그, 출처 2건, 검토 상태, 미게시 상태를 확인했다.
- 게시글 이력은 생성 및 편집 2건이다.
- 애플리케이션 미리보기/내보내기 함수 검증: Markdown 제목 렌더링, HTML `text/html` 응답, 제목/SEO 메타, 공식 출처 footer, Markdown 출처 footer를 확인했다.
- Markdown 렌더러 검사에서 HTML 태그와 `javascript:` 링크가 실행 가능한 출력으로 나오지 않았고, 표 렌더링도 확인했다.
- 비인증 preview API는 `401`, 비인증 HTML export 화면 경로는 로그인으로 `303` redirect 됐다.
- **실제 브라우저 화면, 편집 화면 조작, 브라우저 다운로드는 검증하지 못했다.** 분리 브라우저 호스트가 `unavailable`을 반환했고, 기존 Chrome 탭은 변경하지 않았다. 함수 수준 내보내기 확인을 브라우저 실검증으로 간주하지 않는다.

## 검증

- Pytest: `50 passed` (임시 격리 Docker 컨테이너, 테스트용 SQLite, 프로젝트 `.env` 및 운영 DB 미연결)
- Ruff: `All checks passed`
- pip-audit 2.10.1: 잠금 파일에서 알려진 취약점 없음
- Gitleaks: 로컬 Git history 12 commits 검사, 누출 없음 (`--redact`)
- Trivy: 실행 중인 `blogpilot-app:latest` 이미지 아카이브 검사, High/Critical 취약점 없음
- Health/Readiness/API system status: 정상. 시스템 응답에 AI provider `disabled`, 외부 AI 비활성, 예약 생성 비활성, 자동 발행 비활성이 표시됨.
- Docker 보안 설정 유지: loopback `127.0.0.1:8091` 바인딩, read-only root filesystem, non-root 사용자, 메모리 512 MiB, CPU 1개, PID 100 제한, 모든 Linux capability drop, `no-new-privileges`, DB named volume만 연결. Docker socket은 연결하지 않음.

## 남은 미검증 항목 및 Git 상태

- 브라우저 호스트 장애로 실제 관리자 로그인 화면에서 미리보기와 HTML 파일 다운로드를 검증하지 못했다. 이 화면 검증은 별도 브라우저 연결이 복구된 뒤 필요하다.
- Codex 구독 사용량 및 추가 과금 설정은 사용자가 직접 확인했다고 답변했다. 계정의 결제 화면을 이 환경에서 독립적으로 확인하지 않았다.
- 실제 Codex 요청은 한 번 수행했다. 재실행, 추가 AI 호출, 무인 예약, 외부 발행은 수행하지 않았다.
- PublicHub 및 운영 서버는 접근·변경·배포하지 않았다.
- 현재 단계에서 소스 코드/이미지 변경은 없다. 이 보고서 외의 애플리케이션 변경은 만들지 않았다. GitHub Actions는 push를 하지 않아 실행하지 않았다.
- 이 보고서는 로컬 `feature/phase-5-automation` 브랜치에만 기록한다. 원격 push 및 main 병합은 수행하지 않는다.
