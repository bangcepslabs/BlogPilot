# BlogPilot v0.4.2 — 자동 검증 및 승인 로직 개선 보고서

## 범위

기준은 v0.4.1 main `d4e053ce0aeea573a9d4a64488b3cd3c79c86ca0`이다. 이 변경은 로컬 브랜치 `feature/v0.4.2-validation-fix`에서 검토 중이며 원격 push, main 병합, 태그, Release, NAS 배포를 수행하지 않는다. Phase 11 worktree와 그 미커밋 migration은 보존한다. DB migration 및 의존성 변경은 없다.

## 운영 재현 문제와 수정

### 날짜 식별자 및 링크

기존 식별자 검사는 원문과 날짜 문자열을 그대로 비교했고, 월/일 경계를 표현별로 정규화하지 않았다. 날짜 정규식도 슬래시·하이픈 날짜의 전체 표현을 일관되게 다루지 못했으며, Markdown 링크 전체를 검사해 URL 경로의 날짜를 본문 주장으로 오인할 수 있었다.

날짜를 유효한 달력 날짜로 파싱하고 `YYYY-MM-DD`로 정규화한다. ISO, 슬래시, 한국어, 영문 월 표기를 처리한다. 잘못된 날짜는 검증 실패로 유지한다. Markdown 링크의 URL 목적지와 일반 URL은 사실 주장 식별자 검사에서 제외하고, 링크 표시 문구는 계속 검사한다. 따라서 URL에만 있는 날짜는 본문 주장을 확인해 주지 않는다. 버전, CVE, 수치가 원문 근거와 다르면 기존처럼 차단된다.

### 다국어 사실 주장

기존 판정은 한국어 claim 문자열이 영문 인용문에 그대로 들어 있는지를 요구했다. 문자열 포함은 인용문의 출처 존재와 사실 주장의 근거를 하나로 취급해, 번역된 주장이 실제 원문을 충실히 반영해도 지원됨으로 판정하지 못했다.

생성 결과의 각 claim에는 `claim_translation`, 원문에서 복사한 완전한 `source_sentence`, 그 문장에 포함된 정확한 `source_quote`를 받는다. 검증은 인용 존재, 원문 문장 존재, 제한된 bilingual 개념 대응, 핵심 영문 용어, 날짜/버전/CVE/수치/단위, 부정·조건·범위 표지 및 주체 anchor를 분리해 검사한다. 알 수 없는 개념, 누락된 원문, 식별자 차이, 과장된 범위 및 부정·조건 차이는 `REVIEW_PENDING`/`NEEDS_REVIEW`에 남는다. 단순히 exact quote가 있다는 사실만으로 claim을 승인하지 않는다.

이 방식은 보수적인 lexical/identifier 일관성 검사이며 다국어 의미적 함의 증명은 아니다. 사람의 판단을 대체하지 않고, 원고에 포함됐지만 생성기가 claim 목록에서 빠뜨린 주장을 완전히 찾는다고 보장하지 않는다. 불확실한 문장은 자동 승인하지 않는다. 의미 판정용 AI 호출은 추가하지 않았으며 기존 사용량 예산도 바꾸지 않았다.

## 저장된 근거 재검증

생성된 게시글 편집 화면의 재검증 버튼은 관리자 인증과 CSRF를 적용한다. `GenerationJob.output`, 저장된 evidence snapshot 및 기존 검증의 claim 근거를 사용하며 Codex/AI를 호출하지 않는다. 현재 제목, 본문, SEO 설명, 카테고리, 태그, 출처 URL이 저장된 생성 결과와 다르면 과거 fact claim을 재사용하지 않고 검토 대기로 둔다. 원고가 일치할 때만 저장 근거로 재검증한다. 반복 클릭은 같은 검증 결과를 재사용하고 중복 Publisher 작업을 만들지 않는다. 통과 여부는 기존 자동 승인 정책을 그대로 통과해야 하며 `fact_checked_at`은 설정하지 않는다. 실패는 관리자 검토 상태를 유지한다.

운영 게시글 #4의 상태나 운영 DB는 변경하지 않았다. UI에서 생성된 게시글을 선택해 재검증할 수 있지만, 운영 데이터에서 실제 재검증은 실행하지 않았다.

v0.4.1의 기존 `fact_claims` 형식 `{claim, source_quote}`도 파싱 및 재검증 경로에서 오류를 내지 않는다. 다만 번역과 원문 문장 필드가 없어 교차 언어 근거 연결을 입증할 수 없으므로 해당 claim은 지원되지 않은 것으로 남고 자동 승인되지 않는다. 운영 원문 발췌문과 생성 결과를 이용한 이 fail-closed 동작을 회귀 fixture로 확인한다.

## 검증

- 날짜 표현 정규화, 날짜 불일치/무효값, Markdown URL 경로 오탐 및 표시 문자열 검사 회귀 테스트 추가.
- 한국어 claim과 영어 근거, 올바르지 않은 번역, 다른 주체/식별자, 조건 및 범위 과장, 원문에 없는 인용, 불충분 근거 테스트 추가.
- 저장된 결과와 원고가 일치하는 재검증, 수정된 원고의 stale claim 차단, 반복 실행 idempotency, 관리자 인증/CSRF 경로 및 attended queue 중복 방지 테스트 추가.
- 자동 승인 기본값, 기존 생성/검토 안전장치, 실제 발행 비활성화 유지.
- 공식 Playwright Python 1.66.0 컨테이너 전체 회귀: **255 passed**, 0 failed, 0 skipped. 기존 v0.4.1의 `{claim, source_quote}` 데이터 fixture도 저장 원문 발췌와 생성 결과에서 재검증되며, 불충분한 구조화 근거는 예외 없이 `NEEDS_REVIEW`로 유지됨을 확인했다.
- Ruff 전체 규칙: Linux 컨테이너 내부 파일시스템에 복사해 Python 파일 모드를 일반 파일로 맞춘 뒤 `ruff check app tests migrations scripts` 통과. Windows bind mount에서 직접 실행할 때는 checkout 모드 표현 때문에 기존 파일까지 EXE002가 발생하여 Linux native 검사 결과를 기준으로 했다.
- `pip-audit` 두 lockfile 모두 취약점 없음.
- Gitleaks 현재 작업 파일 검사: 누출 없음.
- `docker compose config --quiet` 통과(예제 `.env.example`을 임시 `.env`로 사용 후 제거).
- Docker 이미지 `blogpilot:v0.4.2-local-check` 빌드 통과, Trivy 취약점/secret 스캔에서 HIGH/CRITICAL 0건.
- Alembic head: `0013_operational_events`; migration 파일 변경 없음.
- `git diff --check` 통과.

## 미검증 및 운영 주의

실제 Codex 호출, 실제 티스토리 입력/발행, NAS 배포, 운영 게시글 #4 변경은 수행하지 않았다. 자동 판정은 원문 내용의 완전한 사실 검증이 아니다. 새로운 번역 패턴이나 도메인 용어가 대응되지 않으면 검토 대기가 정상 결과다. 재검증을 통과하더라도 관리자 팩트체크 완료로 기록하지 않는다.
