# Phase 9-2 자동 원문 대조 및 콘텐츠 품질 검사

기준: `feature/phase-9-autonomous-pipeline` / `1114648` (2026-12-21). 이 변경은 운영 서버와 기존 DB에 배포하지 않았다.

## 구현

- 생성 요청 등록 시 허용된 공식 호스트의 HTTPS 원문을 최대 4회 리다이렉트, 1.5 MB 응답, 8,000자 추출, 호출별 timeout으로 읽는다. 외부 페이지 내용은 생성 프롬프트에서 명령이 아닌 데이터로 취급한다. 원문 요청이 실패하면 작업을 만들지 않는다.
- 생성 완료 시 RSS 요약을 사실 근거에서 제외하고 요청 시 저장한 공식 원문 발췌만으로 버전, 발표 날짜, CVE, 숫자와 단위를 대조한다. 원문에서 발견한 식별자와 발견하지 못한 식별자를 각각 저장한다. 발췌에 없는 값은 수동 검토 대상으로 남긴다.
- 본문 길이, SEO 제목·설명, 소제목, 목록·표·코드 변환, 키워드 반복, 문체, 카테고리·태그, 출처 중복, 기존 게시글 제목 유사성을 규칙으로 점검한다. 길이는 권장 기준이며 분량 채우기를 위해 글을 자동으로 늘리지 않는다.
- `ValidationResult`에 방법, 검사 시각, 공식 URL·발췌, 확인/미확인 식별자, 사실·품질·인용 문제를 JSON으로 기록한다. 관리자 편집 화면은 원문 근거와 검사 문제를 표시한다. 기존 `fact_checked_at`은 관리자가 실제 원문을 대조했다는 별도 기록으로 유지한다. 글을 수정하면 자동 결과는 과거 이력으로 남고 현재 상태는 수동 재검토로 바뀐다.
- `NEEDS_REVIEW` 등 명시적 실패 상태의 글은 관리자 승인·수동 원문 확인을 받아도 발행 준비 및 직접 에디터 대기열 연결을 차단한다. 과거 게시글의 다른 상태값은 호환성을 위해 유지한다.

## 검증

- 격리 Docker 테스트: Pytest **171 passed** (기존 162 + 신규 9), Python 3.12. 신규 fixture는 정상 공식 원문, 허위 CVE·버전·날짜·수치, 중복 출처 및 원문 URL, 원문 접근 실패, 외부 문서의 악성 지시문, 과장, 유사 기존 글, 발행 차단 및 관리자 화면 XSS 이스케이프를 확인한다.
- Ruff: 통과. `pip-audit` 두 lock 파일: 알려진 취약점 0건. Docker Compose 설정: 통과. 최종 앱 이미지 빌드: 통과. Trivy 최종 이미지 아카이브 검사: High/Critical 0건. Gitleaks 기존 45개 커밋 검사: 유출 없음.
- 실제 공식 사이트의 모든 페이지 구조, 의미론적 문장 팩트체크, 최신 출처의 누락 없는 수집, 실제 계정/티스토리 에디터, 운영 DB 마이그레이션은 이번 fixture 기반 검사에서 검증하지 않았다. 식별자 일치는 문장 전체의 사실 확인이 아니다. 사람의 원문 확인과 게시 승인 보호가 계속 필요하다.
- 실제 AI 추론 0회, Tistory 저장·공개 발행 0회, Ubuntu 배포 0회. PublicHub 및 Immich는 변경하지 않았다.

## Git 및 CI

- Commit `7588e5e10e870135330cc572501b9d04fe5a84c4`를 `feature/phase-9-autonomous-pipeline`에 push했다. main 병합 및 Ubuntu 배포는 하지 않았다.
- GitHub Actions push run [50725703198](https://github.com/bangcepslabs/BlogPilot/actions/runs/50725703198)이 통과했다. Gitleaks, 두 pip-audit, Ruff, Linux entrypoint, Pytest, Compose, Docker build, Trivy 검사가 모두 성공했다.
- Actions에서 pinned checkout/setup-python에 Node.js 20 deprecation 안내가 표시됐으나 검증 job은 성공했다.
