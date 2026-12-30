from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.models import (
    Booking,
    BookingStatus,
    CallOutcome,
    CallSession,
    Flight,
    FlightStatus,
    HandoffReason,
    HandoffUrgency,
    SmsLog,
    TranscriptEvent,
    TransferStatus,
    Voucher,
    VoucherType,
)
from app.schemas import (
    BookingOut,
    CallSessionOut,
    FlightOut,
    SmsLogOut,
    TranscriptEventOut,
    VoucherOut,
)
from app.services.events import hub

PHONETIC_WORDS = {
    "alpha": "A",
    "bravo": "B",
    "charlie": "C",
    "delta": "D",
    "echo": "E",
    "foxtrot": "F",
    "golf": "G",
    "hotel": "H",
    "india": "I",
    "juliet": "J",
    "kilo": "K",
    "lima": "L",
    "mike": "M",
    "november": "N",
    "oscar": "O",
    "papa": "P",
    "quebec": "Q",
    "romeo": "R",
    "sierra": "S",
    "tango": "T",
    "uniform": "U",
    "victor": "V",
    "whiskey": "W",
    "xray": "X",
    "x-ray": "X",
    "yankee": "Y",
    "zulu": "Z",
    "zero": "0",
    "oh": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}

HIGH_URGENCY_REASONS = {
    HandoffReason.SPECIAL_ASSISTANCE.value,
    HandoffReason.UNACCOMPANIED_MINOR.value,
    HandoffReason.BEREAVEMENT_OR_EMERGENCY.value,
}


def hash_phone(phone_e164: str | None) -> str | None:
    if not phone_e164:
        return None
    normalized = re.sub(r"[^+\d]", "", phone_e164)
    if not normalized:
        return None
    return hashlib.sha256(f"gateline:{normalized}".encode()).hexdigest()


def normalize_pnr(raw: str | None) -> str:
    """Normalize spoken/phonetic PNRs like 'Tango Whiskey 4-0-2 A' -> 'TW402A'."""
    if not raw:
        return ""
    cleaned = raw.strip()
    # Handle "T as in Tango" patterns first
    cleaned = re.sub(r"\b[a-zA-Z]\s+as\s+in\s+([a-zA-Z]+)\b", r"\1", cleaned, flags=re.I)
    tokens = re.split(r"[\s,.;:\-/]+", cleaned)
    chars: list[str] = []
    for tok in tokens:
        if not tok:
            continue
        low = tok.lower()
        if low in PHONETIC_WORDS:
            chars.append(PHONETIC_WORDS[low])
        else:
            chars.append(re.sub(r"[^A-Za-z0-9]", "", tok).upper())
    return "".join(chars)[:8]


def _flight_to_out(flight: Flight) -> FlightOut:
    return FlightOut(
        flight_no=flight.flight_no,
        origin=flight.origin,
        destination=flight.destination,
        origin_city=flight.origin_city,
        destination_city=flight.destination_city,
        scheduled_dep=flight.scheduled_dep,
        scheduled_arr=flight.scheduled_arr,
        estimated_dep=flight.estimated_dep,
        estimated_arr=flight.estimated_arr,
        status=flight.status,
        delay_minutes=flight.delay_minutes,
        disruption_reason=flight.disruption_reason,
        gate=flight.gate,
        aircraft=flight.aircraft,
        stops=flight.stops,
        travel_window=flight.travel_window,
        available_window_seats=flight.available_window_seats,
        available_aisle_seats=flight.available_aisle_seats,
        is_overnight=flight.is_overnight,
    )


def _voucher_to_out(v: Voucher) -> VoucherOut:
    return VoucherOut(
        id=v.id,
        pnr=v.pnr,
        type=v.type,
        amount_usd=v.amount_usd,
        code=v.code,
        description=v.description,
        issued_at=v.issued_at,
    )


async def serialize_booking(session: AsyncSession, booking: Booking) -> BookingOut:
    orig = await session.get(Flight, booking.original_flight_no)
    curr = await session.get(Flight, booking.current_flight_no)
    conn = (
        await session.get(Flight, booking.connection_flight_no)
        if booking.connection_flight_no
        else None
    )
    assert orig is not None and curr is not None
    vouchers = list(
        (
            await session.scalars(
                select(Voucher).where(Voucher.pnr == booking.pnr).order_by(Voucher.id)
            )
        ).all()
    )
    return BookingOut(
        pnr=booking.pnr,
        passenger_name=booking.passenger_name,
        last_name=booking.last_name,
        party_size=booking.party_size,
        status=booking.status,
        seat_no=booking.seat_no,
        seat_pref=booking.seat_pref,
        scenario_note=booking.scenario_note,
        original_flight=_flight_to_out(orig),
        connection_flight=_flight_to_out(conn) if conn else None,
        current_flight=_flight_to_out(curr),
        held_flight_no=booking.held_flight_no,
        held_seat_no=booking.held_seat_no,
        held_seat_pref=booking.held_seat_pref,
        hold_expires_at=booking.hold_expires_at,
        confirmation_code=booking.confirmation_code,
        version=booking.version,
        vouchers=[_voucher_to_out(v) for v in vouchers],
        updated_at=booking.updated_at,
    )


async def get_all_bookings(session: AsyncSession) -> list[BookingOut]:
    rows = list((await session.scalars(select(Booking).order_by(Booking.pnr))).all())
    return [await serialize_booking(session, b) for b in rows]


async def get_recent_calls(session: AsyncSession, limit: int = 12) -> list[CallSessionOut]:
    calls = list(
        (await session.scalars(select(CallSession).order_by(desc(CallSession.started_at)).limit(limit)))
        .all()
    )
    result: list[CallSessionOut] = []
    for c in calls:
        events = list(
            (
                await session.scalars(
                    select(TranscriptEvent)
                    .where(TranscriptEvent.call_sid == c.call_sid)
                    .order_by(TranscriptEvent.seq)
                )
            ).all()
        )
        summary = json.loads(c.handoff_summary_json) if c.handoff_summary_json else None
        result.append(
            CallSessionOut(
                call_sid=c.call_sid,
                pnr=c.pnr,
                started_at=c.started_at,
                ended_at=c.ended_at,
                turn_count=c.turn_count,
                barge_in_count=c.barge_in_count,
                avg_latency_ms=c.avg_latency_ms,
                outcome=c.outcome,
                handoff_ref=c.handoff_ref,
                handoff_reason_code=c.handoff_reason_code,
                handoff_urgency=c.handoff_urgency,
                handoff_summary=summary,
                transfer_status=c.transfer_status,
                events=[
                    TranscriptEventOut(
                        id=e.id,
                        call_sid=e.call_sid,
                        seq=e.seq,
                        role=e.role,
                        content=e.content,
                        tool_name=e.tool_name,
                        latency_ms=e.latency_ms,
                        created_at=e.created_at,
                    )
                    for e in events
                ],
            )
        )
    return result


async def get_recent_sms(session: AsyncSession, limit: int = 20) -> list[SmsLogOut]:
    rows = list(
        (await session.scalars(select(SmsLog).order_by(desc(SmsLog.created_at)).limit(limit))).all()
    )
    return [
        SmsLogOut(
            id=r.id,
            pnr=r.pnr,
            call_sid=r.call_sid,
            body=r.body,
            delivery_mode=r.delivery_mode,
            twilio_sid=r.twilio_sid,
            error_message=r.error_message,
            created_at=r.created_at,
        )
        for r in rows
    ]


async def _final_destination(session: AsyncSession, booking: Booking) -> str:
    if booking.connection_flight_no:
        conn = await session.get(Flight, booking.connection_flight_no)
        if conn:
            return conn.destination
    orig = await session.get(Flight, booking.original_flight_no)
    return orig.destination if orig else ""


def _assign_seat(flight_no: str, seat_pref: str, party_size: int) -> str:
    row_base = 10 + (sum(ord(c) for c in flight_no) % 10)
    if party_size >= 2:
        if seat_pref == "aisle":
            return f"{row_base}C, {row_base}D"
        return f"{row_base}A, {row_base}B"
    return f"{row_base}A" if seat_pref == "window" else f"{row_base}C"


def _send_twilio_sms_sync(settings: Settings, to_phone: str, body: str) -> str:
    from twilio.rest import Client

    client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
    msg = client.messages.create(body=body, from_=settings.twilio_phone_number, to=to_phone)
    return str(msg.sid)


def _is_hold_expired(expires_at: datetime | None) -> bool:
    if expires_at is None:
        return True
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return datetime.now(UTC) > expires_at


async def _voucher_eligibility(
    session: AsyncSession, booking: Booking
) -> dict[str, bool]:
    orig = await session.get(Flight, booking.original_flight_no)
    curr = await session.get(Flight, booking.current_flight_no)
    held = (
        await session.get(Flight, booking.held_flight_no) if booking.held_flight_no else None
    )
    delay = orig.delay_minutes if orig else 0
    canceled = orig.status == FlightStatus.CANCELED.value if orig else False
    overnight = bool((curr and curr.is_overnight) or (held and held.is_overnight))
    return {
        "meal": canceled or delay >= 120,
        "hotel": canceled or overnight,
    }


async def lookup_booking(
    session: AsyncSession,
    *,
    pnr: str | None = None,
    last_name: str | None = None,
    caller_phone_hash: str | None = None,
    call_sid: str | None = None,
) -> dict[str, Any]:
    booking: Booking | None = None
    norm_pnr = normalize_pnr(pnr)
    if norm_pnr:
        booking = await session.get(Booking, norm_pnr)
    if booking is None and last_name:
        target = last_name.strip().lower()
        booking = await session.scalar(
            select(Booking).where(Booking.last_name.ilike(target))
        )
    if booking is None and caller_phone_hash and not norm_pnr and not last_name:
        booking = await session.scalar(
            select(Booking)
            .where(Booking.caller_phone_hash == caller_phone_hash)
            .order_by(desc(Booking.updated_at))
        )

    if booking is None:
        return {
            "ok": False,
            "error": "BOOKING_NOT_FOUND",
            "message": "No booking matched that code or last name. Ask the caller to repeat it once.",
        }

    # Link returning caller phone hash so future calls remember this booking
    if caller_phone_hash and booking.caller_phone_hash != caller_phone_hash:
        booking.caller_phone_hash = caller_phone_hash
    if call_sid:
        call = await session.get(CallSession, call_sid)
        if call:
            call.pnr = booking.pnr
    await session.commit()

    out = await serialize_booking(session, booking)
    eligibility = await _voucher_eligibility(session, booking)
    await hub.broadcast("booking_updated", out.model_dump(mode="json"))

    final_dest = await _final_destination(session, booking)
    return {
        "ok": True,
        "pnr": booking.pnr,
        "passenger_name": booking.passenger_name,
        "party_size": booking.party_size,
        "status": booking.status,
        "original_flight": out.original_flight.model_dump(),
        "connection_flight": out.connection_flight.model_dump() if out.connection_flight else None,
        "current_flight": out.current_flight.model_dump(),
        "final_destination": final_dest,
        "seat_no": booking.seat_no,
        "confirmation_code": booking.confirmation_code,
        "held_flight_no": booking.held_flight_no,
        "held_seat_no": booking.held_seat_no,
        "vouchers": [v.model_dump(mode="json") for v in out.vouchers],
        "voucher_eligibility": eligibility,
    }


async def search_alternatives(
    session: AsyncSession,
    *,
    pnr: str,
    window: str = "any",
    seat_pref: str | None = None,
    nonstop_only: bool = False,
) -> dict[str, Any]:
    norm_pnr = normalize_pnr(pnr)
    booking = await session.get(Booking, norm_pnr)
    if booking is None:
        return {"ok": False, "error": "BOOKING_NOT_FOUND"}

    orig = await session.get(Flight, booking.original_flight_no)
    assert orig is not None
    final_dest = await _final_destination(session, booking)

    query = select(Flight).where(
        Flight.origin == orig.origin,
        Flight.destination == final_dest,
        Flight.status == FlightStatus.ON_TIME.value,
    )
    if window in {"tonight", "tomorrow_morning"}:
        query = query.where(Flight.travel_window == window)
    if nonstop_only:
        query = query.where(Flight.stops == 0)

    candidates = list((await session.scalars(query)).all())
    options: list[dict[str, Any]] = []
    for f in candidates:
        win_ok = f.available_window_seats >= booking.party_size
        aisle_ok = f.available_aisle_seats >= booking.party_size
        if not (win_ok or aisle_ok):
            continue
        if seat_pref == "window" and not win_ok:
            continue
        if seat_pref == "aisle" and not aisle_ok:
            continue
        options.append(
            {
                "flight_no": f.flight_no,
                "origin": f.origin,
                "destination": f.destination,
                "departure": f.scheduled_dep,
                "arrival": f.scheduled_arr,
                "window": f.travel_window,
                "stops": f.stops,
                "gate": f.gate,
                "window_seats_left": f.available_window_seats,
                "aisle_seats_left": f.available_aisle_seats,
                "change_fee_usd": 0,
                "hotel_voucher_eligible": f.is_overnight,
            }
        )

    # Sort: nonstop first, tonight first, earlier departure
    options.sort(key=lambda o: (o["stops"], 0 if o["window"] == "tonight" else 1, o["flight_no"]))
    options = options[:3]

    if booking.status == BookingStatus.DELAYED.value and options:
        booking.status = BookingStatus.OPTIONS_SHOWN.value
        booking.version += 1
        await session.commit()
        out = await serialize_booking(session, booking)
        await hub.broadcast("booking_updated", out.model_dump(mode="json"))

    eligibility = await _voucher_eligibility(session, booking)
    return {
        "ok": True,
        "pnr": booking.pnr,
        "party_size": booking.party_size,
        "origin": orig.origin,
        "destination": final_dest,
        "options": options,
        "meal_voucher_eligible": eligibility["meal"],
    }


async def hold_seat(
    session: AsyncSession,
    *,
    pnr: str,
    flight_no: str,
    seat_pref: str = "window",
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    norm_pnr = normalize_pnr(pnr)
    flight_code = flight_no.strip().upper()
    if not flight_code.startswith("GL-") and flight_code.startswith("GL"):
        flight_code = "GL-" + flight_code[2:]

    booking = await session.get(Booking, norm_pnr)
    if booking is None:
        return {"ok": False, "error": "BOOKING_NOT_FOUND"}
    flight = await session.get(Flight, flight_code)
    if flight is None or flight.status != FlightStatus.ON_TIME.value:
        return {"ok": False, "error": "FLIGHT_UNAVAILABLE", "flight_no": flight_code}

    pref = "aisle" if seat_pref.lower().startswith("aisle") else "window"
    avail = flight.available_window_seats if pref == "window" else flight.available_aisle_seats
    if avail < booking.party_size:
        alt_pref = "aisle" if pref == "window" else "window"
        alt_avail = (
            flight.available_window_seats if alt_pref == "window" else flight.available_aisle_seats
        )
        return {
            "ok": False,
            "error": "SEAT_TYPE_SOLD_OUT",
            "message": f"No {pref} seats left for party of {booking.party_size} on {flight.flight_no}.",
            "alternative_seat_pref": alt_pref if alt_avail >= booking.party_size else None,
        }

    seat_no = _assign_seat(flight.flight_no, pref, booking.party_size)
    expires = datetime.now(UTC) + timedelta(seconds=cfg.hold_ttl_seconds)
    booking.held_flight_no = flight.flight_no
    booking.held_seat_no = seat_no
    booking.held_seat_pref = pref
    booking.hold_expires_at = expires
    booking.status = BookingStatus.SEAT_HELD.value
    booking.version += 1
    await session.commit()

    out = await serialize_booking(session, booking)
    await hub.broadcast("booking_updated", out.model_dump(mode="json"))

    return {
        "ok": True,
        "pnr": booking.pnr,
        "held_flight_no": flight.flight_no,
        "held_seat_no": seat_no,
        "seat_pref": pref,
        "departure": flight.scheduled_dep,
        "arrival": flight.scheduled_arr,
        "gate": flight.gate,
        "change_fee_usd": 0,
        "hotel_voucher_eligible": flight.is_overnight,
        "hold_expires_at": expires.isoformat(),
    }


async def confirm_rebooking(
    session: AsyncSession,
    *,
    pnr: str,
    flight_no: str,
    seat_no: str,
) -> dict[str, Any]:
    norm_pnr = normalize_pnr(pnr)
    flight_code = flight_no.strip().upper()
    if not flight_code.startswith("GL-") and flight_code.startswith("GL"):
        flight_code = "GL-" + flight_code[2:]

    booking = await session.get(Booking, norm_pnr)
    if booking is None:
        return {"ok": False, "error": "BOOKING_NOT_FOUND"}

    # Idempotent return if already confirmed onto the same flight and seat
    if (
        booking.status == BookingStatus.REBOOKED.value
        and booking.current_flight_no == flight_code
        and booking.seat_no == seat_no
    ):
        curr = await session.get(Flight, flight_code)
        return {
            "ok": True,
            "already_confirmed": True,
            "pnr": booking.pnr,
            "flight_no": booking.current_flight_no,
            "seat_no": booking.seat_no,
            "gate": curr.gate if curr else "",
            "departure": curr.scheduled_dep if curr else "",
            "confirmation_code": booking.confirmation_code,
        }

    if booking.status != BookingStatus.SEAT_HELD.value or not booking.held_flight_no:
        return {
            "ok": False,
            "error": "NO_ACTIVE_HOLD",
            "message": "Hold a seat and read it back to the caller before confirming.",
        }

    if booking.held_flight_no != flight_code or booking.held_seat_no != seat_no:
        return {
            "ok": False,
            "error": "HOLD_MISMATCH",
            "held_flight_no": booking.held_flight_no,
            "held_seat_no": booking.held_seat_no,
        }

    if _is_hold_expired(booking.hold_expires_at):
        booking.status = BookingStatus.OPTIONS_SHOWN.value
        booking.held_flight_no = None
        booking.held_seat_no = None
        booking.held_seat_pref = None
        booking.hold_expires_at = None
        booking.version += 1
        await session.commit()
        return {
            "ok": False,
            "error": "HOLD_EXPIRED",
            "message": "The 5-minute seat hold expired. Please re-hold the seat.",
        }

    flight = await session.get(Flight, flight_code)
    if flight is None:
        return {"ok": False, "error": "FLIGHT_UNAVAILABLE"}

    pref = booking.held_seat_pref or "window"
    avail = flight.available_window_seats if pref == "window" else flight.available_aisle_seats
    if avail < booking.party_size:
        return {
            "ok": False,
            "error": "SEAT_SOLD_OUT",
            "message": "That seat was just taken. Offer another flight or seat type.",
        }

    # Atomically decrement seat count and commit rebooking
    if pref == "window":
        flight.available_window_seats -= booking.party_size
    else:
        flight.available_aisle_seats -= booking.party_size

    booking.current_flight_no = flight.flight_no
    booking.seat_no = seat_no
    booking.seat_pref = pref
    booking.status = BookingStatus.REBOOKED.value
    booking.confirmation_code = f"GL-R{secrets.randbelow(900) + 100}{secrets.choice('ABCDEFGHJKMNPQRSTUV')}"
    booking.held_flight_no = None
    booking.held_seat_no = None
    booking.held_seat_pref = None
    booking.hold_expires_at = None
    booking.version += 1
    await session.commit()

    out = await serialize_booking(session, booking)
    await hub.broadcast("booking_updated", out.model_dump(mode="json"))

    return {
        "ok": True,
        "pnr": booking.pnr,
        "flight_no": flight.flight_no,
        "departure": flight.scheduled_dep,
        "arrival": flight.scheduled_arr,
        "gate": flight.gate,
        "seat_no": booking.seat_no,
        "change_fee_usd": 0,
        "confirmation_code": booking.confirmation_code,
        "hotel_voucher_eligible": flight.is_overnight,
    }


async def issue_voucher(
    session: AsyncSession,
    *,
    pnr: str,
    voucher_type: str,
) -> dict[str, Any]:
    norm_pnr = normalize_pnr(pnr)
    booking = await session.get(Booking, norm_pnr)
    if booking is None:
        return {"ok": False, "error": "BOOKING_NOT_FOUND"}

    vtype = voucher_type.strip().upper()
    if vtype not in {VoucherType.MEAL.value, VoucherType.HOTEL.value}:
        return {"ok": False, "error": "INVALID_VOUCHER_TYPE"}

    existing = await session.scalar(
        select(Voucher).where(Voucher.pnr == norm_pnr, Voucher.type == vtype)
    )
    if existing:
        return {
            "ok": True,
            "already_issued": True,
            "type": existing.type,
            "amount_usd": existing.amount_usd,
            "code": existing.code,
            "description": existing.description,
        }

    eligibility = await _voucher_eligibility(session, booking)
    if vtype == "MEAL" and not eligibility["meal"]:
        return {
            "ok": False,
            "eligible": False,
            "reason": "Meal vouchers require a delay of 2 hours or more.",
        }
    if vtype == "HOTEL" and not eligibility["hotel"]:
        return {
            "ok": False,
            "eligible": False,
            "reason": "Hotel vouchers require a canceled flight or overnight rebooking.",
        }

    amount = 25 * booking.party_size if vtype == "MEAL" else 180
    code = f"{vtype}-{secrets.randbelow(900) + 100}{secrets.choice('ABCDEFGHJKMNPQRSTUV')}"
    desc_text = (
        f"GateLine Air ${amount} airport dining credit"
        if vtype == "MEAL"
        else "GateLine Partner Airport Hotel — 1 standard night"
    )
    voucher = Voucher(
        pnr=booking.pnr,
        type=vtype,
        amount_usd=amount,
        code=code,
        description=desc_text,
    )
    session.add(voucher)
    await session.commit()

    out = await serialize_booking(session, booking)
    await hub.broadcast("booking_updated", out.model_dump(mode="json"))

    return {
        "ok": True,
        "type": voucher.type,
        "amount_usd": voucher.amount_usd,
        "code": voucher.code,
        "description": voucher.description,
    }


async def send_itinerary_sms(
    session: AsyncSession,
    *,
    pnr: str,
    call_sid: str | None = None,
    to_phone_e164: str | None = None,
    custom_note: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    norm_pnr = normalize_pnr(pnr)
    booking = await session.get(Booking, norm_pnr)
    if booking is None:
        return {"ok": False, "error": "BOOKING_NOT_FOUND"}
    curr = await session.get(Flight, booking.current_flight_no)
    assert curr is not None
    vouchers = list(
        (await session.scalars(select(Voucher).where(Voucher.pnr == booking.pnr))).all()
    )
    voucher_part = (
        " | Vouchers: " + ", ".join(f"{v.type} {v.code}" for v in vouchers) if vouchers else ""
    )
    conf_part = f" | Conf {booking.confirmation_code}" if booking.confirmation_code else ""
    prefix = f"{custom_note} | " if custom_note else ""
    body = (
        f"{prefix}GateLine Air ({booking.pnr}): {curr.flight_no} "
        f"{curr.origin}->{curr.destination} Dep {curr.scheduled_dep}, "
        f"Gate {curr.gate}, Seat {booking.seat_no}, Fee $0"
        f"{conf_part}{voucher_part}"
    )

    delivery_mode = "MOCK_PREVIEW"
    twilio_sid: str | None = None
    error_message: str | None = None
    if to_phone_e164 and cfg.is_sms_allowed(to_phone_e164):
        try:
            twilio_sid = await asyncio.to_thread(
                _send_twilio_sms_sync, cfg, to_phone_e164, body
            )
            delivery_mode = "LIVE_TWILIO"
        except Exception as exc:  # SMS failure must never roll back a confirmed booking
            error_message = str(exc)[:180]
            delivery_mode = "MOCK_PREVIEW"

    sms = SmsLog(
        pnr=booking.pnr,
        call_sid=call_sid,
        body=body,
        delivery_mode=delivery_mode,
        twilio_sid=twilio_sid,
        error_message=error_message,
    )
    session.add(sms)
    await session.commit()
    await session.refresh(sms)

    payload = SmsLogOut(
        id=sms.id,
        pnr=sms.pnr,
        call_sid=sms.call_sid,
        body=sms.body,
        delivery_mode=sms.delivery_mode,
        twilio_sid=sms.twilio_sid,
        error_message=sms.error_message,
        created_at=sms.created_at,
    )
    await hub.broadcast("sms_sent", payload.model_dump(mode="json"))

    return {
        "ok": True,
        "delivery_mode": delivery_mode,
        "body": body,
        "twilio_sid": twilio_sid,
        "warning": error_message,
    }


async def request_human_handoff(
    session: AsyncSession,
    *,
    reason_code: str,
    summary: str,
    pnr: str | None = None,
    urgency: str | None = None,
    call_sid: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    valid_reasons = {r.value for r in HandoffReason}
    code = reason_code.strip().upper()
    if code not in valid_reasons:
        code = HandoffReason.CALLER_REQUESTED.value

    resolved_urgency = (
        HandoffUrgency.HIGH.value
        if code in HIGH_URGENCY_REASONS or (urgency and urgency.upper() == "HIGH")
        else HandoffUrgency.NORMAL.value
    )
    handoff_ref = f"HO-{secrets.randbelow(9000) + 1000}"

    norm_pnr = normalize_pnr(pnr)
    booking = await session.get(Booking, norm_pnr) if norm_pnr else None
    if booking:
        booking.status = BookingStatus.HANDOFF_REQUESTED.value
        booking.version += 1

    transfer_status = (
        TransferStatus.ATTEMPTED.value
        if cfg.transfer_enabled and cfg.transfer_agent_phone_number
        else TransferStatus.SIMULATED.value
    )
    brief = {
        "handoff_ref": handoff_ref,
        "pnr": booking.pnr if booking else None,
        "passenger_name": booking.passenger_name if booking else "Unidentified caller",
        "reason_code": code,
        "urgency": resolved_urgency,
        "summary": summary.strip()[:500],
        "current_flight_no": booking.current_flight_no if booking else None,
        "held_flight_no": booking.held_flight_no if booking else None,
        "transfer_status": transfer_status,
    }

    if call_sid:
        call = await session.get(CallSession, call_sid)
        if call:
            call.outcome = CallOutcome.HANDOFF.value
            call.handoff_ref = handoff_ref
            call.handoff_reason_code = code
            call.handoff_urgency = resolved_urgency
            call.handoff_summary_json = json.dumps(brief)
            call.transfer_status = transfer_status
            if booking:
                call.pnr = booking.pnr

    await session.commit()

    if booking:
        out = await serialize_booking(session, booking)
        await hub.broadcast("booking_updated", out.model_dump(mode="json"))
    await hub.broadcast("handoff_created", brief)

    return {
        "ok": True,
        "handoff_ref": handoff_ref,
        "reason_code": code,
        "urgency": resolved_urgency,
        "transfer_enabled": transfer_status == TransferStatus.ATTEMPTED.value,
        "transfer_status": transfer_status,
    }
