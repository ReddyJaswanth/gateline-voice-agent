import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import App from '../App'

const mockState = {
  airline_brand: 'GateLine Air',
  twilio_phone_number: '+15551234567',
  llm_provider: 'mock',
  sms_enabled: false,
  transfer_enabled: false,
  bookings: [
    {
      pnr: 'TW402A',
      passenger_name: 'Maya Patel',
      last_name: 'Patel',
      party_size: 1,
      status: 'DELAYED',
      seat_no: '18C',
      seat_pref: 'aisle',
      scenario_note: 'Hero demo',
      original_flight: {
        flight_no: 'GL-402',
        origin: 'SFO',
        destination: 'ORD',
        origin_city: 'San Francisco',
        destination_city: 'Chicago',
        scheduled_dep: '5:15 PM',
        scheduled_arr: '11:20 PM',
        estimated_dep: '8:25 PM',
        estimated_arr: '2:30 AM',
        status: 'DELAYED',
        delay_minutes: 190,
        disruption_reason: 'Fog',
        gate: 'A14',
        aircraft: 'Airbus A321neo',
        stops: 0,
        travel_window: 'tonight',
        available_window_seats: 2,
        available_aisle_seats: 3,
        is_overnight: false,
      },
      connection_flight: null,
      current_flight: {
        flight_no: 'GL-402',
        origin: 'SFO',
        destination: 'ORD',
        origin_city: 'San Francisco',
        destination_city: 'Chicago',
        scheduled_dep: '5:15 PM',
        scheduled_arr: '11:20 PM',
        estimated_dep: '8:25 PM',
        estimated_arr: '2:30 AM',
        status: 'DELAYED',
        delay_minutes: 190,
        disruption_reason: 'Fog',
        gate: 'A14',
        aircraft: 'Airbus A321neo',
        stops: 0,
        travel_window: 'tonight',
        available_window_seats: 2,
        available_aisle_seats: 3,
        is_overnight: false,
      },
      held_flight_no: null,
      held_seat_no: null,
      held_seat_pref: null,
      hold_expires_at: null,
      confirmation_code: null,
      version: 1,
      vouchers: [],
      updated_at: '2026-12-30T10:00:00Z',
    },
  ],
  calls: [],
  sms_messages: [],
}

describe('GateLine App', () => {
  it('renders boarding pass and live phone number', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: true, json: async () => mockState }),
    )
    vi.stubGlobal(
      'WebSocket',
      class {
        onopen?: () => void
        onclose?: () => void
        onmessage?: () => void
        close() {}
      },
    )

    render(<App />)
    await waitFor(() => {
      expect(screen.getByText('GateLine Air')).toBeInTheDocument()
      expect(screen.getByText('+15551234567')).toBeInTheDocument()
      expect(screen.getAllByText('TW402A').length).toBeGreaterThan(0)
      expect(screen.getByText('DISRUPTED')).toBeInTheDocument()
    })
  })
})
