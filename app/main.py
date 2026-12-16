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
    app.mount("/static", StaticFiles(directory="app/static"), name="static")
    app.add_middleware(AdminSecurityMiddleware)
    app.include_router(admin_router)
    app.include_router(router)
    app.include_router(content_router)
    return app


app = create_app()
