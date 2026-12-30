from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FlightOut(BaseModel):
    flight_no: str
    origin: str
    destination: str
    origin_city: str
    destination_city: str
    scheduled_dep: str
    scheduled_arr: str
    estimated_dep: str
    estimated_arr: str
    status: str
    delay_minutes: int
    disruption_reason: str
    gate: str
    aircraft: str
    stops: int
    travel_window: str
    available_window_seats: int
    available_aisle_seats: int
    is_overnight: bool


class VoucherOut(BaseModel):
    id: int
    pnr: str
    type: str
    amount_usd: int
    code: str
    description: str
    issued_at: datetime


class SmsLogOut(BaseModel):
    id: int
    pnr: str
    call_sid: str | None
    body: str
    delivery_mode: str
    twilio_sid: str | None
    error_message: str | None
    created_at: datetime


class BookingOut(BaseModel):
    pnr: str
    passenger_name: str
    last_name: str
    party_size: int
    status: str
    seat_no: str
    seat_pref: str
    scenario_note: str
    original_flight: FlightOut
    connection_flight: FlightOut | None = None
    current_flight: FlightOut
    held_flight_no: str | None = None
    held_seat_no: str | None = None
    held_seat_pref: str | None = None
    hold_expires_at: datetime | None = None
    confirmation_code: str | None = None
    version: int
    vouchers: list[VoucherOut] = Field(default_factory=list)
    updated_at: datetime


class TranscriptEventOut(BaseModel):
    id: int
    call_sid: str
    seq: int
    role: str
    content: str
    tool_name: str | None = None
    latency_ms: int | None = None
    created_at: datetime


class CallSessionOut(BaseModel):
    call_sid: str
    pnr: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    turn_count: int
    barge_in_count: int
    avg_latency_ms: int | None = None
    outcome: str
    handoff_ref: str | None = None
    handoff_reason_code: str | None = None
    handoff_urgency: str | None = None
    handoff_summary: dict[str, Any] | None = None
    transfer_status: str
    events: list[TranscriptEventOut] = Field(default_factory=list)


class DashboardStateOut(BaseModel):
    airline_brand: str = "GateLine Air"
    twilio_phone_number: str = ""
    llm_provider: str
    sms_enabled: bool
    transfer_enabled: bool
    bookings: list[BookingOut]
    calls: list[CallSessionOut]
    sms_messages: list[SmsLogOut]


class SimulateTurnRequest(StrictModel):
    call_sid: str = Field(default="SIM-LOCAL-001", min_length=3, max_length=64)
    text: str = Field(min_length=1, max_length=600)


class SimulateTurnResponse(BaseModel):
    call_sid: str
    reply: str
    latency_ms: int
    tool_calls: list[dict[str, Any]]
    should_end_call: bool = False
    transfer_requested: bool = False
    handoff_ref: str | None = None


class SimulateGateChangeRequest(StrictModel):
    pnr: str = Field(min_length=4, max_length=8)
    new_gate: str = Field(min_length=2, max_length=6)
