from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class FlightStatus(StrEnum):
    ON_TIME = "ON_TIME"
    DELAYED = "DELAYED"
    CANCELED = "CANCELED"


class BookingStatus(StrEnum):
    DELAYED = "DELAYED"
    OPTIONS_SHOWN = "OPTIONS_SHOWN"
    SEAT_HELD = "SEAT_HELD"
    REBOOKED = "REBOOKED"
    HANDOFF_REQUESTED = "HANDOFF_REQUESTED"


class VoucherType(StrEnum):
    MEAL = "MEAL"
    HOTEL = "HOTEL"


class HandoffReason(StrEnum):
    CALLER_REQUESTED = "CALLER_REQUESTED"
    SPECIAL_ASSISTANCE = "SPECIAL_ASSISTANCE"
    UNACCOMPANIED_MINOR = "UNACCOMPANIED_MINOR"
    PET_OR_SPECIAL_CARGO = "PET_OR_SPECIAL_CARGO"
    INTERNATIONAL_VISA_COMPLEX = "INTERNATIONAL_VISA_COMPLEX"
    REFUND_OR_COMPENSATION_DISPUTE = "REFUND_OR_COMPENSATION_DISPUTE"
    BEREAVEMENT_OR_EMERGENCY = "BEREAVEMENT_OR_EMERGENCY"
    HIGH_FRUSTRATION = "HIGH_FRUSTRATION"
    REPEATED_FAILURE = "REPEATED_FAILURE"


class HandoffUrgency(StrEnum):
    NORMAL = "NORMAL"
    HIGH = "HIGH"


class TransferStatus(StrEnum):
    NONE = "NONE"
    SIMULATED = "SIMULATED"
    ATTEMPTED = "ATTEMPTED"
    BRIDGED = "BRIDGED"
    NO_ANSWER = "NO_ANSWER"


class CallOutcome(StrEnum):
    ACTIVE = "ACTIVE"
    REBOOKED = "REBOOKED"
    HANDOFF = "HANDOFF"
    INFO_ONLY = "INFO_ONLY"
    DROPPED = "DROPPED"


class Flight(Base):
    __tablename__ = "flights"

    flight_no: Mapped[str] = mapped_column(String(12), primary_key=True)
    origin: Mapped[str] = mapped_column(String(3), index=True)
    destination: Mapped[str] = mapped_column(String(3), index=True)
    origin_city: Mapped[str] = mapped_column(String(48))
    destination_city: Mapped[str] = mapped_column(String(48))
    scheduled_dep: Mapped[str] = mapped_column(String(32))
    scheduled_arr: Mapped[str] = mapped_column(String(32))
    estimated_dep: Mapped[str] = mapped_column(String(32))
    estimated_arr: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default=FlightStatus.ON_TIME.value)
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    disruption_reason: Mapped[str] = mapped_column(String(160), default="")
    gate: Mapped[str] = mapped_column(String(8))
    aircraft: Mapped[str] = mapped_column(String(32), default="Airbus A321neo")
    stops: Mapped[int] = mapped_column(Integer, default=0)
    travel_window: Mapped[str] = mapped_column(String(24), default="tonight")
    available_window_seats: Mapped[int] = mapped_column(Integer, default=0)
    available_aisle_seats: Mapped[int] = mapped_column(Integer, default=0)
    is_overnight: Mapped[bool] = mapped_column(Boolean, default=False)


class Booking(Base):
    __tablename__ = "bookings"

    pnr: Mapped[str] = mapped_column(String(6), primary_key=True)
    passenger_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(40), index=True)
    caller_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    party_size: Mapped[int] = mapped_column(Integer, default=1)
    original_flight_no: Mapped[str] = mapped_column(ForeignKey("flights.flight_no"))
    connection_flight_no: Mapped[str | None] = mapped_column(
        ForeignKey("flights.flight_no"), nullable=True
    )
    current_flight_no: Mapped[str] = mapped_column(ForeignKey("flights.flight_no"))
    seat_no: Mapped[str] = mapped_column(String(8))
    seat_pref: Mapped[str] = mapped_column(String(16), default="window")
    status: Mapped[str] = mapped_column(String(24), default=BookingStatus.DELAYED.value)
    scenario_note: Mapped[str] = mapped_column(String(200), default="")
    held_flight_no: Mapped[str | None] = mapped_column(
        ForeignKey("flights.flight_no"), nullable=True
    )
    held_seat_no: Mapped[str | None] = mapped_column(String(8), nullable=True)
    held_seat_pref: Mapped[str | None] = mapped_column(String(16), nullable=True)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmation_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class Voucher(Base):
    __tablename__ = "vouchers"
    __table_args__ = (UniqueConstraint("pnr", "type", name="uq_voucher_pnr_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pnr: Mapped[str] = mapped_column(ForeignKey("bookings.pnr"), index=True)
    type: Mapped[str] = mapped_column(String(12))
    amount_usd: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    description: Mapped[str] = mapped_column(String(120), default="")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CallSession(Base):
    __tablename__ = "call_sessions"

    call_sid: Mapped[str] = mapped_column(String(64), primary_key=True)
    pnr: Mapped[str | None] = mapped_column(ForeignKey("bookings.pnr"), nullable=True, index=True)
    caller_phone_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    turn_count: Mapped[int] = mapped_column(Integer, default=0)
    barge_in_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(24), default=CallOutcome.ACTIVE.value)
    handoff_ref: Mapped[str | None] = mapped_column(String(16), nullable=True)
    handoff_reason_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    handoff_urgency: Mapped[str | None] = mapped_column(String(12), nullable=True)
    handoff_summary_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    transfer_status: Mapped[str] = mapped_column(String(24), default=TransferStatus.NONE.value)


class TranscriptEvent(Base):
    __tablename__ = "transcript_events"
    __table_args__ = (UniqueConstraint("call_sid", "seq", name="uq_transcript_call_seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_sid: Mapped[str] = mapped_column(ForeignKey("call_sessions.call_sid"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(16))  # caller | agent | tool | system
    content: Mapped[str] = mapped_column(Text)
    tool_name: Mapped[str | None] = mapped_column(String(48), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SmsLog(Base):
    __tablename__ = "sms_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pnr: Mapped[str] = mapped_column(ForeignKey("bookings.pnr"), index=True)
    call_sid: Mapped[str | None] = mapped_column(
        ForeignKey("call_sessions.call_sid"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text)
    delivery_mode: Mapped[str] = mapped_column(String(20))  # LIVE_TWILIO | MOCK_PREVIEW
    twilio_sid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
