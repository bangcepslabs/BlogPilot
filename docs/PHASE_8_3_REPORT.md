# Phase 8-3 안정화 보고서

**기준 브랜치:** `feature/phase-8-2-tistory-playwright`
**기준 커밋:** `a234dfa` (`fix: resolve editor form nesting and publisher heartbeat`)
**개발 기준일:** 2026-12-18

## 범위

원격 최신 핫픽스를 가져오기 전에 작업 트리를 확인했다. 작업 트리는 깨끗했고 로컬 브랜치는 `origin/feature/phase-8-2-tistory-playwright`와 `a234dfa`에서 일치했다. 핫픽스는 게시글 편집 화면의 상태 작업 폼을 바깥으로 분리하고, Tistory 로그인이 필요한 동안 heartbeat를 매 polling 주기 전송하며, Playwright 대기 중 브라우저 이벤트 루프를 처리한다.

기준 커밋의 push/PR CI는 `test_watch_auth_required_does_not_process_or_claim`에서 실패했다. 코드는 인증 상태에서 매 반복 heartbeat를 보냈지만 테스트가 한 번의 보고만 기대했다. 반복 heartbeat가 요구사항에 맞으므로 테스트를 두 주기 확인으로 고쳤다.

## 변경 사항

- 브라우저 회귀 테스트가 Chromium으로 편집 HTML을 실제 파싱하고, 폼 중첩이 없으며 승인·반려·삭제·팩트체크·티스토리 준비 버튼의 form owner가 유효한지 검사한다.
- watch polling 대기는 `page.wait_for_timeout()`을 기본 사용해 브라우저 이벤트 처리를 계속한다. 인증 필요 상태는 매 polling 주기 보고하고 작업 claim은 수행하지 않는다.
- persistent Chromium context 실행에서 `chromium_sandbox=True`를 강제한다.
- Publisher Xvfb wrapper가 private Xauthority cookie를 만들고, TCP 수신 없이 실행하며, X server readiness를 확인한 뒤 정상 종료 시 자식 프로세스와 cookie를 정리한다.
- Publisher systemd unit은 비정상 종료만 10초 간격으로 재시작하고 5분 내 3회로 제한한다. 정상 종료는 재시작하지 않으며 불확실 게시 작업은 자동 재시도하지 않는다.
- HTML 변환에서 본문 링크와 중복인 공식 출처 URL, URL 정규화 후 중복인 출처를 한 번만 출력한다.
- Linux·Ubuntu·DevOps·Docker·Container 소재에 기본 티스토리 카테고리 별칭을 적용한다. 블로그별 환경 매핑이 기본값보다 우선하며 대상 카테고리를 찾지 못하면 기존처럼 오류로 중단한다.
- 게시글 미리보기에 편집 및 검토·티스토리 작성 관리 이동을 추가하고, API 오류와 상태 표기를 한국어로 정리한다.
- 읽기 전용 상태 API에 Publisher 상태, 마지막 heartbeat, 대기·불확실 작업 수, 확인된 성공·실패 시각을 추가했다. 토큰, 프로필 경로, 프롬프트, 내부 로그 및 자동 발행 여부의 활성화는 노출하지 않는다. `automatic_publication`은 항상 `false`다.
- Ubuntu 운영 문서에 최소 ACL, `PYTHONPATH`, Xvfb/Xauthority, VNC loopback 및 SSH 터널, bounded systemd 재시작 절차를 기록했다.

## 검증
2026-12-18 로컬 Windows 개발 환경에서 Python 3.11 임시 가상환경으로 전체 Pytest 154개 통과, Ruff 통과, `docker compose config --quiet` 통과, `git diff --check` 통과를 확인했다. Chromium 기반 관리자 게시글 편집 화면 회귀 테스트도 실행했다. 커밋 `17b181d`의 GitHub Actions run `50255794884`는 비밀 이력 검사, 의존성 감사, Ruff, Linux 스크립트 검사를 통과했으나 Pytest에서 브라우저 테스트 2개가 GitHub runner의 비활성 user namespace 때문에 Chromium sandbox 시작에 실패했다. 운영 Publisher는 sandbox 활성화를 유지하며, 로컬 편집 화면만 검사하는 테스트에서는 CI 커널 제약에 맞춰 sandbox 없이 실행하도록 보완했다. 이 보완 커밋의 CI 재검증은 아직이다. 기준 `a234dfa`에도 반복 heartbeat 기대값이 맞지 않는 기존 실패 이력이 있었다.


pip-audit 2.10.1에서 `requirements.lock`, `requirements-publisher.lock` 모두 알려진 취약점 0건을 확인했다. Python 3.12 Alpine 이미지를 새로 빌드해 Trivy 이미지 아카이브 검사를 수행했고 High/Critical 0건을 확인했다. 캐시된 첫 이미지는 BusyBox High 3건을 보였으며, 캐시 없는 빌드가 고정된 Alpine 저장소에서 BusyBox 1.38.0-r13을 받아 해결했다. Gitleaks는 이 체크아웃의 `.git`이 외부 worktree 메타데이터를 가리키고 Docker Desktop이 G: bind mount 내용을 컨테이너에 전달하지 않아 실제 파일 검사가 되지 않았다(0 bytes/0 commits). 따라서 Gitleaks는 미검증이며 GitHub Actions history scan에서 확인해야 한다. Windows 호스트에서 Ubuntu systemd/Xvfb 실기동과 NAS 브라우저 세션 검증도 하지 않았다.


검증 결과를 구현 후 기록한다. 브라우저 회귀 테스트는 격리된 HTML을 Chromium에서 파싱하며 실제 Tistory 로그인이나 저장·공개 발행을 수행하지 않는다. NAS 운영 설정은 읽거나 변경하지 않는다.

## 미검증 항목

- Ubuntu NAS에서 `systemd-analyze verify`, Xvfb, Xauthority, ACL, VNC 및 실제 재시작 동작을 실행하지 않았다.
- 계정 로그인 유지, Tistory 정책상 Playwright 허용 범위 및 공개 발행은 검증하지 않았다.
- 별도 승인된 운영 검증 없이는 게시 저장·공개 발행 및 AI 요청을 수행하지 않는다.
