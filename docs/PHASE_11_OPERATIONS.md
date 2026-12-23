# Phase 11 운영 설정 및 검증

## 기본 상태

- 발행 모드: `MANUAL`
- 자동 Tistory 저장/공개 발행: 꺼짐
- 자동 생성 및 Codex queue: 꺼짐. ChatGPT 계정의 사용 범위/한도를 관리자가 확인한 뒤에만 별도 켠다.
- 공개 게시 무인 승인: 꺼짐
- 관리자 승인 및 사실 원문 대조: 유지
- AI 이미지: 사용 안 함

초기 권장 일정은 RSS 06:00/18:00, 생성 09:00 (Asia/Seoul), 일일 생성/발행 각각 1건, 소재 점수 70 이상, 72시간 소재 범위다. 사용량 고갈/인증 만료를 확인하면 자동으로 추가 재요청하지 않고 중지한다. OpenAI 설정의 Usage에서 잔여량 및 초기화 시각을 직접 확인한다. 계정에 표시되는 한도는 모델/플랜에 따라 달라질 수 있다.

## 검증된 실행 경계

Playwright 자동 제출 경로는 `APP_ENV=test`, loopback `/mock-editor`, fixture marker가 함께 있어야 시작한다. 실제 `*.tistory.com`은 자동 제출 대상이 아니다. fixture에서 공개/비공개 상태는 `SIMULATED_*`로 DB에 기록하고, `PUBLISHED`로 기록하지 않는다. 운영 publisher는 공식 편집기에 제목/본문 및 가능한 메타데이터를 입력하고 관리자가 최종 저장·발행을 판단하는 기존 절차를 유지한다.

최종 버튼 이후 응답이 끊기면 자동 재시도하지 않는다. Tistory 편집기와 게시글 목록을 관리자가 확인하고 결과를 수동으로 대조한다. 로그인 만료, CAPTCHA 또는 추가 인증은 자동으로 해결하지 않는다.

## Ubuntu NAS 향후 적용

이 문서에는 NAS 접속/배포 명령을 실행하지 않는다. 운영 배포 승인 후 기존 백업 가이드와 release 절차를 먼저 수행하고, `feature/phase-11-auto-publication` 변경 및 migration을 검토한다. 기존 Chromium Sandbox, AppArmor 및 게시자 서비스 격리를 계속 사용한다. 자동 발행은 Tistory의 명확한 허용 근거 및 별도 운영 승인이 확인될 때까지 켜지 않는다.
