# BlogPilot Phase 5-2 — 소재 추천 및 중복 방지 결과

## 실행 요약

- 작업 경로: `G:\Bang\BlogPilot`
- 브랜치: `feature/phase-5-automation`
- 기준 커밋: `75ce7b07a109e9ebd198e128d9326651157cf451`
- AI 추론 요청: **0회**
- 자동 재시도, 추가 결제, 예약 생성, Tistory 발행, PublicHub 변경, Ubuntu 배포: 수행하지 않음
- 구현 커밋: `e8267e35f66da47c976c9e83ad6084ec0e39e560` (`Phase 5-2 소재 추천 및 중복 방지`)
- GitHub Actions: [run 49744559895](https://github.com/bangcepslabs/BlogPilot/actions/runs/49744559895) 성공 (58초). Gitleaks, pip-audit, Ruff, Pytest, Compose 설정, Docker build, Trivy 모두 통과했다. Node.js 20 지원 종료 관련 checkout/setup-python annotation이 있었으나 작업 결과는 성공이다.

## 추천 기능

소재 점수는 로컬 Python 규칙으로 계산한다. 최신성 최대 40점(7일에 걸쳐 감소), 기술 용어 일치 최대 30점, 허용 목록에 있는 공식 피드 20점, 해당 카테고리 소재 빈도에 따른 다양성 최대 10점으로 구성한다. 총점과 항목별 점수, 추천 이유를 API 응답과 관리자 화면에 표시한다. 24시간·72시간·전체 기간 필터, 추천순·최신순·출처별·카테고리별 정렬 및 출처·카테고리 필터를 제공한다. 대시보드에는 필터 조건을 반영한 상위 5개를 표시한다.

생성 작업이 이미 있거나 기존 소재·게시글·등록한 기존 티스토리 글의 정규화 URL 또는 정규화 제목과 일치하면 추천 목록에서 제외하고 신규 생성 요청을 차단한다. URL 정규화는 스킴·호스트 정규화, 기본 포트 및 조각 제거, 말미 슬래시 정리, 추적 쿼리 제거와 나머지 쿼리 정렬을 적용한다. 정규화 제목 일치는 NFKC 및 대소문자/구두점 정리 후 비교한다. 유사 제목은 후보를 차단하거나 삭제하지 않고 관리자 경고로 표시한다. 삭제된 게시글도 중복 대상으로 남겨 실수로 다시 생성하지 않게 한다.

기존 티스토리 글을 `/legacy-posts`에서 한 건씩 등록하거나 UTF-8 CSV로 가져올 수 있다. CSV는 `title,url` 또는 `제목,URL` 헤더를 받고, 파일 크기 1MB 및 1,000행, 제목/URL 길이와 HTTP(S) URL을 검증한다. 정규화 URL의 재등록은 건너뛴다. 입력값은 인증·CSRF 보호된 관리자 API를 통해 SQLite에 저장한다.

## 데이터베이스 및 로컬 서비스

업그레이드 전 SQLite 온라인 백업 `local-artifacts/phase52-before.sqlite3`를 생성했다. 이는 `.gitignore`의 로컬 산출물 파일이며 Git에 넣지 않는다. 원본과 복사한 백업 모두 `PRAGMA integrity_check = ok`이고 소재 91건, 게시글 1건, 생성 작업 1건을 확인했다.

새 Alembic revision `0004_legacy_posts`는 신규 `legacy_posts` 테이블과 인덱스만 추가한다. 실제 `blogpilot_app`를 기존 `blogpilot_data` named volume에 연결해 재생성했고 마이그레이션 적용 후 DB integrity는 `ok`, 소재 91건·게시글 1건·생성 작업 1건·레거시 등록 0건이다. Phase 5-1 Copilot Fusion 게시글은 ID 1, `REVIEW_PENDING`, `NOT_PUBLISHED`로 보존됐다. `/health`, `/ready`, 비민감 system status API는 정상이며 Compose 포트는 `127.0.0.1:8091` loopback이다.

## 테스트 및 보안 검사

- Pytest: **58 passed** (기존 50개 포함). 새 검사는 가중치·추천 사유, URL/제목 정규화, 생성/레거시 중복 제외, 유사 제목 경고, 삭제 게시글 출처 중복, CSV 입력 검증/중복 건너뜀, 검색 필터, KST 출력, API를 통한 중복 생성 차단, `0004` 적용 시 기존 게시글/작업/소재 보존을 다룬다.
- Ruff: `ruff check app tests migrations` 통과.
- pip-audit 2.10.1: `requirements.lock`의 알려진 취약점 없음.
- Gitleaks: 로컬 Git 기록 13커밋 및 현재 코드·문서 작업 파일을 검사했고 발견 사항 없음. 실제 `.env`, SQLite 파일은 검사 입력과 Git에서 제외했다.
- Trivy: 새 `blogpilot-app` 이미지를 `docker save` 아카이브로 검사했다. Alpine OS 및 포함 Python 패키지에서 High/Critical 취약점 0건; 스캐너 종료 코드 0.
- Docker: 새 앱 이미지 빌드 및 로컬 Compose 설정 검증 통과. 실행 서비스의 non-root, read-only root filesystem, 512 MiB, CPU 1, PID 100, capability drop, `no-new-privileges`, loopback 포트와 named DB volume 설정을 유지했다. Docker socket은 연결하지 않았다.
- GitHub Actions: run `49744559895`에서 전체 단계 성공. Node.js 20 지원 종료 annotation 외 실패가 없다.

## 화면 및 미검증 항목

대시보드 템플릿, 추천 목록 API 필터, KST 표기, 기존 글 등록 화면과 CSV 입력 API는 TestClient로 검증했다. 실제 브라우저 검증을 위해 별도 in-app browser를 열려고 했으나 이 PC의 browser access host가 `unavailable`을 반환했다. 따라서 실제 시각적 레이아웃과 브라우저 상호작용은 **미검증**이다.

Codex CLI worker의 호스트 인증/통신은 이번 단계에서 호출하지 않았고 실제 Codex 추론은 0회다. 로컬 기능/API/SQLite 테스트는 Mock 또는 테스트 DB에서만 수행했다. 추천 점수의 기술 관련성은 규칙 기반 휴리스틱이며 팩트체크가 아니다. 비슷한 제목 검사는 문자열 유사도 기반이므로 관리자가 최종 판정해야 한다.
