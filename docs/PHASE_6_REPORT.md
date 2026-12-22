# Phase 6 운영 환경 검증 기록

## 범위와 근거

아래 Ubuntu 환경 및 실운영 검증 결과는 운영자가 2026-12-16에 제공한 기록이다. 이번 개발 세션에서는 Ubuntu 호스트에 접속하거나 결과를 독립 재현하지 않았다. 이 보고서는 제공된 결과와 미검증 항목을 분리해 보존한다.

## 운영 환경

- OS / 하드웨어: Ubuntu 26.04.1 LTS, Intel i7-8700, RAM 약 16 GB
- 프로젝트: `/opt/blogpilot`
- Docker: `blogpilot_app`, 네트워크 `blogpilot_net`, SQLite named volume `blogpilot_data`
- 관리자 주소: `127.0.0.1:8091`
- SQLite migration: `0005_scheduled_operations`
- Worker 계정: `blogpilot`
- Codex CLI: `0.178.0`, 실행 파일 `/usr/local/bin/codex`
- Codex 인증 데이터: `/var/lib/blogpilot-worker/codex`
- Worker 환경 파일: `/etc/blogpilot/worker.env`
- Worker Python: `/opt/blogpilot-runtime/venv`
- one-shot systemd unit: `blogpilot-codex@.service`

실제 비밀번호, worker 토큰, Codex 인증 파일, DB 파일 경로 외 추가 내부 값은 이 문서에 기록하지 않는다.

## 운영자가 확인한 결과

- ChatGPT Codex 인증 및 Worker API 연결이 성공했다.
- 실제 Codex 초안 생성 1회가 성공했다. 보고된 소요 시간은 40.311초, Worker 최대 메모리 사용량은 153.3 MB다.
- 공식 소재 91건이 존재했다.
- 컨테이너 재시작 후 소재, 생성 요청 카운트, Codex 인증이 유지되는 것을 확인했다.
- SQLite 온라인 백업과 백업 파일의 `PRAGMA integrity_check`가 성공했다.

이 수치는 운영자 제공 기록이며 이번 코드 검증의 측정값이 아니다. Phase 7-1에서는 실제 Codex 요청을 수행하지 않았다.

## 미검증 항목

- SQLite 백업을 별도 DB로 복원하고 앱에서 읽는 복구 훈련
- Ubuntu 서버 전체 재부팅 후 Docker, DB, worker, Codex 인증의 복구
- 실제 예약 소재 수집 실행 결과
- 장애 복구 절차와 디스크 부족 상황

향후 반복 백업은 `/tmp` tmpfs를 staging 장소로 사용하지 않는다. 앱의 영속 데이터 볼륨 안에서 SQLite `VACUUM INTO`로 snapshot을 만들고 `docker cp`로 영속 호스트 백업 경로에 직접 추출하는 절차를 [Ubuntu 운영 가이드](UBUNTU_OPERATIONS.md)에 추가했다. 복구 테스트는 완료 전까지 미검증이다.
