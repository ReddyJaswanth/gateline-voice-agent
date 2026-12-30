from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, WebSocket, status
from twilio.request_validator import RequestValidator

from app.config import Settings


def _canonical_http_url(request: Request, settings: Settings) -> str:
    base = settings.public_base_url.rstrip("/")
    if base and not base.startswith("http://localhost") and "replace-with" not in base:
        query = f"?{request.url.query}" if request.url.query else ""
        return f"{base}{request.url.path}{query}"
    return str(request.url)


def _canonical_ws_url(ws: WebSocket, settings: Settings) -> str:
    base = settings.public_base_url.rstrip("/")
    if base and not base.startswith("http://localhost") and "replace-with" not in base:
        query = f"?{ws.url.query}" if ws.url.query else ""
        return f"{base}{ws.url.path}{query}"
    return str(ws.url).replace("wss://", "https://").replace("ws://", "http://")


def verify_twilio_http(
    request: Request,
    form_params: dict[str, Any],
    settings: Settings,
) -> None:
    if not settings.twilio_validate_signature or not settings.twilio_auth_token:
        return
    signature = request.headers.get("X-Twilio-Signature", "")
    url = _canonical_http_url(request, settings)
    validator = RequestValidator(settings.twilio_auth_token)
    str_params = {str(k): str(v) for k, v in form_params.items()}
    if not validator.validate(url, str_params, signature):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Twilio signature",
        )


def verify_twilio_ws(ws: WebSocket, settings: Settings) -> bool:
    if not settings.twilio_validate_signature or not settings.twilio_auth_token:
        return True
    signature = ws.headers.get("X-Twilio-Signature", "")
    url = _canonical_ws_url(ws, settings)
    validator = RequestValidator(settings.twilio_auth_token)
    if validator.validate(url, {}, signature):
        return True
    # Also accept wss:// variant per Twilio proxy/signature configurations
    wss_url = url.replace("https://", "wss://").replace("http://", "ws://")
    return bool(validator.validate(wss_url, {}, signature))
