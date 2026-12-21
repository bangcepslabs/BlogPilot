# Phase 9-4 발행 관리 및 결과 검증

기준 `82918c2`, 브랜치 `feature/phase-9-autonomous-pipeline`.

## 구현

- 공개 결과 상태 전이는 기존 PublicationStatus/PublicationLog를 재사용한다. PUBLISHED는 제한된 공개 페이지 확인 및 제목 일치가 성공한 경우만 기록한다. URL, 확인한 공개 제목, UTC 확인 시각을 별도 저장한다.
- 검증기는 HTTPS `*.tistory.com`만 허용하고 인증정보가 있는 URL, 포트 비표준 URL, 외부 도메인 리다이렉트를 거부한다. 리다이렉트 최대 4회, 타임아웃/응답 크기 제한, HTML content type을 적용한다. 로그인, 401/403, 404, 비공개·삭제 표현 및 제목 불일치는 성공 처리하지 않는다.
- URL 중복은 기존 Article/LegacyPost 검사와 유지한다. 결과 불명확 상태를 자동 재시도하지 않으며 공개 발행 자동화는 없다.

## 검증

Mock HTTP fixture로 공개 제목, SSRF URL, 로그인 페이지 및 기존 Publisher 결과 흐름을 검증한다. 실제 공개 URL과 실제 티스토리 페이지는 확인하지 않았다. CI/전체 테스트/보안 결과는 최종 push 후 추가 기록한다.

## 검사 결과 (2026-12-21)

Pytest **175 passed**. Mock HTTP fixture는 공개 페이지 제목 확인, 로그인 화면 거부 및 비-Tistory URL 거부를 확인했다. Ruff 최종 실행 결과는 아래 CI와 함께 기록한다. pip-audit 두 lock 파일은 취약점 없음, Compose 설정 통과. 이번 단계에서 실제 브라우저/티스토리 URL 요청은 하지 않았다. 상태 응답의 404, 로그인 제한 및 페이지 제목 fixture는 확인했으며 삭제/비공개 문구 및 외부 redirect fixture 조합은 추가로 남아 있다.

GitHub Actions push run [50741630996](https://github.com/bangcepslabs/BlogPilot/actions/runs/50741630996) passed: Gitleaks, both pip-audit lock files, Ruff, Linux entrypoint, Pytest, Compose, Docker build and Trivy. Only existing Node.js 20 deprecation annotations appeared. Final commit is `ebb9afb` on `feature/phase-9-autonomous-pipeline`; no main merge, real publication or Ubuntu deployment occurred.
