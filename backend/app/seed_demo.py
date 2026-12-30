from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db import get_engine, get_session_factory, init_db
from app.models import (
    Booking,
    BookingStatus,
    CallSession,
    Flight,
    FlightStatus,
    SmsLog,
    TranscriptEvent,
    Voucher,
)

DEMO_FLIGHTS: list[dict] = [
    # Hero scenario TW402A: SFO -> ORD -> SEA (original delayed, misses connection)
    {
        "flight_no": "GL-402",
        "origin": "SFO",
        "destination": "ORD",
        "origin_city": "San Francisco",
        "destination_city": "Chicago",
        "scheduled_dep": "5:15 PM",
        "scheduled_arr": "11:20 PM",
        "estimated_dep": "8:25 PM",
        "estimated_arr": "2:30 AM",
        "status": FlightStatus.DELAYED.value,
        "delay_minutes": 190,
        "disruption_reason": "Late incoming aircraft due to Bay Area fog",
        "gate": "A14",
        "aircraft": "Airbus A321neo",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 2,
        "available_aisle_seats": 3,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-409",
        "origin": "ORD",
        "destination": "SEA",
        "origin_city": "Chicago",
        "destination_city": "Seattle",
        "scheduled_dep": "12:10 AM",
        "scheduled_arr": "2:35 AM",
        "estimated_dep": "12:10 AM",
        "estimated_arr": "2:35 AM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "C9",
        "aircraft": "Boeing 737 MAX 8",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 4,
        "available_aisle_seats": 4,
        "is_overnight": False,
    },
    # Alternatives for SFO -> SEA
    {
        "flight_no": "GL-518",
        "origin": "SFO",
        "destination": "SEA",
        "origin_city": "San Francisco",
        "destination_city": "Seattle",
        "scheduled_dep": "8:40 PM",
        "scheduled_arr": "11:05 PM",
        "estimated_dep": "8:40 PM",
        "estimated_arr": "11:05 PM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "B12",
        "aircraft": "Airbus A320neo",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 2,
        "available_aisle_seats": 5,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-530",
        "origin": "SFO",
        "destination": "SEA",
        "origin_city": "San Francisco",
        "destination_city": "Seattle",
        "scheduled_dep": "9:55 PM",
        "scheduled_arr": "12:20 AM",
        "estimated_dep": "9:55 PM",
        "estimated_arr": "12:20 AM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "B07",
        "aircraft": "Embraer E175",
        "stops": 1,
        "travel_window": "tonight",
        "available_window_seats": 3,
        "available_aisle_seats": 3,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-104",
        "origin": "SFO",
        "destination": "SEA",
        "origin_city": "San Francisco",
        "destination_city": "Seattle",
        "scheduled_dep": "7:15 AM",
        "scheduled_arr": "9:35 AM",
        "estimated_dep": "7:15 AM",
        "estimated_arr": "9:35 AM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "A04",
        "aircraft": "Airbus A321neo",
        "stops": 0,
        "travel_window": "tomorrow_morning",
        "available_window_seats": 6,
        "available_aisle_seats": 6,
        "is_overnight": True,
    },
    # Party-of-2 scenario GL881B: JFK -> AUS (canceled)
    {
        "flight_no": "GL-881",
        "origin": "JFK",
        "destination": "AUS",
        "origin_city": "New York",
        "destination_city": "Austin",
        "scheduled_dep": "4:30 PM",
        "scheduled_arr": "7:40 PM",
        "estimated_dep": "CANCELED",
        "estimated_arr": "CANCELED",
        "status": FlightStatus.CANCELED.value,
        "delay_minutes": 360,
        "disruption_reason": "Severe thunderstorms near Austin",
        "gate": "D05",
        "aircraft": "Boeing 737 MAX 8",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 0,
        "available_aisle_seats": 0,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-895",
        "origin": "JFK",
        "destination": "AUS",
        "origin_city": "New York",
        "destination_city": "Austin",
        "scheduled_dep": "9:10 PM",
        "scheduled_arr": "12:15 AM",
        "estimated_dep": "9:10 PM",
        "estimated_arr": "12:15 AM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "D11",
        "aircraft": "Airbus A321neo",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 1,
        "available_aisle_seats": 3,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-212",
        "origin": "JFK",
        "destination": "AUS",
        "origin_city": "New York",
        "destination_city": "Austin",
        "scheduled_dep": "8:05 AM",
        "scheduled_arr": "11:10 AM",
        "estimated_dep": "8:05 AM",
        "estimated_arr": "11:10 AM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "D02",
        "aircraft": "Airbus A321neo",
        "stops": 0,
        "travel_window": "tomorrow_morning",
        "available_window_seats": 4,
        "available_aisle_seats": 4,
        "is_overnight": True,
    },
    # Amenities scenario FR305C: DEN -> BOS (delayed 2h 20m)
    {
        "flight_no": "GL-305",
        "origin": "DEN",
        "destination": "BOS",
        "origin_city": "Denver",
        "destination_city": "Boston",
        "scheduled_dep": "3:50 PM",
        "scheduled_arr": "9:30 PM",
        "estimated_dep": "6:10 PM",
        "estimated_arr": "11:50 PM",
        "status": FlightStatus.DELAYED.value,
        "delay_minutes": 140,
        "disruption_reason": "Crew scheduling delay from Denver weather",
        "gate": "B22",
        "aircraft": "Boeing 737-900",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 3,
        "available_aisle_seats": 4,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-319",
        "origin": "DEN",
        "destination": "BOS",
        "origin_city": "Denver",
        "destination_city": "Boston",
        "scheduled_dep": "7:30 AM",
        "scheduled_arr": "1:05 PM",
        "estimated_dep": "7:30 AM",
        "estimated_arr": "1:05 PM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "B15",
        "aircraft": "Airbus A320neo",
        "stops": 0,
        "travel_window": "tomorrow_morning",
        "available_window_seats": 5,
        "available_aisle_seats": 5,
        "is_overnight": True,
    },
    # Returning-caller scenario CB909D: LAX -> DEN (already rebooked on GL-612)
    {
        "flight_no": "GL-601",
        "origin": "LAX",
        "destination": "DEN",
        "origin_city": "Los Angeles",
        "destination_city": "Denver",
        "scheduled_dep": "4:00 PM",
        "scheduled_arr": "7:20 PM",
        "estimated_dep": "CANCELED",
        "estimated_arr": "CANCELED",
        "status": FlightStatus.CANCELED.value,
        "delay_minutes": 240,
        "disruption_reason": "Mechanical inspection required",
        "gate": "E01",
        "aircraft": "Boeing 737-800",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 0,
        "available_aisle_seats": 0,
        "is_overnight": False,
    },
    {
        "flight_no": "GL-612",
        "origin": "LAX",
        "destination": "DEN",
        "origin_city": "Los Angeles",
        "destination_city": "Denver",
        "scheduled_dep": "7:30 PM",
        "scheduled_arr": "10:45 PM",
        "estimated_dep": "7:30 PM",
        "estimated_arr": "10:45 PM",
        "status": FlightStatus.ON_TIME.value,
        "delay_minutes": 0,
        "disruption_reason": "",
        "gate": "C04",
        "aircraft": "Airbus A321neo",
        "stops": 0,
        "travel_window": "tonight",
        "available_window_seats": 3,
        "available_aisle_seats": 4,
        "is_overnight": False,
    },
]

DEMO_BOOKINGS: list[dict] = [
    {
        "pnr": "TW402A",
        "passenger_name": "Maya Patel",
        "last_name": "Patel",
        "party_size": 1,
        "original_flight_no": "GL-402",
        "connection_flight_no": "GL-409",
        "current_flight_no": "GL-402",
        "seat_no": "18C",
        "seat_pref": "aisle",
        "status": BookingStatus.DELAYED.value,
        "scenario_note": "Hero demo: delayed 3h 10m, misses ORD→SEA connection. Try interrupting to switch to tomorrow morning + hotel voucher!",
    },
    {
        "pnr": "GL881B",
        "passenger_name": "Jordan Kim",
        "last_name": "Kim",
        "party_size": 2,
        "original_flight_no": "GL-881",
        "connection_flight_no": None,
        "current_flight_no": "GL-881",
        "seat_no": "22A, 22B",
        "seat_pref": "window",
        "status": BookingStatus.DELAYED.value,
        "scenario_note": "Party of 2 on a canceled JFK→AUS flight. Tests multi-seat search & overnight hotel + meal vouchers.",
    },
    {
        "pnr": "FR305C",
        "passenger_name": "Priya Nair",
        "last_name": "Nair",
        "party_size": 1,
        "original_flight_no": "GL-305",
        "connection_flight_no": None,
        "current_flight_no": "GL-305",
        "seat_no": "27B",
        "seat_pref": "aisle",
        "status": BookingStatus.DELAYED.value,
        "scenario_note": "Delayed 2h 20m DEN→BOS. Eligible for $25 meal voucher; swap to tomorrow morning GL-319 for hotel voucher.",
    },
    {
        "pnr": "CB909D",
        "passenger_name": "Sam Rivera",
        "last_name": "Rivera",
        "party_size": 1,
        "original_flight_no": "GL-601",
        "connection_flight_no": None,
        "current_flight_no": "GL-612",
        "seat_no": "9C",
        "seat_pref": "aisle",
        "status": BookingStatus.REBOOKED.value,
        "confirmation_code": "GL-R909K",
        "scenario_note": "Already rebooked returning traveler. Tests call-back continuity, SMS resend, or complex-service escalation.",
    },
]


async def seed_database(session: AsyncSession, reset: bool = False) -> None:
    if reset:
        await session.execute(delete(TranscriptEvent))
        await session.execute(delete(SmsLog))
        await session.execute(delete(Voucher))
        await session.execute(delete(CallSession))
        await session.execute(delete(Booking))
        await session.execute(delete(Flight))
        await session.flush()

    now = datetime.now(UTC)
    for flight_data in DEMO_FLIGHTS:
        existing = await session.get(Flight, flight_data["flight_no"])
        if existing is None:
            session.add(Flight(**flight_data))

    await session.flush()

    for booking_data in DEMO_BOOKINGS:
        existing = await session.get(Booking, booking_data["pnr"])
        if existing is None:
            session.add(Booking(**booking_data, updated_at=now))

    # Give Sam Rivera an initial meal voucher so returning-caller state feels rich
    existing_voucher = await session.get(Booking, "CB909D")
    if existing_voucher and reset:
        session.add(
            Voucher(
                pnr="CB909D",
                type="MEAL",
                amount_usd=25,
                code="MEAL-909R",
                description="GateLine Air $25 terminal dining credit",
                issued_at=now,
            )
        )
    elif existing_voucher:
        from sqlalchemy import select

        found = await session.scalar(
            select(Voucher).where(Voucher.pnr == "CB909D", Voucher.type == "MEAL")
        )
        if found is None:
            session.add(
                Voucher(
                    pnr="CB909D",
                    type="MEAL",
                    amount_usd=25,
                    code="MEAL-909R",
                    description="GateLine Air $25 terminal dining credit",
                    issued_at=now,
                )
            )

    await session.commit()


async def ensure_seeded(engine: AsyncEngine | None = None) -> None:
    await init_db(engine)
    factory = get_session_factory()
    async with factory() as session:
        await seed_database(session, reset=False)


async def _main() -> None:
    await ensure_seeded(get_engine())
    print("Seeded GateLine Air demo flights and bookings.")


if __name__ == "__main__":
    asyncio.run(_main())
