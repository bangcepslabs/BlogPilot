# BlogPilot 통합 자동화 검증 보고서

작성일: 2026-12-30 (KST)

## 기준 및 범위

- 저장소: `bangcepslabs/BlogPilot`
- 브랜치: `feature/unattended-operations`
- 검증 및 원격 반영 커밋: `aaf1a92c249d6c51bc24025101a86cef81361063`
- 기준 앱: v0.4.3, Alembic `final_auto_settings_20261229`
- 운영 NAS, 운영 DB, PublicHub, Immich, HomePilot은 접근하거나 변경하지 않았다.
- Codex 추론, Tistory 로그인·입력·발행은 실행하지 않았다.

## 이번 검증에서 추가한 내용

`scripts/verify_disposable_deployment.sh`는 별도 이름이 붙은 Compose 프로젝트, 컨테이너, 볼륨, systemd 서비스와 임시 Git 저장소만 사용해 실제 배포 스크립트를 실행한다. 운영 리소스 이름은 사용하지 않으며, 완료 시 이 검증 도구가 만든 리소스만 제거한다.

격리 테스트에서 실제 Docker Engine, SQLite, Git, systemd 서비스 프로세스와 백업 파일을 사용했다.

1. v0.4.3 fixture 앱과 테스트 게시글 및 비기본 수집 일정을 만들었다.
2. 온라인 DB 백업, SHA-256, 완료 마커, 복원 DB 무결성 및 행 수 검사를 실행했다.
3. 임시 로컬 릴리스 fixture v0.4.4로 앱 이미지를 빌드하고 교체했다.
4. Health check, 앱 버전, migration, 테스트 게시글, 예약 설정, worker/publisher 재시작을 확인했다.
5. 백업 실패를 주입해 배포 전 차단, 자동화 일시정지 원복 및 worker/publisher 복구를 확인했다.
6. Docker build 실패를 주입해 이전 앱 이미지와 Git SHA 복구, DB 보존 및 자동화 복구를 확인했다.
7. 응답하지 않는 health URL을 주입해 health check 실패 후 이전 이미지와 Git SHA 복구 및 worker/publisher 재시작을 확인했다.

긴 health-failure 시도를 사용하던 별도 실행에서는 Windows/WSL 명령 세션이 끊겼다. 이때 app 프로세스는 새 fixture 이미지 상태로 남았고, DB revision은 그대로였으며, 자동화는 pause, worker와 publisher는 정지 상태였다. DB를 건드리지 않고 격리된 rollback 이미지와 Git SHA를 수동 복원한 후 서비스를 재개했다. 따라서 catch 불가능한 프로세스 강제 종료(SIGKILL/세션 강제 종료)는 자동 이미지 rollback이 보장되지 않으며, 안전 정지와 운영자 복구가 필요하다. 정상 TERM/스크립트 오류 경로의 자동 rollback과는 구분한다.

실패 케이스에서도 DB 파일을 자동 복원하거나 덮어쓰지 않았다. 백업 실패와 build 실패는 배포 차단/rollback을, health 실패는 앱 이미지 rollback을 유발했다. 이 테스트의 v0.4.4–v0.4.6 태그와 SHA는 임시 저장소 안에서만 생성한 fixture이며 GitHub 릴리스/CI 검증을 대체하지 않는다.

## 구현 및 검증 상태

| 영역 | 상태 | 확인 내용과 한계 |
|---|---|---|
| 예약 RSS 수집·소재 선택·중복 검사 | 실제 외부 피드 검증 이력 있음 | 기존 공식 피드 수집과 선택 경로는 앞선 테스트에서 수행했다. 모든 피드가 언제나 접근 가능하다는 보장은 없다. |
| Codex 생성 및 계정 인증 | 구현, 실운영 외부 호출 미실행 | CLI worker 및 사용량 중단 로직은 존재한다. 이번 작업에서는 실제 Codex를 호출하지 않았다. ChatGPT 인증의 장기 무인 지속성이 보장된다고 판단하지 않았다. |
| 자동 사실 검증 및 승인 | 부분 구현 | 저장된 근거와 식별자 기반 검증을 적용한다. 의미적 사실 전체를 보장할 수 없어 검증 불확실성은 검토 대기로 남는다. 관리자 직접 팩트체크와 동일하지 않다. |
| Publisher 에디터 입력 | 기존 실 브라우저 테스트 이력 있음 | 실제 티스토리 로그인, 이번 작업의 새 입력 테스트는 하지 않았다. 인증 세션은 재시작 후 유지 여부가 미확인이다. |
| 티스토리 공개 자동 발행 | 외부 정책 제약으로 차단 | 공식적으로 지원되는 자동 공개 게시 경로와 Playwright 허용 범위를 확인하지 못했다. 자동 공개 발행은 비활성 상태다. |
| 정식 릴리스 감지·정책 확인 | 구현 및 CI/fixture 검증 | GitHub 릴리스, tag/SHA, CI 상태와 허용 버전을 확인한다. 자동 배포 기본 설정은 비활성이다. |
| 배포 및 rollback | WSL/Docker Desktop 격리 환경 실검증 | 정상 교체, 백업 실패, 이미지 빌드 실패, Health check 실패를 실제 격리 리소스로 확인했다. 운영 NAS나 일반 Ubuntu 호스트에서의 검증은 아니다. |
| 관리자 UI 및 서비스 재시작 | 앞선 브라우저/테스트 검증 이력 | 이번 실행은 UI 전체 회귀가 아니다. 관리자 설정의 영속성은 기존 DB·서비스 경로 테스트 범위 내에서 확인되었으며 NAS 재부팅 검증은 아니다. |
| Discord 및 HomePilot | 인터페이스/API 구현, 외부 연동 미검증 | 실제 webhook 수신과 HomePilot 연결은 실행하지 않았다. |

## Linux / Docker 검증 경계

사용자가 Ubuntu WSL 통합과 재시작을 완료한 뒤 WSL Ubuntu 26.04에서 Docker Desktop Engine 29.5.3에 연결해 위 격리 테스트를 수행했다. Docker Desktop이 socket을 제공하므로 WSL 안에 native `docker.service`는 없다. 따라서 이 결과는 NAS나 독립 Ubuntu 호스트의 Docker daemon, AppArmor, systemd 부팅 및 재부팅 동작을 검증한 결과가 아니다.

테스트 리소스는 `blogpilot-disposable-*`로 분리했다. 기존 `blogpilot_app`, `blogpilot_integration_app`, HomePilot 컨테이너와 기존 볼륨은 검증 전후 그대로 유지했다.

## 테스트 및 CI

- Pytest: Python 3.12에서 **284 passed**. Windows bind mount에서는 실행 비트/쓰기 권한이 왜곡되어 Ruff EXE002에 오탐이 있었고, Linux ext4 WSL checkout에서 EXE002 제외 없이 Ruff 전체 검사를 통과했다.
- Playwright 의존성을 설치한 Linux 환경의 브라우저 관련 테스트: **8 passed**.
- Ruff 전체 검사: Linux checkout에서 통과.
- GitHub Actions [52656206281](https://github.com/bangcepslabs/BlogPilot/actions/runs/52656206281) 성공. 전체 이력 Gitleaks, 두 lockfile pip-audit, Ruff, Linux worker entrypoint, Pytest, Compose, Docker image build 및 Trivy HIGH/CRITICAL 검사를 포함한다.
- Actions `52650851805` (`c23f132`)는 Ruff import 정렬 실패로 실패했다. 다음 커밋 `bbb0d5d`에서 수정되었고 Actions `52651436294`는 성공했다.

이번 추가 스크립트에서는 배포 health check 시도 수를 `1..60` 범위에서 선택할 수 있게 했다. 기본값은 운영 동작과 동일하게 60회이며, 격리 테스트에서만 실패 경로를 짧게 재현한다.

## 남은 제한 및 집 PC/NAS 인수 테스트

- NAS에 설치된 root-owned 자동 배포 helper, timer, 권한 및 ACL을 점검해야 한다.
- 실제 NAS에서 정식 GitHub 릴리스 및 필수 CI 검증 후 수동 승인된 배포 절차를 별도로 확인해야 한다. 이 보고서에서 자동 업데이트를 운영에 켜지 않았다.
- 서버 재부팅, 실제 systemd 자동 시작, 인증 유지, 예약 백업 첫 실행과 GPG 암호화 백업은 미검증이다.
- 실제 Codex 호출, 실제 Tistory 인증/편집/공개 발행, HomePilot/Discord 실연동은 미검증이다.
- migration이 롤백 이미지와 호환되지 않으면 DB 자동 복원은 하지 않고 automation pause와 worker 중지 상태에서 운영자 복구가 필요하다.
