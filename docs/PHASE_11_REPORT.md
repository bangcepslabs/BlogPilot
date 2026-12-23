# Phase 11 구현 결과 및 검증 보고서

## 범위

작업 브랜치 `feature/phase-11-auto-publication`은 시작 당시 최신 `origin/main`에서 분기했다. 티스토리 공식 약관과 운영정책은 브라우저 UI 자동 발행을 명시적으로 허용하거나 금지하지 않아, 실제 자동 발행은 활성화하지 않았다. 기존 수동 발행/관리자 확인 흐름을 유지하면서 격리 loopback fixture에서 최종 단계와 결과 기록을 검증한다.

## 구현

- 발행 모드 `MANUAL`, `AUTO_PRIVATE`, `AUTO_PUBLIC` 식별자를 추가했다. 자동 모드는 테스트 fixture 전용이며 운영 Tistory URL에서는 거부된다.
- fixture 결과를 `SIMULATED_PRIVATE_REGISTERED`, `SIMULATED_PUBLIC_PUBLISHED`로 DB에 기록한다. 기존 `PUBLISHED`는 관리자 확인된 실제 공개 URL 전용이다.
- 모의 발행은 제목/본문/분류/태그 readback, 완료, 비공개/공개 분기, 결과 URL 및 제목 확인을 수행한다. 공개 모드는 fixture 공개 페이지 접근도 확인한다.
- 최종 클릭 후 결과가 불확실하거나 실패하면 재시도하지 않고 불확실 오류로 남긴다. 로그인/CAPTCHA/추가 인증 감지 시 중단한다.
- 권장 본문 길이 1,500~3,000자 밖은 차단 사유에서 경고로 이동했다. 사실 주장 불일치, 출처 누락, 중복 및 기존 필수 품질 검사는 차단을 유지한다.
- 편집 저장 뒤 이전 공식 출처 근거가 현재 citation과 일치할 때 검사를 다시 수행한다. 새 결과에는 원고 SHA-256을 저장하며 편집 화면에서 검사 대상 원고 일치 여부를 표시한다. 사실 대조 확인 시각은 편집 시 지운다.

## 정책 및 사용량

[티스토리 이용약관](https://www.tistory.com/info/contract)과 [운영정책](https://www.tistory.com/info/policy)을 2026-12-23 확인했다. 운영정책은 스팸 게시 등 금지 행위를 규정하지만, 본 작업에서 확인한 문구는 Playwright 자동 발행을 명시적으로 다루지 않는다. 공식적인 허용 근거가 확보될 때까지 라이브 최종 발행을 켜지 않는다.

[OpenAI Codex ChatGPT 플랜 안내](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan)는 플랜별 사용 한도가 다르다고 안내하고, [공유 사용량 문서](https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-shared-usage-limits)는 ChatGPT와 Codex 사용량 공유와 설정의 Usage 화면 확인을 안내한다. 남은 한도나 계정별 과금 상태는 이 저장소에서 조회하지 않는다. 한도 도달 시 Worker가 멈추며 유료 API, 크레딧 구매, 자동 결제는 설정하지 않는다.

초기 운영 권장값은 06:00/18:00 KST RSS, 09:00 KST 생성, 하루 생성 1건/발행 1건, 점수 70 이상, 최근 72시간, 중복 소재 제외, 관리자 승인 기본 활성, AI 이미지 비활성이다. 기존 scheduler가 이 값을 모두 강제 적용하도록 활성화한 것은 아니며, 관리자 설정 및 별도 운영 절차가 필요하다. 예약 AI 생성과 게시 자동화는 기본 비활성 상태다.

## 검증 결과

- 기존 전체 suite: 최초 실행 190 passed (Phase 11 변경 전 baseline).
- 변경 suite: 196 passed (전용 Phase 11 테스트 6개 포함), Python 3.12 기존 테스트 이미지에서 실행.
- 테스트는 네트워크를 차단한 disposable 컨테이너를 사용하며 OS/기존 서비스 리소스는 변경하지 않았다.
- Docker runtime 이미지 `blogpilot:phase11-verification` 빌드 성공, 이미지 크기 52,979,460 bytes.
- Compose `config`는 compose 파일이 요구하는 ignored `.env`가 worktree에 없어 실행되지 않았다. `.env.example`은 읽기 전용이라 `.env` 검증 파일을 만들지 않았다.
- Ruff 전체 검사에서 Windows bind mount가 기존 tracked Python 파일도 executable로 전달해 EXE002 86건을 보고했다. EXE002를 제외한 나머지 검사 규칙은 통과했다. Git 인덱스 mode는 기존 파일 100644로 확인했다.
- Gitleaks, 두 pip-audit, Compose, Trivy, GitHub Actions는 미실행이다. Browser fixture는 Pytest 안에서 private/public 분기, loopback 격리, 공개 페이지 제목 확인, 원고 재검증, 중복 결과 차단을 검사했다.
- Ubuntu NAS, 실제 Tistory 로그인/게시, 공개/비공개 등록, Codex 실제 사용은 검증하지 않았다.

## 배포 경계

NAS 명령은 승인 전 실행하지 않는다. 검증 후 운영 반영이 별도로 승인되면 담당 관리자가 현재 백업·배포 절차에 따라 소스와 migration을 검토한 뒤 배포한다. 자동 발행은 정책 허용 확인, 운영 보안 검토, 관리자 별도 승인이 모두 있기 전에는 활성화하지 않는다.
