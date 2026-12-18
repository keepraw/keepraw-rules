"""Compose entry point. Caddy authenticates the browser before adding the proof."""
import os
import re
import secrets

from app import app
from fastapi import Request
from fastapi.responses import PlainTextResponse

proof = os.environ.get("ADMIN_PROXY_TOKEN", "")
if not re.fullmatch("[a-f0-9]{64}", proof):
    raise RuntimeError("Run setup.sh to configure Registry authentication")


@app.middleware("http")
async def authenticate_proxy(request: Request, call_next):
    # The existing subscription routes validate their own per-feed tokens.
    if not request.scope["path"].startswith(("/loon/", "/s/")):
        supplied = request.headers.get("x-keepraw-admin", "")
        if not secrets.compare_digest(supplied.encode(), proof.encode()):
            return PlainTextResponse("Unauthorized", status_code=401)
    return await call_next(request)
