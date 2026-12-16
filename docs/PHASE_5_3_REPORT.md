# BlogPilot Phase 5-3 — 티스토리 사용성 및 콘텐츠 품질 개선

## 범위와 기준선

- 작업 경로: `G:\Bang\BlogPilot`
- 브랜치: `feature/phase-5-automation`
- 기준 커밋: `297fb2f50bcadebfb8970a763ee81fbff32fabe1`
- 기존 테스트: 58개
- 실제 AI 추론 호출: **0회**
- DB 스키마 변경, 자동 발행, 예약 생성, 추가 결제, PublicHub 변경, 운영 배포: 없음

## 편집기 및 복사

게시글 편집기 도구 모음에 티스토리 본문 복사를 추가했다. 편집 중인 최신 본문과 출처 값을 서버 preview API로 보내 기존 Markdown 정제기로 다시 렌더링한 뒤 `ClipboardItem`에 `text/html`과 `text/plain`을 함께 넣어 `navigator.clipboard.write()`를 호출한다. HTML 태그를 일반 문자열로 넣지 않고 브라우저가 HTML 형식 클립보드 항목으로 받도록 구성했다. 제목·태그·SEO 설명은 개별 복사 버튼으로 분리했다. 기존 HTML 파일과 Markdown 파일 다운로드는 유지했다.

HTML 소스 복사 버튼은 저장된 DB 값 대신 현재 편집 폼 값으로 안전한 HTML을 만든다. 제목·설명은 HTML escape하고 Markdown 본문은 기존 sanitizer를 사용하며, 출처는 안전한 HTTPS 링크만 링크로 변환한다. 서버 preview/export 요청은 관리자 인증과 CSRF 검사를 거친다. Markdown 본문이나 최신 편집 내용은 복사 API에서 DB에 저장하지 않는다.

ClipboardItem 또는 브라우저 Clipboard API가 없거나 권한이 거부되면 미리보기 내용을 선택하고 Ctrl+C로 직접 복사하도록 안내한다. HTML 소스 복사에 실패하면 안전하게 렌더링된 소스 텍스트를 선택해 수동 복사할 수 있다. 화면에 미저장 변경 상태와 성공/오류 알림을 표시한다.

편집/미리보기 영역을 각자 스크롤할 수 있게 하고, 미리보기 전체 화면, 화면 상단에 고정되는 저장·복사 도구 모음, 작은 화면에서 세로 배치되는 반응형 레이아웃을 적용했다. 게시글 검토·발행·자동검증과 생성 작업 상태를 한국어로 표시하고, API/DB의 기존 영문 상태 값은 유지했다. 날짜 표시는 기존 KST 포맷을 유지했다.

## 생성 프롬프트

제공된 최신 공식 자료 안에서 사실을 확인하고 확인 한계를 설명하도록 했다. SEO 제목, 이슈 도입, 핵심 요약, 명확한 소제목, 짧은 문단, 개발자 활용 및 주의점, 결론, 하단 공식 출처를 요청한다. 근거에 비교 가능한 데이터가 있을 때만 표를 사용하고, 출처 없는 표·수치·주장을 만들지 않도록 했다. 추정치와 측정값을 구분하고 굵은 글씨와 이미지를 불필요하게 쓰지 않도록 했다.

이 프롬프트와 자동 형식 검사는 실제 팩트체크를 보증하지 않는다. 게시글의 버전, 날짜, CVE 및 핵심 사실은 관리자가 공식 원문과 대조해야 한다.

## 검증 결과

- Pytest: **61 passed**. 기존 58개를 유지하고 미저장 preview/export API의 최신 값 및 비저장 동작, XSS/위험 링크 정제, 편집기 복사 UI 표시, 한국어 상태와 API 값 호환성, preview API CSRF, 콘텐츠 프롬프트 기준 테스트를 추가했다.
- Ruff: `ruff check app tests migrations` 통과.
- pip-audit 2.10.1: `requirements.lock`의 알려진 취약점 없음.
- Gitleaks: 로컬 기록 15커밋과 현재 코드/문서 작업 파일 모두 누출 없음. 실제 `.env`, SQLite 파일은 검사 입력 및 Git에서 제외했다.
- Trivy: 최종 `blogpilot-app` 이미지를 Docker 이미지 아카이브로 검사. Alpine OS 및 포함 Python 패키지의 High/Critical 취약점 0건, scanner 종료 코드 0.
- Docker Compose 설정과 앱 이미지 빌드 통과. 포트는 loopback `127.0.0.1:8091`; 기존 non-root, read-only root filesystem, 512 MiB, CPU 1, PID 100, capability drop, `no-new-privileges` 및 `blogpilot_data` named volume을 유지했다.
- GitHub Actions는 push 이후 결과를 기록한다.

## 로컬 DB 및 서비스

이미지 교체 전에 SQLite 온라인 백업 `local-artifacts/phase53-before.sqlite3`를 만들고 별도 복사본을 확인했다. 원본/백업 모두 `PRAGMA integrity_check = ok`, 소재 91건·게시글 1건·생성 작업 1건이다. 이 백업 파일은 `.gitignore` 대상이며 저장소에는 포함하지 않는다.

기존 `blogpilot_data` named volume을 그대로 사용했다. 이번 단계는 DB migration을 추가하지 않았다. 업그레이드 뒤 migration `0004_legacy_posts`, integrity `ok`, 소재 91건·게시글 1건·생성 작업 1건·기존 글 등록 0건이다. Copilot Fusion 게시글은 ID 1, `REVIEW_PENDING`, `NOT_PUBLISHED`로 보존됐다. `/health`, `/ready`, 비민감 system status API가 정상이며 AI provider, 스케줄러, 자동 발행은 비활성이다.

## 브라우저 및 Tistory 직접 확인

별도 in-app browser를 열어 실제 화면을 확인하려 했지만 CUA browser access host가 `unavailable`을 반환했다. 기존 Chrome 작업은 조작하지 않았다. 편집기와 API는 TestClient에서 검증했지만 **시각적 레이아웃과 실제 클립보드 동작은 브라우저에서 미검증**이다. **티스토리 기본모드에서 서식 포함 붙여넣기 결과도 미검증**이다.

사용자 직접 확인 절차:

1. `http://127.0.0.1:8091`에 로그인하고 게시글 편집 화면을 연다. 기존 글을 확인만 하려면 저장 버튼을 누르지 않는다.
2. 본문에 임시 소제목, 문단, 표, 코드 블록, HTTPS 링크를 입력한다. 미저장 표시와 미리보기가 갱신되는지 본다.
3. `티스토리 본문 복사`를 누르고 성공 알림을 확인한다. Clipboard API가 차단되면 미리보기 선택과 Ctrl+C 안내를 확인한다. 제목·태그·SEO 설명과 HTML 소스의 개별 복사 및 HTML/Markdown 다운로드도 각각 확인한다.
4. 전체 화면 미리보기와 작은 창의 세로 편집/미리보기 배치를 확인한다. 데이터 보존을 위해 임시 수정은 저장하지 않고 페이지를 새로 고쳐 원래 내용으로 돌아온다.
5. 실제 붙여넣기까지 확인하려면 사용자가 티스토리 기본모드의 임시 작성 화면에 붙여넣고 제목/문단/표/코드/링크 서식을 확인한다. 이 검증에서는 발행 버튼을 누르지 않는다.

## Git 및 남은 항목

- 구현 커밋 `91e1e20ad22a2e18d3026a652cf06b60d70614ff`를 `feature/phase-5-automation`에 push했다.
- GitHub Actions [CI 실행 49748300958](https://github.com/bangcepslabs/BlogPilot/actions/runs/49748300958)이 통과했다. 저장소 비밀정보 검사, pip-audit, Ruff, 전체 Pytest, Compose 설정, Docker 이미지 빌드 및 Trivy 검사가 모두 성공했다.
- CI 경고: `actions/checkout`과 `actions/setup-python`이 Node.js 20 기반이라는 GitHub의 향후 런타임 전환 알림이 표시됐다. 작업은 성공했고 기능 검증에는 영향이 없다.
- main 병합은 하지 않는다.
- 미검증: 실제 브라우저 화면 및 Clipboard API 실행, 티스토리 기본모드 붙여넣기 호환성. 사용자 직접 검증 절차를 위에 기록했다.
