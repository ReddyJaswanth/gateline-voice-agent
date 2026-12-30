from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import quoteattr

from fastapi import APIRouter, Depends, Request, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import get_db, get_session_factory
from app.models import Booking, CallSession, TransferStatus
from app.services.bookings import hash_phone
from app.services.events import hub
from app.services.turn_runner import (
    append_event,
    create_provider,
    ensure_call_session,
    finalize_call_session,
    process_caller_turn,
)
from app.twilio.signatures import verify_twilio_http, verify_twilio_ws

router = APIRouter(prefix="/twilio", tags=["twilio"])

BASE_HINTS = (
    "GateLine, TW402A, GL881B, FR305C, CB909D, "
    "GL-402, GL-518, GL-530, GL-104, GL-881, GL-895, GL-212, GL-305, GL-319, GL-612, "
    "Seattle, Chicago, Austin, Boston, Denver, aisle, window, nonstop, voucher, specialist"
)


def _xml_response(xml_body: str) -> Response:
    return Response(content=xml_body, media_type="application/xml")


async def _greeting_for_caller(phone_hash: str | None) -> str:
    if phone_hash:
        factory = get_session_factory()
        async with factory() as session:
            booking = await session.scalar(
                select(Booking)
                .where(Booking.caller_phone_hash == phone_hash)
                .order_by(desc(Booking.updated_at))
            )
            if booking:
                first_name = booking.passenger_name.split()[0]
                return (
                    f"Hi {first_name}, welcome back to GateLine Air's AI demo concierge. "
                    f"I see your booking {booking.pnr} is currently {booking.status.lower().replace('_', ' ')}. "
                    f"How can I help with your trip?"
                )
    return (
        "Hi! I'm GateLine, your AI flight-delay concierge for this GateLine Air demo. "
        "No hold music, no menus — what's your six-character booking code or last name?"
    )


@router.post("/voice")
async def twilio_voice(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> Response:
    form = dict(await request.form())
    verify_twilio_http(request, form, settings)

    from_phone = str(form.get("From", ""))
    greeting = await _greeting_for_caller(hash_phone(from_phone))
    ws_url = f"{settings.public_wss_url}/twilio/relay"
    action_url = f"{settings.public_base_url.rstrip('/')}/twilio/connect-ended"

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"<Connect action={quoteattr(action_url)}>"
        f"<ConversationRelay url={quoteattr(ws_url)} "
        f"welcomeGreeting={quoteattr(greeting)} "
        'language="en-US" '
        'interruptible="any" '
        'interruptSensitivity="medium" '
        'ignoreBackchannel="true" '
        f"hints={quoteattr(BASE_HINTS)} />"
        "</Connect>"
        "</Response>"
    )
    return _xml_response(xml)


@router.post("/connect-ended")
async def twilio_connect_ended(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
) -> Response:
    form = dict(await request.form())
    verify_twilio_http(request, form, settings)

    call_sid = str(form.get("CallSid", ""))
    handoff_raw = str(form.get("HandoffData", "")).strip()
    handoff_data: dict[str, Any] = {}
    if handoff_raw:
        try:
            handoff_data = json.loads(handoff_raw)
        except json.JSONDecodeError:
            handoff_data = {}

    if (
        handoff_data.get("transfer")
        and settings.transfer_enabled
        and settings.transfer_agent_phone_number
    ):
        ref = str(handoff_data.get("handoff_ref", "HO-0000"))
        reason = str(handoff_data.get("reason", "specialist assistance")).replace("_", " ").lower()
        whisper_url = (
            f"{settings.public_base_url.rstrip('/')}/twilio/transfer-whisper"
            f"?ref={quote(ref)}&reason={quote(reason)}"
        )
        fallback_url = (
            f"{settings.public_base_url.rstrip('/')}/twilio/transfer-fallback"
            f"?call_sid={quote(call_sid)}&ref={quote(ref)}"
        )
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            "<Say>Connecting you to a GateLine Air specialist with your trip summary now.</Say>"
            f'<Dial timeout="20" action={quoteattr(fallback_url)}>'
            f"<Number url={quoteattr(whisper_url)}>{settings.transfer_agent_phone_number}</Number>"
            "</Dial>"
            "</Response>"
        )
        return _xml_response(xml)

    if call_sid:
        await finalize_call_session(db, call_sid=call_sid)
    return _xml_response(
        '<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>'
    )


@router.post("/transfer-whisper")
async def twilio_transfer_whisper(
    request: Request,
    ref: str = "HO-0000",
    reason: str = "specialist assistance",
    settings: Settings = Depends(get_settings),
) -> Response:
    form = dict(await request.form())
    verify_twilio_http(request, form, settings)
    msg = (
        f"GateLine warm transfer, reference {ref}. "
        f"The caller needs help with {reason}. "
        f"Full trip context is on your dashboard. Bridging now."
    )
    return _xml_response(
        f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{msg}</Say></Response>'
    )


@router.post("/transfer-fallback")
async def twilio_transfer_fallback(
    request: Request,
    call_sid: str = "",
    ref: str = "HO-0000",
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
) -> Response:
    form = dict(await request.form())
    verify_twilio_http(request, form, settings)
    dial_status = str(form.get("DialCallStatus", "no-answer")).lower()

    if call_sid:
        call = await db.get(CallSession, call_sid)
        if call:
            if dial_status in {"completed", "answered"}:
                call.transfer_status = TransferStatus.BRIDGED.value
            else:
                call.transfer_status = TransferStatus.NO_ANSWER.value
            await db.commit()
            await hub.broadcast(
                "transfer_updated",
                {"call_sid": call_sid, "transfer_status": call.transfer_status, "handoff_ref": ref},
            )
        await finalize_call_session(db, call_sid=call_sid)

    if dial_status in {"completed", "answered"}:
        return _xml_response('<?xml version="1.0" encoding="UTF-8"?><Response><Hangup/></Response>')

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"<Say>Sorry, our specialist line didn't pick up just yet. "
        f"Your full summary is saved under reference {ref} for an immediate callback. Goodbye!</Say>"
        "<Hangup/>"
        "</Response>"
    )
    return _xml_response(xml)


@router.post("/status")
async def twilio_status(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
) -> Response:
    form = dict(await request.form())
    verify_twilio_http(request, form, settings)
    call_sid = str(form.get("CallSid", ""))
    call_status = str(form.get("CallStatus", "")).lower()
    if call_sid and call_status in {"completed", "failed", "busy", "no-answer", "canceled"}:
        await finalize_call_session(db, call_sid=call_sid)
    return Response(status_code=204)


@router.websocket("/relay")
async def twilio_relay_ws(ws: WebSocket) -> None:
    """Twilio ConversationRelay WebSocket handler with barge-in cancellation & silence nudges."""
    settings = get_settings()
    if not verify_twilio_ws(ws, settings):
        await ws.close(code=1008)
        return

    await ws.accept()
    provider = create_provider(settings)
    factory = get_session_factory()

    call_sid = ""
    caller_phone_e164: str | None = None
    caller_phone_hash: str | None = None
    runtime_state: dict[str, Any] = {}
    hints_set: set[str] = {h.strip() for h in BASE_HINTS.split(",") if h.strip()}

    epoch = 0
    barge_in_count = 0
    active_task: asyncio.Task[None] | None = None
    silence_task: asyncio.Task[None] | None = None
    closed = False

    async def safe_send(payload: dict[str, Any]) -> None:
        if not closed:
            try:
                await ws.send_text(json.dumps(payload))
            except Exception:
                pass

    async def cancel_active_generation() -> None:
        nonlocal active_task
        if active_task and not active_task.done():
            active_task.cancel()
            try:
                await active_task
            except (asyncio.CancelledError, Exception):
                pass
        active_task = None

    async def cancel_silence_timer() -> None:
        nonlocal silence_task
        task = silence_task
        silence_task = None
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    async def _silence_watchdog(expected_epoch: int) -> None:
        nonlocal closed
        try:
            await asyncio.sleep(settings.silence_prompt_seconds)
            if closed or epoch != expected_epoch or not call_sid:
                return
            await safe_send(
                {
                    "type": "text",
                    "token": "Still with me? Take your time — I'm right here whenever you're ready.",
                    "last": True,
                }
            )
            await asyncio.sleep(settings.silence_close_seconds)
            if closed or epoch != expected_epoch:
                return
            await safe_send(
                {
                    "type": "text",
                    "token": (
                        "I'll wrap up this line for now — your latest trip details are saved, "
                        "and you can call right back anytime. Safe travels!"
                    ),
                    "last": True,
                }
            )
            await safe_send({"type": "end", "handoffData": json.dumps({"reason": "silence"})})
            closed = True
        except asyncio.CancelledError:
            return

    async def arm_silence_timer() -> None:
        nonlocal silence_task
        await cancel_silence_timer()
        silence_task = asyncio.create_task(_silence_watchdog(epoch))

    async def _handle_prompt(prompt_text: str, my_epoch: int) -> None:
        nonlocal closed
        try:
            async with factory() as session:
                result, _ = await process_caller_turn(
                    session,
                    provider=provider,
                    call_sid=call_sid,
                    user_text=prompt_text,
                    runtime_state=runtime_state,
                    caller_phone_hash=caller_phone_hash,
                    caller_phone_e164=caller_phone_e164,
                    settings=settings,
                )
            # Suppress stale output if caller interrupted during generation
            if closed or my_epoch != epoch:
                return

            # Push dynamic STT hints discovered from tools (flight codes, PNR, seats)
            new_hints = [h for h in result.updated_hints if h and h not in hints_set]
            if new_hints:
                hints_set.update(new_hints)
                await safe_send(
                    {
                        "type": "config",
                        "hints": ", ".join(sorted(hints_set))[:900],
                    }
                )

            await safe_send({"type": "text", "token": result.reply, "last": True})

            if result.should_end_call:
                handoff_payload = {
                    "reason": "handoff" if result.handoff_ref else "completed",
                    "handoff_ref": result.handoff_ref,
                    "transfer": result.transfer_requested,
                }
                await safe_send({"type": "end", "handoffData": json.dumps(handoff_payload)})
                closed = True
            else:
                await arm_silence_timer()
        except asyncio.CancelledError:
            return

    try:
        while not closed:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "setup":
                call_sid = str(msg.get("callSid") or msg.get("sessionId") or "UNKNOWN")
                caller_phone_e164 = str(msg.get("from", "")) or None
                caller_phone_hash = hash_phone(caller_phone_e164)
                async with factory() as session:
                    await ensure_call_session(
                        session, call_sid=call_sid, caller_phone_hash=caller_phone_hash
                    )
                await arm_silence_timer()

            elif msg_type == "prompt":
                # Only act on final transcripts (default True if omitted by Twilio version)
                if msg.get("last") is False:
                    continue
                voice_prompt = str(msg.get("voicePrompt", "")).strip()
                if not voice_prompt or not call_sid:
                    continue
                await cancel_silence_timer()
                epoch += 1
                await cancel_active_generation()
                active_task = asyncio.create_task(_handle_prompt(voice_prompt, epoch))

            elif msg_type == "interrupt":
                await cancel_silence_timer()
                epoch += 1
                barge_in_count += 1
                await cancel_active_generation()
                utterance = str(msg.get("utteranceUntilInterrupt", "")).strip()
                if call_sid:
                    async with factory() as session:
                        await append_event(
                            session,
                            call_sid=call_sid,
                            role="system",
                            content=(
                                "Caller interrupted mid-reply"
                                + (f' (heard: "{utterance[:80]}")' if utterance else "")
                            ),
                        )
                    await hub.broadcast(
                        "barge_in",
                        {
                            "call_sid": call_sid,
                            "barge_in_count": barge_in_count,
                            "utterance_until_interrupt": utterance,
                        },
                    )
                await arm_silence_timer()

            elif msg_type == "dtmf":
                digit = str(msg.get("digit", ""))
                if digit == "0" and call_sid:
                    await cancel_silence_timer()
                    epoch += 1
                    await cancel_active_generation()
                    active_task = asyncio.create_task(
                        _handle_prompt("I need to speak with a human agent.", epoch)
                    )

            elif msg_type == "error":
                if call_sid:
                    async with factory() as session:
                        await append_event(
                            session,
                            call_sid=call_sid,
                            role="system",
                            content=f"Relay error: {str(msg.get('description', ''))[:120]}",
                        )

    except WebSocketDisconnect:
        pass
    finally:
        closed = True
        await cancel_silence_timer()
        await cancel_active_generation()
        if call_sid:
            async with factory() as session:
                await finalize_call_session(
                    session, call_sid=call_sid, barge_in_count=barge_in_count
                )
