"""Authenticate Caddy requests and keep revocable browser sessions in this process."""
import os
import re
import secrets
import time
from pathlib import Path

from app import app
from fastapi import Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

proof = os.environ.get("ADMIN_PROXY_TOKEN", "")
if not re.fullmatch("[a-f0-9]{64}", proof):
    raise RuntimeError("Run setup.sh to configure Registry authentication")

ORIGIN = os.environ["PUBLIC_BASE_URL"].rstrip("/")
COOKIE = "__Host-keepraw-session"
LIFETIME = 12 * 60 * 60
PRIVATE = {"Cache-Control": "private, no-store"}
LOGIN_PAGE = Path(__file__).parent / "static" / "login.html"
LOGIN_ASSETS = {
    "/static/login.js", "/static/login.css",
    "/static/keepraw/design-system/theme.css",
    "/static/keepraw/design-system/components.css",
    "/static/keepraw/logo/svg/keepraw-lockup-light.svg",
    "/static/keepraw/logo/svg/keepraw-lockup-dark.svg",
}
# Compose runs one Uvicorn worker. A restart also invalidates all sessions.
sessions: dict[str, float] = {}


def sign_in(previous: str) -> Response:
    now = time.monotonic()
    sessions.pop(previous, None)
    for key, deadline in list(sessions.items()):
        if deadline <= now:
            del sessions[key]
    if len(sessions) >= 32:
        del sessions[next(iter(sessions))]
    session = secrets.token_urlsafe(32)
    sessions[session] = now + LIFETIME
    response = Response(status_code=204, headers=PRIVATE)
    response.set_cookie(COOKIE, session, max_age=LIFETIME, secure=True, httponly=True, samesite="strict")
    return response


@app.middleware("http")
async def authenticate_proxy(request: Request, call_next):
    path = request.scope["path"]
    if path.startswith(("/loon/", "/s/")):
        return await call_next(request)  # Each feed verifies its own token.

    supplied = request.headers.get("x-keepraw-admin", "").encode()
    # Only the local setup probe uses the unprefixed proof. A public Caddy
    # route must never pass through the browser's value for this header.
    if path == "/api/status" and request.method == "GET" and secrets.compare_digest(supplied, proof.encode()):
        return await call_next(request)

    login = path == "/manager/session" and request.method == "POST"
    expected = ("login-" if login else "web-") + proof
    if not secrets.compare_digest(supplied, expected.encode()):
        return PlainTextResponse("Unauthorized", status_code=401, headers=PRIVATE)
    if request.method not in {"GET", "HEAD"} and request.headers.get("origin") != ORIGIN:
        return PlainTextResponse("Forbidden", status_code=403, headers=PRIVATE)

    session = request.cookies.get(COOKIE, "")
    if login:  # Caddy has verified the credentials for this POST only.
        return sign_in(session)
    if path == "/manager/logout" and request.method == "POST":
        sessions.pop(session, None)
        response = RedirectResponse("/manager/", status_code=303, headers=PRIVATE)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return response
    if path == "/manager" and request.method == "GET":
        return RedirectResponse("/manager/", headers=PRIVATE)
    if sessions.get(session, 0) <= time.monotonic() and path not in LOGIN_ASSETS:
        if path == "/manager/" and request.method == "GET":
            return HTMLResponse(LOGIN_PAGE.read_text(encoding="utf-8"), headers={
                **PRIVATE, "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            })
        return PlainTextResponse("Unauthorized", status_code=401, headers=PRIVATE)
    return await call_next(request)
