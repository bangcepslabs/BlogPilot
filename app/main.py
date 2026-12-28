from contextlib import asynccontextmanager
from datetime import UTC
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import inspect

from app import models as _models  # noqa: F401  # register SQLAlchemy models
from app.api.admin_routes import router as admin_router
from app.api.content_routes import router as content_router
from app.api.routes import router
from app.core.config import get_settings
from app.db.session import SessionLocal, engine
from app.security import AdminSecurityMiddleware
from app.services.recovery import mark_interrupted_work
from app.services.scheduler import CollectionScheduler
from app.version import APP_VERSION


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = None
    if get_settings().app_env != "test":
        if inspect(engine).has_table("generation_jobs"):
            with SessionLocal() as db:
                mark_interrupted_work(db)
        scheduler = CollectionScheduler()
        scheduler.start()
    app.state.collection_scheduler = scheduler
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown()
        engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="BlogPilot",
        version=APP_VERSION,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.templates = Jinja2Templates(directory="app/templates")
    def kst(value, fmt="%Y-%m-%d %H:%M"):
        if value is None:
            return "날짜 없음"
        moment = value.replace(tzinfo=UTC) if value.tzinfo is None else value
        return moment.astimezone(ZoneInfo("Asia/Seoul")).strftime(fmt) + " KST"
    app.state.templates.env.filters["kst"] = kst
    status_labels = {
        "SUCCEEDED": "성공",
        "PARTIAL": "부분 성공",
        "RUNNING": "실행 중",
        "DUPLICATE": "중복 실행 차단",
        "SKIPPED_BUSY": "다른 작업 실행 중으로 건너뜀",
        "AUTH_REQUIRED": "인증 필요 · 신규 작업 중지",
        "CLI_UNAVAILABLE": "Codex CLI를 찾을 수 없음",
        "ONLINE": "온라인",
        "online": "온라인",
        "READY": "티스토리 세션 확인됨",
        "LOGIN_REQUIRED": "티스토리 로그인 필요",
        "ERROR": "티스토리 작업 오류",
        "OFFLINE": "오프라인",
        "offline": "오프라인",
        "PAUSED": "중지됨",
        "paused": "중지됨",
        "IDLE": "대기 중",
        "idle": "대기 중",
        "WORKING": "작업 중",
        "LIMIT_REACHED": "오늘 한도 도달 · 중지됨",
        "COLLECTED": "수집 완료",
        "NO_HISTORY": "수집 이력 없음",
        "SKIPPED": "건너뜀",
        "DRAFT": "초안",
        "VALIDATING": "자동 검증 중",
        "REVIEW_PENDING": "검토 대기",
        "APPROVED": "편집 승인",
        "REJECTED": "반려",
        "PUBLISHED": "내부 게시글 상태 완료",
        "FAILED": "실패",
        "NOT_PUBLISHED": "미발행",
        "PUBLISH_PENDING": "티스토리 작성 준비",
        "PUBLISHING": "발행 처리 중",
        "PUBLISH_FAILED": "발행 실패",
        "PUBLISH_UNCERTAIN": "발행 결과 확인 필요",
        "PENDING": "검증 전",
        "NEEDS_REVIEW": "추가 검토 필요",
        "AUTOMATED_CHECKS_PASSED": "자동 형식 검사 통과 · 팩트체크 미완료",
        "MANUAL_REVIEW_REQUIRED": "관리자 검토 필요",
        "QUEUED": "대기열 등록",
        "AWAITING_HOST_CLI": "호스트 Codex 실행 대기",
        "HOST_CLI_RUNNING": "호스트 Codex 실행 중",
        "REVIEW_REQUIRED": "관리자 검토 필요",
        "FAILED_NO_RETRY": "실패 · 자동 재시도 안 함",
        "CREATED": "생성",
        "EDITED": "수정",
        "FACT_CHECKED": "관리자 원문 대조 완료",
        "TISTORY_PREPARED": "티스토리 작성 준비",
        "TISTORY_PUBLISH_PENDING": "티스토리 작성 준비",
        "TISTORY_PUBLISHING": "티스토리 발행 처리 중",
        "TISTORY_PUBLISHED": "티스토리 공개 확인",
        "TISTORY_PUBLISH_FAILED": "티스토리 발행 실패",
        "TISTORY_PUBLISH_UNCERTAIN": "티스토리 발행 결과 확인 필요",
        "TRASHED": "휴지통 이동",
        "RESTORED": "복구",
        "미생성": "미생성",
        "완료 또는 진행 중": "생성 완료 또는 진행 중",
    }

    def status_ko(value):
        raw = getattr(value, "value", value)
        return status_labels.get(str(raw), str(raw))

    app.state.templates.env.filters["status_ko"] = status_ko
    app.mount("/static", StaticFiles(directory="app/static"), name="static")
    app.add_middleware(AdminSecurityMiddleware)
    app.include_router(admin_router)
    app.include_router(router)
    app.include_router(content_router)
    return app


app = create_app()
