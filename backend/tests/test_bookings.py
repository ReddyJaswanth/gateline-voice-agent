from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db import create_engine, init_db
from app.models import Booking, Flight
from app.seed_demo import seed_database
from app.services import bookings as svc


@pytest.fixture
async def db_session() -> AsyncSession:
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    await init_db(engine)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await seed_database(session, reset=False)
        yield session
    await engine.dispose()


def test_normalize_pnr_phonetic_and_spaces() -> None:
    assert svc.normalize_pnr("TW402A") == "TW402A"
    assert svc.normalize_pnr("t w 4-0-2 a") == "TW402A"
    assert svc.normalize_pnr("Tango Whiskey four zero two Alpha") == "TW402A"
    assert svc.normalize_pnr("T as in Tango W as in Whiskey 402 Alpha") == "TW402A"


async def test_hero_rebooking_hold_confirm_voucher_sms(db_session: AsyncSession) -> None:
    settings = Settings(sms_enabled=False, _env_file=None)  # type: ignore[call-arg]

    found = await svc.lookup_booking(db_session, pnr="tango whiskey 4 0 2 alpha")
    assert found["ok"] is True
    assert found["pnr"] == "TW402A"
    assert found["final_destination"] == "SEA"

    # Searching tomorrow morning returns overnight GL-104 eligible for hotel voucher
    alts = await svc.search_alternatives(
        db_session, pnr="TW402A", window="tomorrow_morning", seat_pref="window", nonstop_only=True
    )
    assert alts["ok"] is True
    assert alts["options"][0]["flight_no"] == "GL-104"
    assert alts["options"][0]["hotel_voucher_eligible"] is True

    # Cannot confirm without holding first
    premature = await svc.confirm_rebooking(
        db_session, pnr="TW402A", flight_no="GL-104", seat_no="14A"
    )
    assert premature["ok"] is False
    assert premature["error"] == "NO_ACTIVE_HOLD"

    # Hold seat
    held = await svc.hold_seat(
        db_session, pnr="TW402A", flight_no="GL-104", seat_pref="window", settings=settings
    )
    assert held["ok"] is True
    before_flight = await db_session.get(Flight, "GL-104")
    assert before_flight is not None
    seats_before = before_flight.available_window_seats

    # Confirm exact held seat
    confirmed = await svc.confirm_rebooking(
        db_session, pnr="TW402A", flight_no="GL-104", seat_no=held["held_seat_no"]
    )
    assert confirmed["ok"] is True
    assert confirmed["confirmation_code"].startswith("GL-R")

    after_flight = await db_session.get(Flight, "GL-104")
    assert after_flight is not None
    assert after_flight.available_window_seats == seats_before - 1

    # Idempotent retry does not double-decrement inventory
    retry = await svc.confirm_rebooking(
        db_session, pnr="TW402A", flight_no="GL-104", seat_no=held["held_seat_no"]
    )
    assert retry["ok"] is True
    assert retry["already_confirmed"] is True
    assert after_flight.available_window_seats == seats_before - 1

    # Hotel voucher succeeds for overnight flight; duplicate returns already_issued
    v1 = await svc.issue_voucher(db_session, pnr="TW402A", voucher_type="HOTEL")
    v2 = await svc.issue_voucher(db_session, pnr="TW402A", voucher_type="HOTEL")
    assert v1["ok"] is True
    assert v2["already_issued"] is True

    # SMS preview logged cleanly
    sms = await svc.send_itinerary_sms(db_session, pnr="TW402A", settings=settings)
    assert sms["ok"] is True
    assert sms["delivery_mode"] == "MOCK_PREVIEW"
    assert "GL-104" in sms["body"]
    assert v1["code"] in sms["body"]


async def test_expired_hold_blocks_confirm(db_session: AsyncSession) -> None:
    held = await svc.hold_seat(db_session, pnr="TW402A", flight_no="GL-518", seat_pref="aisle")
    assert held["ok"] is True
    booking = await db_session.get(Booking, "TW402A")
    assert booking is not None
    booking.hold_expires_at = datetime.now(UTC) - timedelta(minutes=10)
    await db_session.commit()

    res = await svc.confirm_rebooking(
        db_session, pnr="TW402A", flight_no="GL-518", seat_no=held["held_seat_no"]
    )
    assert res["ok"] is False
    assert res["error"] == "HOLD_EXPIRED"


async def test_party_of_two_filters_single_window_seat(db_session: AsyncSession) -> None:
    # On GL-895, only 1 window seat is left -> excluded for party of 2 requesting window
    res = await svc.search_alternatives(
        db_session, pnr="GL881B", window="tonight", seat_pref="window"
    )
    assert res["ok"] is True
    assert res["options"] == []

    # Aisle search finds GL-895 (3 aisle seats available)
    aisle = await svc.search_alternatives(
        db_session, pnr="GL881B", window="tonight", seat_pref="aisle"
    )
    assert aisle["options"][0]["flight_no"] == "GL-895"


async def test_ineligible_hotel_voucher_refused(db_session: AsyncSession) -> None:
    # FR305C is delayed 140m (meal eligible) but NOT canceled or overnight (hotel ineligible)
    meal = await svc.issue_voucher(db_session, pnr="FR305C", voucher_type="MEAL")
    hotel = await svc.issue_voucher(db_session, pnr="FR305C", voucher_type="HOTEL")
    assert meal["ok"] is True
    assert hotel["ok"] is False
    assert hotel["eligible"] is False


async def test_complex_service_needs_handoff_high_urgency(db_session: AsyncSession) -> None:
    res = await svc.request_human_handoff(
        db_session,
        pnr="TW402A",
        reason_code="SPECIAL_ASSISTANCE",
        summary="Caller requires wheelchair boarding assistance.",
    )
    assert res["ok"] is True
    assert res["urgency"] == "HIGH"
    assert res["handoff_ref"].startswith("HO-")
    assert res["transfer_status"] == "SIMULATED"
