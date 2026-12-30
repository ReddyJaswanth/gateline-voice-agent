from __future__ import annotations

import asyncio
import time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.models import Booking, CallOutcome, CallSession, TranscriptEvent, utcnow
from app.providers.base import AgentTurnResult, LlmProvider
from app.providers.gemini import GeminiProvider
from app.providers.mock import MockProvider
from app.services import bookings as booking_svc
from app.services.events import hub


def create_provider(settings: Settings | None = None) -> LlmProvider:
    cfg = settings or get_settings()
    if cfg.llm_provider == "gemini" and cfg.gemini_api_key:
        return GeminiProvider(cfg)
    return MockProvider()


async def ensure_call_session(
    session: AsyncSession,
    *,
    call_sid: str,
    caller_phone_hash: str | None = None,
) -> CallSession:
    call = await session.get(CallSession, call_sid)
    if call is None:
        call = CallSession(
            call_sid=call_sid,
            caller_phone_hash=caller_phone_hash,
            outcome=CallOutcome.ACTIVE.value,
        )
        session.add(call)
        await session.commit()
        await session.refresh(call)
        await hub.broadcast(
            "call_started",
            {
                "call_sid": call.call_sid,
                "pnr": call.pnr,
                "outcome": call.outcome,
                "started_at": call.started_at.isoformat(),
            },
        )
    return call


async def append_event(
    session: AsyncSession,
    *,
    call_sid: str,
    role: str,
    content: str,
    tool_name: str | None = None,
    latency_ms: int | None = None,
) -> TranscriptEvent:
    max_seq = await session.scalar(
        select(func.max(TranscriptEvent.seq)).where(TranscriptEvent.call_sid == call_sid)
    )
    next_seq = (max_seq or 0) + 1
    ev = TranscriptEvent(
        call_sid=call_sid,
        seq=next_seq,
        role=role,
        content=content,
        tool_name=tool_name,
        latency_ms=latency_ms,
    )
    session.add(ev)
    await session.commit()
    await session.refresh(ev)
    await hub.broadcast(
        "transcript_event",
        {
            "id": ev.id,
            "call_sid": ev.call_sid,
            "seq": ev.seq,
            "role": ev.role,
            "content": ev.content,
            "tool_name": ev.tool_name,
            "latency_ms": ev.latency_ms,
            "created_at": ev.created_at.isoformat(),
        },
    )
    return ev


async def execute_allowed_tool(
    session: AsyncSession,
    *,
    name: str,
    args: dict[str, Any],
    call_sid: str,
    caller_phone_hash: str | None,
    caller_phone_e164: str | None,
    settings: Settings,
) -> dict[str, Any]:
    if name == "lookup_booking":
        return await booking_svc.lookup_booking(
            session,
            pnr=args.get("pnr"),
            last_name=args.get("last_name"),
            caller_phone_hash=caller_phone_hash,
            call_sid=call_sid,
        )
    if name == "search_alternatives":
        return await booking_svc.search_alternatives(
            session,
            pnr=str(args.get("pnr", "")),
            window=str(args.get("window", "any")),
            seat_pref=args.get("seat_pref"),
            nonstop_only=bool(args.get("nonstop_only", False)),
        )
    if name == "hold_seat":
        return await booking_svc.hold_seat(
            session,
            pnr=str(args.get("pnr", "")),
            flight_no=str(args.get("flight_no", "")),
            seat_pref=str(args.get("seat_pref", "window")),
            settings=settings,
        )
    if name == "confirm_rebooking":
        return await booking_svc.confirm_rebooking(
            session,
            pnr=str(args.get("pnr", "")),
            flight_no=str(args.get("flight_no", "")),
            seat_no=str(args.get("seat_no", "")),
        )
    if name == "issue_voucher":
        return await booking_svc.issue_voucher(
            session,
            pnr=str(args.get("pnr", "")),
            voucher_type=str(args.get("type", "")),
        )
    if name == "send_itinerary_sms":
        return await booking_svc.send_itinerary_sms(
            session,
            pnr=str(args.get("pnr", "")),
            call_sid=call_sid,
            to_phone_e164=caller_phone_e164,
            settings=settings,
        )
    if name == "request_human_handoff":
        return await booking_svc.request_human_handoff(
            session,
            reason_code=str(args.get("reason_code", "CALLER_REQUESTED")),
            summary=str(args.get("summary", "Caller requested human assistance.")),
            pnr=args.get("pnr"),
            urgency=args.get("urgency"),
            call_sid=call_sid,
            settings=settings,
        )
    return {"ok": False, "error": f"UNKNOWN_TOOL:{name}"}


async def build_session_context(
    session: AsyncSession,
    *,
    call_sid: str,
    runtime_state: dict[str, Any],
) -> dict[str, Any]:
    ctx = dict(runtime_state)
    call = await session.get(CallSession, call_sid)
    if call and call.pnr:
        booking = await session.get(Booking, call.pnr)
        if booking:
            ctx["pnr"] = booking.pnr
            ctx["booking_status"] = booking.status
            ctx["held_flight_no"] = booking.held_flight_no
            ctx["held_seat_no"] = booking.held_seat_no
    return ctx


async def load_conversation_history(
    session: AsyncSession, call_sid: str
) -> list[dict[str, str]]:
    rows = list(
        (
            await session.scalars(
                select(TranscriptEvent)
                .where(
                    TranscriptEvent.call_sid == call_sid,
                    TranscriptEvent.role.in_(("caller", "agent")),
                )
                .order_by(TranscriptEvent.seq)
            )
        ).all()
    )
    return [{"role": r.role, "content": r.content} for r in rows]


async def process_caller_turn(
    session: AsyncSession,
    *,
    provider: LlmProvider,
    call_sid: str,
    user_text: str,
    runtime_state: dict[str, Any],
    caller_phone_hash: str | None = None,
    caller_phone_e164: str | None = None,
    settings: Settings | None = None,
) -> tuple[AgentTurnResult, int]:
    """Run one complete caller turn with bounded timeout, persistence, and dashboard updates."""
    cfg = settings or get_settings()
    t_start = time.perf_counter()

    call = await ensure_call_session(
        session, call_sid=call_sid, caller_phone_hash=caller_phone_hash
    )
    if call.turn_count >= cfg.max_turns:
        res = AgentTurnResult(
            reply=(
                "We've hit the time limit for this demo call. "
                "Your latest trip status is saved on the dashboard — feel free to call right back anytime!"
            ),
            should_end_call=True,
        )
        await append_event(session, call_sid=call_sid, role="agent", content=res.reply, latency_ms=0)
        return res, 0

    history = await load_conversation_history(session, call_sid)
    await append_event(session, call_sid=call_sid, role="caller", content=user_text)

    ctx = await build_session_context(session, call_sid=call_sid, runtime_state=runtime_state)

    async def _exec(name: str, args: dict[str, Any]) -> dict[str, Any]:
        result = await execute_allowed_tool(
            session,
            name=name,
            args=args,
            call_sid=call_sid,
            caller_phone_hash=caller_phone_hash,
            caller_phone_e164=caller_phone_e164,
            settings=cfg,
        )
        status_label = "ok" if result.get("ok") else str(result.get("error", "err"))
        await append_event(
            session,
            call_sid=call_sid,
            role="tool",
            tool_name=name,
            content=f"{name}({args}) -> {status_label}",
        )
        return result

    try:
        result = await asyncio.wait_for(
            provider.run_turn(
                user_text=user_text,
                history=history,
                session_context=ctx,
                execute_tool=_exec,
                max_tool_rounds=cfg.max_tool_rounds,
            ),
            timeout=cfg.llm_timeout_seconds,
        )
    except TimeoutError:
        result = AgentTurnResult(
            reply=(
                "Sorry, my flight board is taking a second — could you try that again, "
                "or say specialist if you'd like a teammate?"
            )
        )
    except Exception:
        result = AgentTurnResult(
            reply=(
                "I ran into a quick glitch checking that flight. "
                "Mind repeating that, or say specialist and I'll pass your details along?"
            )
        )

    # Carry runtime-only counters forward (e.g. last_options, frustration_count)
    for key in ("last_options", "frustration_count", "consecutive_failures"):
        if key in ctx:
            runtime_state[key] = ctx[key]

    total_latency_ms = int((time.perf_counter() - t_start) * 1000)

    call = await session.get(CallSession, call_sid)
    if call:
        call.turn_count += 1
        prev_avg = call.avg_latency_ms or total_latency_ms
        call.avg_latency_ms = int((prev_avg * (call.turn_count - 1) + total_latency_ms) / call.turn_count)
        if any(t.name == "confirm_rebooking" and t.result.get("ok") for t in result.tool_invocations):
            call.outcome = CallOutcome.REBOOKED.value
        await session.commit()

    await append_event(
        session,
        call_sid=call_sid,
        role="agent",
        content=result.reply,
        latency_ms=total_latency_ms,
    )
    return result, total_latency_ms


async def finalize_call_session(
    session: AsyncSession,
    *,
    call_sid: str,
    barge_in_count: int = 0,
    outcome_override: str | None = None,
) -> None:
    call = await session.get(CallSession, call_sid)
    if call is None:
        return
    call.ended_at = utcnow()
    call.barge_in_count = max(call.barge_in_count, barge_in_count)
    if outcome_override:
        call.outcome = outcome_override
    elif call.outcome == CallOutcome.ACTIVE.value:
        call.outcome = CallOutcome.INFO_ONLY.value if call.turn_count > 0 else CallOutcome.DROPPED.value
    await session.commit()
    await hub.broadcast(
        "call_ended",
        {
            "call_sid": call.call_sid,
            "outcome": call.outcome,
            "turn_count": call.turn_count,
            "barge_in_count": call.barge_in_count,
            "avg_latency_ms": call.avg_latency_ms,
        },
    )
