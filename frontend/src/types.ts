export interface Flight {
  flight_no: string
  origin: string
  destination: string
  origin_city: string
  destination_city: string
  scheduled_dep: string
  scheduled_arr: string
  estimated_dep: string
  estimated_arr: string
  status: string
  delay_minutes: number
  disruption_reason: string
  gate: string
  aircraft: string
  stops: number
  travel_window: string
  available_window_seats: number
  available_aisle_seats: number
  is_overnight: boolean
}

export interface Voucher {
  id: number
  pnr: string
  type: 'MEAL' | 'HOTEL' | string
  amount_usd: number
  code: string
  description: string
  issued_at: string
}

export interface Booking {
  pnr: string
  passenger_name: string
  last_name: string
  party_size: number
  status: 'DELAYED' | 'OPTIONS_SHOWN' | 'SEAT_HELD' | 'REBOOKED' | 'HANDOFF_REQUESTED' | string
  seat_no: string
  seat_pref: string
  scenario_note: string
  original_flight: Flight
  connection_flight: Flight | null
  current_flight: Flight
  held_flight_no: string | null
  held_seat_no: string | null
  held_seat_pref: string | null
  hold_expires_at: string | null
  confirmation_code: string | null
  version: number
  vouchers: Voucher[]
  updated_at: string
}

export interface TranscriptEvent {
  id: number
  call_sid: string
  seq: number
  role: 'caller' | 'agent' | 'tool' | 'system' | string
  content: string
  tool_name: string | null
  latency_ms: number | null
  created_at: string
}

export interface HandoffBrief {
  handoff_ref: string
  pnr: string | null
  passenger_name: string
  reason_code: string
  urgency: 'NORMAL' | 'HIGH' | string
  summary: string
  current_flight_no: string | null
  held_flight_no: string | null
  transfer_status: string
}

export interface CallSession {
  call_sid: string
  pnr: string | null
  started_at: string
  ended_at: string | null
  turn_count: number
  barge_in_count: number
  avg_latency_ms: number | null
  outcome: string
  handoff_ref: string | null
  handoff_reason_code: string | null
  handoff_urgency: string | null
  handoff_summary: HandoffBrief | null
  transfer_status: string
  events: TranscriptEvent[]
}

export interface SmsLog {
  id: number
  pnr: string
  call_sid: string | null
  body: string
  delivery_mode: 'LIVE_TWILIO' | 'MOCK_PREVIEW' | string
  twilio_sid: string | null
  error_message: string | null
  created_at: string
}

export interface DashboardState {
  airline_brand: string
  twilio_phone_number: string
  llm_provider: string
  sms_enabled: boolean
  transfer_enabled: boolean
  bookings: Booking[]
  calls: CallSession[]
  sms_messages: SmsLog[]
}
