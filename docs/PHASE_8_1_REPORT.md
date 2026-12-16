# BlogPilot Phase 8-1 보고서 — 티스토리 Publisher

## 기준 및 정책 조사

- 시작 커밋: `cbfee1284b9236c390175560dad73a5d390e9664` (`feature/phase-7-autonomous-worker`)
- 작업 브랜치: `feature/phase-8-tistory-publisher`
- 티스토리는 2023년 공식 Open API 종료 안내에서 API 기반 글 작성·수정 종료와 공식 에디터 직접 관리를 알린다.
- 티스토리의 2025년 서비스 양도 공지는 2025-12-01부터 AXZ가 서비스를 운영하고 Daum 약관이 적용되며, 티스토리 운영정책이 개별 기능의 세부 기준이라고 안내한다.
- 확인한 Daum 약관/운영정책 및 티스토리 운영정책에는 Playwright/브라우저 자동 입력·발행을 명시적으로 허용한다는 근거가 없다. 이는 금지라고 단정하는 뜻은 아니며, 확인 가능한 공식 근거가 없는 현재는 Mock 및 수동 복사 Publisher까지만 구현한다. 로그인 자동화나 원격 입력/게시를 하지 않는다.
- 참고: [Open API 종료 공지](https://notice.tistory.com/2664), [서비스 양도 및 약관 개정 공지](https://notice.tistory.com/2695), [티스토리 운영정책](https://www.tistory.com/m/info/policy), [Daum 이용약관](https://policy.daum.net/policy/info), [Daum 운영정책](https://policy.daum.net/policy/oppolicy)

## 구현

- `Publisher` 인터페이스와 `ManualPublisher`, 테스트용 `MockPublisher`를 추가했다. 수동 Publisher는 공식 티스토리 요청 없이 제목·카테고리·태그 및 안전한 Markdown HTML을 준비한다.
- 관리자 승인과 별도로 `fact_checked_at`을 저장한다. 자동 형식 검증은 팩트체크로 보지 않으며 관리자가 공식 출처와 핵심 사실을 대조했다고 직접 확인해야 작성 준비가 가능하다.
- 서식 포함 `text/html`/`text/plain` 본문 복사, 제목·카테고리·태그 복사, 공식 Tistory 도메인 링크, 게시 전 미리보기를 제공한다. 카테고리는 외부 블로그 설정마다 다르므로 편집기에서 직접 선택한다.
- migration `0007_tistory_publisher`는 fact-check 시간, 실제 게시 URL, 게시 이력 시간만 추가한다. 기존 상태와 글 데이터는 유지한다.
- 발행 상태는 편집 승인 상태와 별도로 기록한다. 공개 URL을 확인하기 전에는 `PUBLISHED`로 설정하지 않는다. 실패 상태는 수동 중복 확인 후에만 재준비할 수 있고, 결과 불명확 상태는 자동 재발행하지 않는다.
- 제목 중복 가능성은 경고로 보여준다. 콘텐츠/URL의 XSS 처리는 기존 안전 Markdown 렌더러 및 링크 제한을 재사용한다.
- 운영 가이드: [수동 티스토리 Publisher 운영 가이드](TISTORY_PUBLISHING.md)

## 검증 결과

- 전체 Pytest: **108 passed** (Python 3.12.16 Alpine 격리 컨테이너). 기존 95개 회귀 테스트를 유지하고 신규 Publisher 테스트 13개를 추가했다.
- 신규 테스트: safe HTML의 제목/굵게/표/코드/링크/XSS 처리, 승인 및 별도 fact-check 게이트, 수동/Mock 준비, 중복 title/URL/LegacyPost 경고·차단, 승인되지 않은 접근 및 CSRF 차단, 결과 URL 검증, 불명확 상태의 재발행 차단, 수정 시 fact-check 무효화, migration 후 기존 row 보존.
- Ruff: `app tests migrations` 통과. Windows Docker Desktop의 `docker cp`가 복사 파일에 실행 비트를 붙여 임시 컨테이너에서 Python 소스 모드를 정규화한 후 기본 Ruff 검사를 실행했다.
- Python `compileall` 통과. `docker compose config --quiet` 통과. 운영 컨테이너나 DB는 실행/변경하지 않았다.
- `pip-audit -r requirements.lock`: 알려진 취약점 없음.
- 앱 이미지 `blogpilot:phase81-check` 빌드 성공. pinned Trivy로 이미지 아카이브의 취약점을 검사했고 High/Critical 0건이었다.
- 로컬 Gitleaks는 Docker Desktop의 `G:` bind mount 제약 때문에 실행하지 않았다. [GitHub Actions run 49826777030](https://github.com/bangcepslabs/BlogPilot/actions/runs/49826777030)에서 pinned Gitleaks history scan이 성공했다.
- GitHub Actions는 Gitleaks, pip-audit, Ruff, Linux worker 검사, Pytest, Compose, Docker build 및 Trivy 전체 통과했다. checkout/setup-python action의 Node.js 20 deprecation annotation만 표시됐고 job 실패는 없었다.

## 제한 및 미검증

- 실제 티스토리 로그인, 카카오 추가 인증, 티스토리 편집기 붙여넣기, 발행, 공개 URL 저장은 수행하지 않았다.
- Playwright Publisher는 공식 허용 범위가 확인되지 않아 구현하지 않았다.
- 실제 브라우저 clipboard 호환성과 Tistory Basic mode 서식 보존은 미검증이며 사용자 직접 확인이 필요하다.
- 실제 Codex 추론 0회. 추가 결제, AI 이미지, Tistory 발행, Ubuntu 배포/DB 변경, PublicHub/Immich 변경은 없다.
