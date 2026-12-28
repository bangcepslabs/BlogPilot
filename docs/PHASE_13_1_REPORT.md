
# Phase 13-1 보고서 — 추천 점수 및 RSS 순환 개선

작성일: 2026-12-28
브랜치: feature/v0.4.1-feed-selection
기준 버전: v0.4.1

## 변경 전 점수 분석

격리 SQLite에 공식 피드 27개를 실제 수집했다. 416개 소재 중 게시일 기준 168시간 범위와 중복 검사를 통과한 소재는 68개였다. 이 68개 점수는 최저 21, 최고 59, 평균 36.29, 중앙값 34였다. 65점 이상 0개, 60점 이상 0개, 55점 이상 4개였다.

기존 점수는 최신성 0–40, 기술 키워드 0–30, 등록된 공식 출처 신뢰도 0/20, 다양성 0–10을 합산했다. 68개 전부 출처 신뢰도 20점을 받았다. 즉 27개 신규 출처 이름도 신뢰도 목록에 정상 포함됐다. 반면 다양성은 68개 모두 0점이었다. 기존 구현은 추천 가능한 모든 SourceItem 중 같은 카테고리 소재 수를 세므로, 수집 소재가 416개가 된 뒤에는 가능한 다양성 10점이 전부 사라졌다. 소재 후보 풀의 크기를 최근 작성 콘텐츠 주제 분포로 잘못 사용한 것이 핵심 원인이다.

영어 키워드 부분은 일반 용어를 포함했으나 Kubernetes, OpenTelemetry, 알고리즘, Redis/Valkey 등 이번 실제 제목의 중요한 용어가 빠져 있었다. 또 개발자/개발(developer/developers/development) 형태와 일부 복합어가 안정적으로 잡히지 않았다. 한국어 보안·개발·서버·취약점·클라우드·파이썬·도커·리눅스·업데이트·코드·인증·암호화 키워드는 코드에 들어 있었고 UTF-8로 정상 매칭됐다. 출처 신뢰도는 정상이며, 점수 붕괴는 다양성 계산과 부족한 기술 어휘가 주원인이었다.

### 변경 전 상위 20개

|순위|제목|출처|게시일 UTC|최신성|기술|신뢰|다양성|총점|
|---:|---|---|---|---:|---:|---:|---:|---:|
|1|When can you retire a signing algorithm?|CNCF Blog|2026-12-25 12:30|24|15|20|0|59|
|2|Modernising speed.python.org|Python Insider|2026-12-27 00:00|32|5|20|0|57|
|3|Secret scanning adds Anthropic and Baseten detectors|GitHub Changelog|2026-12-26 20:43|31|5|20|0|56|
|4|Defending against a critical JSON.parse vulnerability in Node.js|Microsoft Security|2026-12-23 02:43|10|25|20|0|55|
|5|How to build your own DBaaS|CNCF Blog|2026-12-24 20:24|20|10|20|0|50|
|6|When OpenTelemetry context survives a message broker, and when it doesn’t|CNCF Blog|2026-12-25 12:00|24|5|20|0|49|
|7|Auto scale Amazon ElastiCache for Valkey and Redis OSS on custom metrics|AWS Database Blog|2026-12-23 21:01|14|15|20|0|49|
|8|Kubernetes v1.38: Per-Pod PID Limits in Alpha|Kubernetes Blog|2026-12-23 18:30|14|15|20|0|49|
|9|Fighting maintainer fatigue in Kyverno: Automation first, AI second, and an OpenShell sandbox around it all|CNCF Blog|2026-12-23 15:11|13|15|20|0|48|
|10|Remediating CVEs across the stack|CNCF Blog|2026-12-23 12:00|12|15|20|0|47|
|11|Automations cron trigger and more in Copilot for JetBrains|GitHub Changelog|2026-12-24 19:35|20|5|20|0|45|
|12|ServiceNow 제품 보안 업데이트 권고|KISA 보호나라|2026-12-24 00:00|15|10|20|0|45|
|13|Behind the prompts: What agentic attackers’ own conversations reveal|Microsoft Security|2026-12-23 22:22|15|10|20|0|45|
|14|Building partition-aware infrastructure as code for the AWS European Sovereign Cloud|AWS Architecture Blog|2026-12-23 21:49|15|10|20|0|45|
|15|Beyond prefill-decode: scaling open-weight multimodal LLMs with TEPD disaggregation|Cloudflare Blog|2026-12-23 20:11|14|10|20|0|44|
|16|Kubernetes v1.38: Seccomp profiles from OCI registries (alpha)|Kubernetes Blog|2026-12-22 18:30|8|15|20|0|43|
|17|Secure Atlas Metrics with AWS PrivateLink for Prometheus|MongoDB Blog|2026-12-22 16:08|8|15|20|0|43|
|18|Introducing global rate limiting|Cloudflare Blog|2026-12-21 14:00|1|20|20|0|41|
|19|연말연시·설 연휴 기간 사이버공격 대비 주의사항|KISA 보호나라|2026-12-24 00:00|15|5|20|0|40|
|20|Storm-3429 uses AOFs and targets Ivanti integration credentials for Microsoft Graph reconnaissance and mailbox access|Microsoft Security|2026-12-23 03:35|10|10|20|0|40|

## 점수 개선

- 다양성 점수는 소재 수집량 대신 최근 30일 이내 삭제되지 않은 실제 Article 카테고리별 작성량을 사용한다. 같은 주제의 최근 Article 한 건마다 2점씩 줄이며 0–10 범위를 유지한다. 빈 격리 DB에서는 각 카테고리 후보가 10점을 받고, 동일 카테고리 Article 2건이 있으면 6점을 받는 테스트를 추가했다.
- 기술 키워드는 Kubernetes/K8s, OpenTelemetry, 관측성, 알고리즘, DBaaS, Redis/Valkey, PostgreSQL/MySQL, Terraform/Helm, Prometheus/Grafana, LLM/inference, IAM/OAuth, 커널, 백업·복구 등 실제 IT 영역을 확장했다. 영어는 단어 경계를 적용해 부분 문자열 오탐을 줄이고, 한국어는 형태소 일부 포함 검색을 유지한다.
- 기술 관련성이 10/30점 미만인 소재는 선택 대상에서 제외한다. 제목·RSS 요약에 Sponsored, Advertisement, Promo code, Discount code, Buy now, Limited time offer 같은 명시적인 광고 표지가 있으면 제외한다. 자동 콘텐츠 검증과 자동 승인 기준은 바꾸지 않았다.
- 추천 기준은 65점 그대로다. 60점이나 55점으로 낮추지 않았다.

## 변경 후 실제 재계산

동일한 공식 피드 27개를 격리 DB에 다시 수집했다. 416건 중 346건은 168시간 밖, 2건은 중복 의심, 22건은 기술 관련성 10점 미만으로 제외됐다. 광고 표지 제외는 0건이었다. 46건이 점수 비교 대상이 됐다. 점수 범위는 41–74, 평균 52.02, 중앙값 48이었다. 65점 이상 7건, 60점 이상 11건, 55점 이상 16건이다. 72시간 우선 후보가 3건, 72–168시간 fallback 후보가 4건이었다. 운영 기본 점수 65에서 7건이 적격이다.

최종 선택: CNCF Blog의 “When can you retire a signing algorithm?” (2026-12-25 12:30 UTC, 선택 시점 기준 약 68시간). 항목 점수는 최신성 24, 기술 관련성 20, 신뢰도 20, 다양성 10, 합계 74점이다. 72시간 선호 풀에 속해 fallback은 사용하지 않았다. 공식 원문 HTTPS 접근에 성공했고 페이지 제목은 “When can you retire a signing algorithm? | CNCF”로 확인됐다.

격리 DB에서 이 선택을 대상으로 예약 생성 경로를 실행했다. 모의 request function이 생성 요청을 만들고 승인 큐로 표시했으며, 모의 Worker claim이 해당 작업을 가져오는 것까지 확인했다. Provider 호출은 0회다. 실제 Codex는 실행하지 않았다.

## RSS 순환과 운영 권장 시간

최대 7개/회, 가장 오래 확인하지 않은 활성 출처 우선 순환을 06:00, 12:00, 18:00, 23:00 KST의 네 슬롯으로 테스트했다. 27개 모두 하루 안에 한 번 이상 선택됐고 어느 출처도 두 번을 넘지 않아 미수집 굶주림이 없었다. 운영 설정은 변경하지 않았다. 운영 권장 시간은 06:00, 12:00, 18:00, 23:00 KST로 문서화한다.

## 범위 및 미검증

전체 테스트와 보안 검사 결과는 handoff 및 최종 보고에 기록한다. 변경은 기존 브랜치에만 있으며 push하지 않았다. migration, NAS DB, 예약 운영 설정은 건드리지 않았다. 실제 AI 생성, Tistory 입력·발행, NAS 운영 동작은 검증하지 않았다.

## Final verification

- Pytest: 238 passed, 0 skipped in the official Playwright Python 1.66.0 Chromium image. The three browser tests that skipped in the earlier dependency-minimal image ran here and passed.
- The 4-slot rotation test uses 06:00, 12:00, 18:00 and 23:00 Asia/Seoul; all 27 feeds were selected at least once, maximum 2 selections per feed.
- Mock queue integration: selected source -> scheduled generation request -> approved queue -> worker claim succeeded; provider calls 0.
- No database migration: Alembic head remains 0013_operational_events.
- Operational schedule, NAS DB, PublicHub, Immich and Phase 11 worktree were not changed. No push, deployment, Codex request or Tistory input/publication was performed.

### Security and packaging checks

- Ruff full ruleset, including EXE002: passed in a Linux container after extracting the committed Git archive; source mode was 664 and no executable-mode exclusion was used.
- pip-audit: both requirements.lock and requirements-publisher.lock reported no known vulnerabilities.
- Gitleaks: current working-tree files and all 71 commits reported no leaks.
- Docker Compose config validation: passed with a temporary copy of .env.example; the temporary .env was removed.
- Docker image build: passed. Trivy image scan: 0 HIGH/CRITICAL vulnerabilities and no secrets found.
- Alembic head: 0013_operational_events. No migration file changed or added.
