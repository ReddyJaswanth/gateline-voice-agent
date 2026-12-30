from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, WebSocket, WebSocketDisconnect, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import get_db
from app.models import Booking, Flight
from app.schemas import (
    DashboardStateOut,
    SimulateGateChangeRequest,
    SimulateTurnRequest,
    SimulateTurnResponse,
)
from app.seed_demo import seed_database
from app.services import bookings as booking_svc
from app.services.events import hub
from app.services.turn_runner import create_provider, finalize_call_session, process_caller_turn

router = APIRouter(prefix="/api", tags=["api"])

# Lightweight in-memory state per simulated dashboard call_sid
_SIM_STATES: dict[str, dict[str, Any]] = {}


@router.get("/state", response_model=DashboardStateOut)
async def get_dashboard_state(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DashboardStateOut:
    return DashboardStateOut(
        twilio_phone_number=settings.twilio_phone_number,
        llm_provider=settings.llm_provider if (settings.llm_provider == "gemini" and settings.gemini_api_key) else "mock",
        sms_enabled=settings.sms_enabled,
        transfer_enabled=settings.transfer_enabled,
        bookings=await booking_svc.get_all_bookings(db),
        calls=await booking_svc.get_recent_calls(db),
        sms_messages=await booking_svc.get_recent_sms(db),
    )


@router.post("/simulate/turn", response_model=SimulateTurnResponse)
async def simulate_turn(
    payload: SimulateTurnRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SimulateTurnResponse:
    """Interactive text simulator so judges/devs can test GateLine without dialing."""
    provider = create_provider(settings)
    runtime_state = _SIM_STATES.setdefault(payload.call_sid, {})
    result, latency_ms = await process_caller_turn(
        db,
        provider=provider,
        call_sid=payload.call_sid,
        user_text=payload.text,
        runtime_state=runtime_state,
        caller_phone_hash=None,
        caller_phone_e164=None,
        settings=settings,
    )
    if result.should_end_call:
        await finalize_call_session(db, call_sid=payload.call_sid)
        _SIM_STATES.pop(payload.call_sid, None)

    return SimulateTurnResponse(
        call_sid=payload.call_sid,
        reply=result.reply,
        latency_ms=latency_ms,
        tool_calls=[
            {"name": t.name, "args": t.args, "ok": bool(t.result.get("ok")), "latency_ms": t.latency_ms}
            for t in result.tool_invocations
        ],
        should_end_call=result.should_end_call,
        transfer_requested=result.transfer_requested,
        handoff_ref=result.handoff_ref,
    )


@router.post("/simulate/gate-change")
async def simulate_gate_change(
    payload: SimulateGateChangeRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    norm_pnr = booking_svc.normalize_pnr(payload.pnr)
    booking = await db.get(Booking, norm_pnr)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    flight = await db.get(Flight, booking.current_flight_no)
    if flight is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Flight not found")
    old_gate = flight.gate
    flight.gate = payload.new_gate.strip().upper()
    booking.version += 1
    await db.commit()

    out = await booking_svc.serialize_booking(db, booking)
    await hub.broadcast("booking_updated", out.model_dump(mode="json"))
    sms_res = await booking_svc.send_itinerary_sms(
        db,
        pnr=booking.pnr,
        custom_note=f"GATE CHANGE {old_gate}->{flight.gate}",
        settings=settings,
    )
    return {"ok": True, "old_gate": old_gate, "new_gate": flight.gate, "sms": sms_res}


@router.post("/admin/reset")
async def reset_demo_data(
    x_admin_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if settings.admin_reset_token and settings.app_env != "development":
        if x_admin_token != settings.admin_reset_token:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid reset token")
    _SIM_STATES.clear()
    await seed_database(db, reset=True)
    state = DashboardStateOut(
        twilio_phone_number=settings.twilio_phone_number,
        llm_provider=settings.llm_provider if (settings.llm_provider == "gemini" and settings.gemini_api_key) else "mock",
        sms_enabled=settings.sms_enabled,
        transfer_enabled=settings.transfer_enabled,
        bookings=await booking_svc.get_all_bookings(db),
        calls=await booking_svc.get_recent_calls(db),
        sms_messages=await booking_svc.get_recent_sms(db),
    )
    await hub.broadcast("state_reset", state.model_dump(mode="json"))
    return {"ok": True, "message": "Demo flights and bookings reset."}


@router.websocket("/ws/dashboard")
async def dashboard_ws(ws: WebSocket) -> None:
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        await hub.disconnect(ws)
