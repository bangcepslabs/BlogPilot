from contextlib import asynccontextmanager
from datetime import UTC
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import models as _models  # noqa: F401  # register SQLAlchemy models
from app.api.admin_routes import router as admin_router
from app.api.content_routes import router as content_router
from app.api.routes import router
from app.db.session import engine
from app.security import AdminSecurityMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="BlogPilot",
        version="0.1.0",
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
        "DRAFT": "초안",
        "VALIDATING": "자동 검증 중",
        "REVIEW_PENDING": "검토 대기",
        "APPROVED": "편집 승인",
        "REJECTED": "반려",
        "PUBLISHED": "내부 게시글 상태 완료",
        "FAILED": "실패",
        "NOT_PUBLISHED": "미발행",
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
