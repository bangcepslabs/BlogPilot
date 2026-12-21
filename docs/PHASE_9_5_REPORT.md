# Phase 9-5 장애 복구 및 HomePilot 관제 연동 준비

기준 `9d1703e`, 브랜치 `feature/phase-9-autonomous-pipeline`.

## 구현 및 API

`0013_operational_events`는 중복 키, 장애 유형, INFO/WARNING/ERROR/CRITICAL, 관련 작업 ID, OPEN/RESOLVED 상태와 UTC 시각을 저장한다. `record_event()`는 event key당 하나의 이벤트만 남긴다. 해결 이벤트는 보관정책 함수로 정리할 수 있다. AlertSink 인터페이스를 두었으며 현재 외부 메시지를 전송하지 않는다.

`GET /api/v1/monitoring/status`는 인증 없이 호출 가능한 읽기 전용 응답이다. service/database/version/uptime_seconds, 기존 안전 operations 요약, 최대 50개 미해결 이벤트, 관리자 조치 필요 여부를 반환한다. 응답에는 게시글 본문, 프롬프트, 토큰, 비밀번호, 쿠키, 브라우저 프로필이 없다. 이벤트 목록 및 해결 확인은 관리자 세션 API로 제공한다.

응답 예시:

```json
{
  "service": "ok",
  "database": "ok",
  "version": "0.1.0",
  "uptime_seconds": 3600,
  "operations": {
    "worker_status": "offline",
    "publisher_status": "OFFLINE",
    "pending_jobs": 0,
    "automatic_publication": false
  },
  "events": [
    {"type":"CODEX_AUTH_EXPIRED","severity":"ERROR","status":"OPEN","related_job_id":12}
  ],
  "admin_action_required": true
}
```

## 검증과 한계

Pytest, 보안 검사 및 CI 결과를 아래에 채운다. DB 복원 기반 프로세스 재시작, 실제 worker 장애/인증 만료 유도, 반복 장애 자동 중지, 예약 누락 감지 및 운영 이벤트의 모든 유형 자동 생성은 통합하지 않았고 미검증/후속 작업으로 남긴다. 기존 AI 및 publication 작업은 재시작 후 재시도하지 않는 기존 정책을 보존한다. HomePilot, PublicHub, Immich, Ubuntu 운영 환경은 변경하지 않았다.

## 검증 결과

- 격리 Docker: Pytest **178 passed**, Ruff 통과, Compose 설정 통과.
- `pip-audit` 두 lock 파일: 알려진 취약점 없음. Gitleaks: 51개 커밋 검사에서 유출 없음. 최종 이미지 Trivy: High/Critical 0건.
- 테스트는 SQLite fixture와 Mock 상태를 사용했다. 운영 DB 복원, 실제 Worker/Publisher 중단, 예약 누락 시나리오, 반복 장애 자동 일시 중지 및 실제 HomePilot 연결은 검증하지 않았다. 현재 구현은 이벤트 저장/중복 키 제한/관리자 해결 기록과 상태 관제 API이며 모든 장애 유형의 자동 감지기가 아니다.
- 실제 AI 요청, Tistory 발행, Ubuntu 배포 및 다른 프로젝트 변경은 없다.

GitHub Actions push run [50747404239](https://github.com/bangcepslabs/BlogPilot/actions/runs/50747404239) completed successfully. It passed history Gitleaks, both pip-audit checks, Ruff, Linux entrypoint, Pytest, Compose, Docker build, and Trivy. Only the existing pinned actions Node.js deprecation notice appeared. Commit `954c0e34a357a6f2a1382cfd3f04650104324ba6` is on the feature branch.
