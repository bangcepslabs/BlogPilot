# Phase 3 완료 보고서

**작업일:** 2026-12-16

**브랜치:** `feature/phase-3-content-generation`

**결과:** 로컬 개발 검증 및 GitHub 백업 완료. 구현 커밋 `b52cf6667b399b31d5335b0fea6ce821fa84363e`의 GitHub Actions가 성공했다.

## 구현 및 검증 결과

### 공식 소재 수집

7개 출처의 공식 RSS/Atom 피드를 구현하고 실제 HTTPS 요청으로 확인했다. 앱의 `blogpilot_data` SQLite 볼륨에 소재 91건이 저장되었다.

| 출처 | 피드 | 저장 건수 |
|---|---|---:|
| Microsoft Security | `https://www.microsoft.com/en-us/security/blog/feed/` | 9 |
| KISA 보호나라 | `https://www.boho.or.kr/kr/rss.do?bbsId=B0000133` | 10 |
| GitHub Blog | `https://github.blog/feed/` | 10 |
| Docker Blog | `https://www.docker.com/blog/feed/` | 10 |
| Ubuntu Blog | `https://ubuntu.com/blog/feed` | 12 |
| OpenAI News | `https://openai.com/news/rss.xml` | 20 |
| Python Insider | `https://blog.python.org/rss.xml` | 20 |
| **합계** |  | **91** |

12건은 수집 시점 기준 최근 72시간 이내였다. 원본 URL 고유 제약 및 중복 검사를 적용했다. 실제 앱에서 바로 이어 실행한 재수집 요청은 5분 호출 제한으로 7개 피드 모두 건너뛰었고 새 요청이나 중복 레코드는 발생하지 않았다. KISA RSS 안내와 Python 블로그 피드 안내도 공식 사이트에서 확인했다.

수집기는 요청 시간 제한, 응답 크기 제한, 리다이렉트 제한, 출처별 호스트 허용 목록을 사용한다. HTML 텍스트는 자료로만 처리하며 지시문으로 실행하지 않는다. 생성 요청 전에 선택된 공식 페이지를 다시 확인하고, 출처 호스트를 벗어나는 리다이렉트는 거부한다.

### 콘텐츠 생성 및 관리자 검토

소재 선택 후 공식 출처 재확인, 프롬프트 저장, 호스트 CLI 수동 인계, 구조화된 응답 검증, SQLite 저장으로 이어지는 경로를 구현했다. 앱 컨테이너는 Codex를 실행하지 않으며 Docker socket이나 인증정보를 공유하지 않는다. 생성 요청은 `AWAITING_HOST_CLI` 상태로만 생성되고 운영자 실행이 있어야 진행된다. 예약 및 자동 생성은 비활성 상태다.

Mock Provider 기반 전체 파이프라인 테스트를 통과했다. 버전·날짜·CVE·URL 비교에 문제가 있으면 `NEEDS_REVIEW`로 표시하고, 자동 검사가 성공해도 글은 승인 전까지 `REVIEW_PENDING`이다.

Phase 2의 FastAPI Health Check Markdown 초안 1건을 수동 저장 API로 SQLite에 저장하고 재조회했다. 제목, 본문, 공식 FastAPI 출처 4개가 보존됐고 상태는 `REVIEW_PENDING` / `MANUAL_REVIEW_REQUIRED`다. Chrome에서 대시보드와 게시글 미리보기를 직접 열어 확인했다. 화면에는 소재 목록, 서비스·DB 정상 상태, AI 비활성, 스케줄러 비활성, 자동 게시 비활성이 표시됐다. 실제 새 Codex 생성 요청은 하지 않았다.

### 앱·API·테스트

| 점검 | 결과 |
|---|---|
| 실행 이미지 Python | 3.12.16 |
| `blogpilot_app` | 실행 중, `healthy`, 재시작 0회 |
| 포트 | `127.0.0.1:8091`에만 바인딩 |
| `/` | HTTP 200 |
| `/health` | HTTP 200, `status=ok` |
| `/ready` | HTTP 200, `database=ok` |
| `/api/v1/system/status` | HTTP 200, AI `disabled`, scheduler·auto publish·external AI 모두 `false` |
| `/articles` 및 `/articles/1` | HTTP 200 |
| SQLite 영속 데이터 | 소재 91건, 검토 대기 글 1건 확인 |
| Pytest | **40 passed** (Python 3.12.16, 네트워크 차단 테스트 컨테이너) |
| Ruff | **All checks passed** (동일 Python 3.12 이미지, 읽기 전용 원본을 임시 작업 사본으로 검사) |

일반 앱 컨테이너는 이미지에 테스트 파일을 포함하지 않고 루트 파일시스템도 읽기 전용이므로, 테스트는 Python 3.12 앱 이미지 기반의 일회성 컨테이너에서 프로젝트 테스트 디렉터리를 임시 사본으로 복사해 수행했다. 네트워크는 차단했고 테스트 사본과 컨테이너는 종료 시 폐기했다. `git diff --check`도 오류 없이 완료했다.

## 보안 검사

- `pip-audit`: 의존성 잠금 파일에 알려진 취약점 없음.
- Trivy: 갱신된 취약점 DB로 `blogpilot:phase3-local-check` 태그는 취약점 0건이었다. 로컬 `blogpilot-app` 이미지를 별도 scanner 컨테이너가 직접 찾지 못해 Docker socket 없이 로컬 재검사는 중단했다. 대신 GitHub Actions가 구현 커밋의 Docker 이미지를 새로 빌드해 Trivy High/Critical 실패 기준을 포함한 전체 CI를 성공적으로 통과했다. **로컬에서 실행 중인 이미지 자체를 직접 재검사한 결과는 미검증**으로 구분한다.
- Gitleaks: 작업 트리 검사에서 비밀정보 탐지 없음.
- 실제 `.env`는 Git ignore 대상이며, `.env.example`에는 실비밀정보가 없다.
- compose 설정은 `blogpilot` 프로젝트, `blogpilot_app`, `blogpilot_net`, `blogpilot_data`만 사용한다. CPU 1개, 메모리 512 MiB, PID 100, 로그 10 MiB × 3, read-only root FS, `no-new-privileges`, capability drop을 유지한다. Docker socket, privileged 모드, host network는 사용하지 않는다.
- 외부 공개 인증 기능은 없다. 관리자 UI는 loopback 바인딩에서만 접근해야 한다.
- 검사 범위는 로컬 개발 이미지와 현재 의존성 기준이며 Ubuntu 운영 환경 보안 검증을 뜻하지 않는다.

## Phase 2 이력 및 GitHub CI

Phase 2 변경은 아래 커밋으로 `feature/phase-2-siwc-auth`에 push됐다. 첫 CI 실행에서 Ruff 설치 누락, 다음 실행에서 import 정렬 오류가 발견돼 수정했고 최종 실행이 통과했다.

- `f235b58` — Codex CLI provider 및 Phase 2 조사
- `cc695c5` — CI에 Ruff 설치
- `08ff1ca` — 모델 import 정렬
- 최종 GitHub Actions 실행: [49572782684](https://github.com/bangcepslabs/BlogPilot/actions/runs/49572782684) — 성공

Phase 3 소스·테스트·보고서·인수인계 문서는 구현 커밋 `b52cf6667b399b31d5335b0fea6ce821fa84363e`로 `feature/phase-3-content-generation`에 push했다. 해당 브랜치의 Actions 실행 [49584369764](https://github.com/bangcepslabs/BlogPilot/actions/runs/49584369764)은 2026-12-15에 성공했다. CI에서 Ruff, 40개 테스트, pip-audit, Compose 설정, Docker 이미지 빌드, Trivy High/Critical gate가 수행됐다. `main` 병합은 하지 않았다.

## 영향 및 호출 수

- PublicHub 리소스는 이 작업에서 변경하지 않았다. 현재 확인 가능한 로컬 Docker context에서 BlogPilot만 대상으로 빌드·실행했고, PublicHub가 다른 context나 서버에서 운영되는지까지 확인한 것은 아니다.
- 이번 Phase 3의 실제 AI 추론 요청: **0회**. Phase 2에서 보고된 수동 Codex 호출 1회 외에 추가 호출은 없다.
- Tistory 로그인 및 실제 게시: **0회**.
- 운영 서버 배포 및 Phase 3 커밋·push: **0회**.

## 남은 문제와 다음 단계

- 현재 호스트 CLI 인계는 별도 수동 명령 실행 방식이다. 관리자 페이지의 생성 요청은 실제 생성으로 오해하지 않도록 호스트 수동 실행 대기 상태를 표시한다.
- 실제 Codex를 이용한 Phase 3 생성은 의도적으로 미실행이다. Mock 기반 파이프라인과 저장을 검증했을 뿐 생성 문서의 의미상 정확성을 실제 사례로 확인하지 않았다.
- 앱에는 관리자 인증이 아직 없다. 포트를 외부에 공개하지 말아야 한다.
- 구현 커밋 CI는 통과했다. 이후 보고서의 커밋/CI 결과 갱신은 문서 전용 후속 커밋으로 기록한다.
- 현재 실행 중인 로컬 `blogpilot-app` 이미지의 독립 Trivy 검사는 미검증이다. CI는 구현 커밋으로 재빌드한 이미지를 Trivy 검사해 High/Critical gate를 통과했다.
- 91개 피드 항목의 의미 정확성을 사람이 하나씩 검수하지 않았다. 자동 비교는 검토 보조이며 사실 확인을 대체하지 않는다.

따라서 **Phase 3 로컬 개발 기능 및 검증은 완료**했으나, AI 기반 실제 생성·관리자 인증·CI·운영 배포는 미완료다. 운영 준비나 자동 게시 완료로 해석해서는 안 된다.
