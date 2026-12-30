import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Hotel,
  Plane,
  RefreshCw,
  ShieldAlert,
  Utensils,
} from 'lucide-react'
import { Booking } from '../types'

interface BoardingPassCardProps {
  booking: Booking
  onSimulateGateChange: (pnr: string) => void
  busy?: boolean
}

const STATUS_STYLE: Record<string, { label: string; badge: string; accent: string }> = {
  DELAYED: {
    label: 'DISRUPTED',
    badge: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    accent: 'from-amber-500/20 via-slate-900 to-slate-900',
  },
  OPTIONS_SHOWN: {
    label: 'REVIEWING OPTIONS',
    badge: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
    accent: 'from-sky-500/20 via-slate-900 to-slate-900',
  },
  SEAT_HELD: {
    label: 'SEAT HELD (5M)',
    badge: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30',
    accent: 'from-indigo-500/25 via-slate-900 to-slate-900',
  },
  REBOOKED: {
    label: 'CONFIRMED',
    badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    accent: 'from-emerald-500/25 via-slate-900 to-slate-900',
  },
  HANDOFF_REQUESTED: {
    label: 'ESCALATED TO HUMAN',
    badge: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    accent: 'from-rose-500/25 via-slate-900 to-slate-900',
  },
}

export function BoardingPassCard({
  booking,
  onSimulateGateChange,
  busy,
}: BoardingPassCardProps) {
  const style = STATUS_STYLE[booking.status] ?? STATUS_STYLE.DELAYED
  const orig = booking.original_flight
  const curr = booking.current_flight
  const changed = curr.flight_no !== orig.flight_no

  return (
    <div
      className={`animate-pulse-in relative overflow-hidden rounded-2xl border border-slate-700/70 bg-gradient-to-br ${style.accent} shadow-2xl`}
    >
      {/* Top strip */}
      <div className="flex items-center justify-between border-b border-dashed border-slate-700/80 px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-800 text-emerald-400">
            <Plane className="h-4 w-4" />
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-widest text-slate-400">
              GateLine Air · Boarding Pass
            </div>
            <div className="font-mono text-sm font-bold text-white">
              {booking.passenger_name}{' '}
              <span className="ml-1.5 text-xs font-normal text-slate-400">
                ({booking.party_size} pax)
              </span>
            </div>
          </div>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-bold tracking-wider ${style.badge}`}
        >
          {booking.status === 'REBOOKED' && <CheckCircle2 className="h-3.5 w-3.5" />}
          {booking.status === 'DELAYED' && <AlertTriangle className="h-3.5 w-3.5" />}
          {booking.status === 'HANDOFF_REQUESTED' && <ShieldAlert className="h-3.5 w-3.5" />}
          {booking.status === 'SEAT_HELD' && <Clock className="h-3.5 w-3.5" />}
          {style.label}
        </span>
      </div>

      {/* Main flight transition */}
      <div className="p-5">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-3xl font-black tracking-tight text-white">{curr.origin}</div>
            <div className="text-xs text-slate-400">{curr.origin_city}</div>
          </div>

          <div className="flex flex-1 flex-col items-center px-2">
            <div className="font-mono text-xs font-semibold text-emerald-300">{curr.flight_no}</div>
            <div className="my-1.5 flex w-full items-center gap-1">
              <div className="h-px flex-1 bg-slate-600" />
              <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
            </div>
            <div className="text-[11px] text-slate-400">
              {curr.stops === 0 ? 'Nonstop' : `${curr.stops} stop`} · {curr.aircraft}
            </div>
          </div>

          <div className="text-right">
            <div className="text-3xl font-black tracking-tight text-white">{curr.destination}</div>
            <div className="text-xs text-slate-400">{curr.destination_city}</div>
          </div>
        </div>

        {/* Original disrupted banner if rebooked or delayed */}
        {changed ? (
          <div className="mt-4 flex items-center justify-between rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3.5 py-2 text-xs">
            <span className="text-slate-300">
              Replaced{' '}
              <span className="font-mono line-through text-amber-300">{orig.flight_no}</span> (
              {orig.status})
            </span>
            <span className="font-mono font-semibold text-emerald-300">
              Fee: $0 · {booking.confirmation_code ?? 'CONFIRMED'}
            </span>
          </div>
        ) : (
          <div className="mt-4 rounded-xl border border-amber-500/25 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-200">
            <span className="font-semibold">{orig.status}:</span>{' '}
            {orig.disruption_reason || `Delayed ${orig.delay_minutes} min`}
            {booking.connection_flight && (
              <span className="ml-1 text-amber-300">
                (Risks missing {booking.connection_flight.flight_no} →{' '}
                {booking.connection_flight.destination})
              </span>
            )}
          </div>
        )}

        {/* Active Hold Banner */}
        {booking.status === 'SEAT_HELD' && booking.held_flight_no && (
          <div className="mt-3 rounded-xl border border-indigo-400/30 bg-indigo-500/15 px-3.5 py-2 text-xs text-indigo-200">
            Holding <span className="font-mono font-bold">{booking.held_flight_no}</span> · Seat{' '}
            <span className="font-mono font-bold">{booking.held_seat_no}</span> (
            {booking.held_seat_pref}) — awaiting caller confirmation!
          </div>
        )}

        {/* Key fields grid */}
        <div className="mt-4 grid grid-cols-4 gap-3 rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 text-center">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-slate-500">PNR</div>
            <div className="mt-0.5 font-mono text-sm font-bold text-white">{booking.pnr}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Departs</div>
            <div className="mt-0.5 font-mono text-sm font-bold text-white">
              {curr.scheduled_dep}
            </div>
          </div>
          <div>
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Gate</div>
            <div className="mt-0.5 font-mono text-sm font-bold text-emerald-300">{curr.gate}</div>
          </div>
          <div>
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Seat</div>
            <div className="mt-0.5 font-mono text-sm font-bold text-white">{booking.seat_no}</div>
          </div>
        </div>

        {/* Vouchers + Gate change action */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-2">
            {booking.vouchers.length === 0 ? (
              <span className="text-xs text-slate-500">No vouchers issued yet</span>
            ) : (
              booking.vouchers.map((v) => (
                <span
                  key={v.id}
                  className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-200"
                >
                  {v.type === 'HOTEL' ? (
                    <Hotel className="h-3 w-3" />
                  ) : (
                    <Utensils className="h-3 w-3" />
                  )}
                  {v.type} ${v.amount_usd} · <span className="font-mono">{v.code}</span>
                </span>
              ))
            )}
          </div>

          <button
            type="button"
            disabled={busy}
            onClick={() => onSimulateGateChange(booking.pnr)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1.5 text-[11px] font-medium text-slate-200 transition hover:border-slate-500 hover:bg-slate-700 disabled:opacity-50"
          >
            <RefreshCw className="h-3 w-3" />
            Simulate Gate Change
          </button>
        </div>

        {booking.scenario_note && (
          <p className="mt-3 text-xs leading-relaxed text-slate-400">{booking.scenario_note}</p>
        )}
      </div>
    </div>
  )
}
