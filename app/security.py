from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from urllib.parse import parse_qs

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, RedirectResponse, Response

from app.core.config import get_settings

COOKIE_NAME = "blogpilot_session"
_failures: dict[str, deque[float]] = defaultdict(deque)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, expected = encoded.split("$", 2)
        if algorithm != "scrypt":
            return False
        actual = hash_password(password, base64.urlsafe_b64decode(salt.encode())).split("$", 2)[2]
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _sign(payload: dict, secret: str) -> str:
    data = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).rstrip(b"=")
    signature = hmac.new(secret.encode(), data, hashlib.sha256).digest()
    return f"{data.decode()}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"


def _read_session(token: str, secret: str, max_age: int) -> dict:
    try:
        data_part, sig_part = token.split(".", 1)
        signature = base64.urlsafe_b64decode(sig_part + "=" * (-len(sig_part) % 4))
        expected = hmac.new(secret.encode(), data_part.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            return {}
        data = base64.urlsafe_b64decode(data_part + "=" * (-len(data_part) % 4))
        payload = json.loads(data)
        if int(payload.get("exp", 0)) <= time.time() or int(payload.get("exp", 0)) > time.time() + max_age:
            return {}
        return payload
    except (ValueError, TypeError, json.JSONDecodeError):
        return {}


def login_allowed(remote: str) -> bool:
    recent = _failures[remote]
    now = time.monotonic()
    while recent and recent[0] < now - 900:
        recent.popleft()
    return len(recent) < 5


def record_login_failure(remote: str) -> None:
    _failures[remote].append(time.monotonic())


def clear_login_failures(remote: str) -> None:
    _failures.pop(remote, None)


class AdminSecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cfg = get_settings()
        if getattr(request.app.state, "test_auth_bypass", False):
            request.state.session = {"csrf": "test-csrf"}
            request.state.csrf_token = "test-csrf"
            return await call_next(request)

        secret = cfg.app_session_secret
        session = _read_session(request.cookies.get(COOKIE_NAME, ""), secret, cfg.session_max_age_seconds)
        session.setdefault("csrf", secrets.token_urlsafe(32))
        request.state.session = session
        request.state.csrf_token = session["csrf"]

        path = request.url.path
        public = path in {
            "/health", "/ready", "/login", "/api/v1/system/status", "/api/v1/monitoring/homepilot"
        } or path.startswith("/static/")
        worker_route = path.startswith("/api/v1/worker/") or path.startswith("/api/v1/generation-jobs/") and path.endswith(("/claim", "/complete", "/fail"))
        if worker_route:
            provided = request.headers.get("authorization", "").removeprefix("Bearer ")
            if len(cfg.worker_token) < 32 or not hmac.compare_digest(provided, cfg.worker_token):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        elif not public and not session.get("admin"):
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Authentication required"}, status_code=401)
            return RedirectResponse("/login", status_code=303)

        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not worker_route:
            csrf = request.headers.get("x-csrf-token", "")
            if request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
                body = await request.body()
                fields = parse_qs(body.decode("utf-8", "replace"))
                csrf = fields.get("_csrf", [""])[0]
                async def receive():
                    return {"type": "http.request", "body": body, "more_body": False}
                request._receive = receive
            if not csrf or not hmac.compare_digest(csrf, session["csrf"]):
                return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)

        response: Response = await call_next(request)
        session = request.state.session
        if path == "/login" or (session.get("admin") and not session.get("exp")):
            session["exp"] = int(time.time()) + cfg.session_max_age_seconds
            response.set_cookie(
                COOKIE_NAME,
                _sign(session, secret),
                max_age=cfg.session_max_age_seconds,
                httponly=True,
                samesite="strict",
                secure=False,
                path="/",
            )
        if not public or path == "/login":
            response.headers["Cache-Control"] = "no-store"
        return response
