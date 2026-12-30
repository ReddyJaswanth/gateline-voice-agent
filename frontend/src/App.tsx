import { FormEvent, useCallback, useEffect, useState } from 'react'
import {
  MessageSquare,
  Phone,
  Plane,
  Radio,
  RotateCcw,
  Send,
  Sparkles,
} from 'lucide-react'
import {
  fetchDashboardState,
  resetDemoData,
  sendSimulatedTurn,
  triggerGateChange,
} from './api/client'
import { BoardingPassCard } from './components/BoardingPassCard'
import { TranscriptPanel } from './components/TranscriptPanel'
import { Booking, CallSession, DashboardState, HandoffBrief, SmsLog, TranscriptEvent } from './types'

const QUICK_PROMPTS = [
  'TW402A',
  'Check tomorrow morning nonstop',
  'Hold GL-104 window seat',
  'Yes, lock it in!',
  'I need wheelchair assistance',
]

export default function App() {
  const [state, setState] = useState<DashboardState | null>(null)
  const [selectedPnr, setSelectedPnr] = useState<string>('TW402A')
  const [simCallSid, setSimCallSid] = useState<string>('SIM-LOCAL-001')
  const [simInput, setSimInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [activeHandoff, setActiveHandoff] = useState<HandoffBrief | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      const data = await fetchDashboardState()
      setState(data)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach backend')
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${protocol}://${window.location.host}/api/ws/dashboard`)
    ws.onopen = () => setWsConnected(true)
    ws.onclose = () => setWsConnected(false)
    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data)
        if (msg.type === 'state_reset') {
          setState(msg.payload as DashboardState)
          setActiveHandoff(null)
          setSimCallSid(`SIM-LOCAL-${Math.floor(Math.random() * 900 + 100)}`)
        } else if (msg.type === 'booking_updated') {
          const updated = msg.payload as Booking
          setSelectedPnr(updated.pnr)
          setState((prev) =>
            prev
              ? {
                  ...prev,
                  bookings: prev.bookings.map((b) => (b.pnr === updated.pnr ? updated : b)),
                }
              : prev,
          )
        } else if (msg.type === 'sms_sent') {
          const sms = msg.payload as SmsLog
          setState((prev) =>
            prev ? { ...prev, sms_messages: [sms, ...prev.sms_messages] } : prev,
          )
        } else if (msg.type === 'handoff_created') {
          setActiveHandoff(msg.payload as HandoffBrief)
        } else if (msg.type === 'transcript_event') {
          const ev = msg.payload as TranscriptEvent
          setState((prev) => {
            if (!prev) return prev
            const exists = prev.calls.some((c) => c.call_sid === ev.call_sid)
            if (!exists) {
              const newCall: CallSession = {
                call_sid: ev.call_sid,
                pnr: null,
                started_at: ev.created_at,
                ended_at: null,
                turn_count: 0,
                barge_in_count: 0,
                avg_latency_ms: null,
                outcome: 'ACTIVE',
                handoff_ref: null,
                handoff_reason_code: null,
                handoff_urgency: null,
                handoff_summary: null,
                transfer_status: 'NONE',
                events: [ev],
              }
              return { ...prev, calls: [newCall, ...prev.calls] }
            }
            return {
              ...prev,
              calls: prev.calls.map((c) =>
                c.call_sid === ev.call_sid && !c.events.some((e) => e.id === ev.id)
                  ? { ...c, events: [...c.events, ev] }
                  : c,
              ),
            }
          })
        } else if (msg.type === 'call_ended' || msg.type === 'barge_in' || msg.type === 'transfer_updated') {
          refresh()
        }
      } catch {
        // Ignore malformed WS events
      }
    }
    return () => ws.close()
  }, [refresh])

  async function handleSendTurn(text: string) {
    const trimmed = text.trim()
    if (!trimmed || busy) return
    setBusy(true)
    setSimInput('')
    try {
      await sendSimulatedTurn(simCallSid, trimmed)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send turn')
    } finally {
      setBusy(false)
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    void handleSendTurn(simInput)
  }

  async function handleGateChange(pnr: string) {
    setBusy(true)
    try {
      const nextGate = ['B19', 'C08', 'A11', 'D07'][Math.floor(Math.random() * 4)]
      await triggerGateChange(pnr, nextGate)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Gate change failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleReset() {
    setBusy(true)
    try {
      await resetDemoData()
      setActiveHandoff(null)
      setSimCallSid(`SIM-LOCAL-${Math.floor(Math.random() * 900 + 100)}`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reset failed')
    } finally {
      setBusy(false)
    }
  }

  const selectedBooking =
    state?.bookings.find((b) => b.pnr === selectedPnr) ?? state?.bookings[0] ?? null
  const activeCall = state?.calls[0] ?? null
  const visibleSms = (state?.sms_messages ?? []).filter(
    (s) => !selectedBooking || s.pnr === selectedBooking.pnr,
  )

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30">
              <Plane className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">GateLine Air</h1>
              <p className="text-[11px] text-slate-400">
                Real-Time Flight-Delay Voice Rebooking Concierge · Synthetic Demo
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {state?.twilio_phone_number ? (
              <a
                href={`tel:${state.twilio_phone_number}`}
                className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-3 py-1 font-mono text-xs font-semibold text-emerald-300"
              >
                <Phone className="h-3.5 w-3.5" />
                {state.twilio_phone_number}
              </a>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-3 py-1 text-xs text-slate-400">
                <Phone className="h-3.5 w-3.5" />
                Add TWILIO_PHONE_NUMBER for live PSTN
              </span>
            )}
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900 px-2.5 py-1 font-mono text-[11px] text-slate-300">
              <Sparkles className="h-3 w-3 text-indigo-400" />
              LLM: {state?.llm_provider ?? 'loading'}
            </span>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] ${
                wsConnected
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-slate-700 bg-slate-900 text-slate-400'
              }`}
            >
              <Radio className="h-3 w-3" />
              {wsConnected ? 'Live' : 'Connecting'}
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={handleReset}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Demo
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {error && (
          <div className="mb-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-200">
            {error}
          </div>
        )}

        {/* Judge Quick-Start PNR Selector */}
        <section className="mb-5">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-widest text-slate-400">
              Judge Quick-Start Bookings (Pick a PNR & Call or Simulate)
            </h2>
            <span className="text-[11px] text-slate-500">Zero real PII · No change fees</span>
          </div>
          <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
            {(state?.bookings ?? []).map((b) => {
              const active = b.pnr === selectedBooking?.pnr
              return (
                <button
                  key={b.pnr}
                  type="button"
                  onClick={() => setSelectedPnr(b.pnr)}
                  className={`rounded-xl border px-3.5 py-2.5 text-left transition ${
                    active
                      ? 'border-emerald-500/60 bg-emerald-500/10 ring-1 ring-emerald-500/30'
                      : 'border-slate-800 bg-slate-900/60 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-sm font-bold text-white">{b.pnr}</span>
                    <span className="font-mono text-[10px] font-semibold text-slate-400">
                      {b.status}
                    </span>
                  </div>
                  <div className="mt-1 truncate text-xs text-slate-300">
                    {b.passenger_name} · {b.current_flight.origin}→{b.current_flight.destination}
                  </div>
                </button>
              )
            })}
          </div>
        </section>

        {/* Main 2-column workspace */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Left: Boarding Pass + SMS Preview */}
          <div className="space-y-5 lg:col-span-5">
            {selectedBooking && (
              <BoardingPassCard
                booking={selectedBooking}
                onSimulateGateChange={handleGateChange}
                busy={busy}
              />
            )}

            <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <MessageSquare className="h-4 w-4 text-sky-400" />
                  <h3 className="text-sm font-semibold text-white">SMS Itinerary Confirmation</h3>
                </div>
                <span className="rounded-full bg-slate-800 px-2 py-0.5 font-mono text-[10px] text-slate-400">
                  {state?.sms_enabled ? 'LIVE TWILIO SMS' : 'PREVIEW MODE'}
                </span>
              </div>
              {visibleSms.length === 0 ? (
                <p className="text-xs text-slate-500">
                  Confirmed itineraries and gate-change alerts appear here immediately.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {visibleSms.slice(0, 3).map((s) => (
                    <div
                      key={s.id}
                      className="animate-pulse-in rounded-xl border border-sky-500/20 bg-sky-500/10 p-3 text-xs leading-relaxed text-sky-100"
                    >
                      <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-sky-300">
                        <span>{s.pnr}</span>
                        <span>{s.delivery_mode}</span>
                      </div>
                      {s.body}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Right: Live Transcript + Text Simulator */}
          <div className="flex h-[580px] flex-col gap-3 lg:col-span-7">
            <div className="min-h-0 flex-1">
              <TranscriptPanel call={activeCall} activeHandoff={activeHandoff} />
            </div>

            <div className="rounded-2xl border border-slate-800 bg-slate-900/80 p-3">
              <div className="mb-2 flex flex-wrap gap-1.5">
                {QUICK_PROMPTS.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    disabled={busy}
                    onClick={() => handleSendTurn(chip)}
                    className="rounded-full border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-emerald-500/50 hover:text-emerald-200 disabled:opacity-50"
                  >
                    {chip}
                  </button>
                ))}
              </div>
              <form onSubmit={handleSubmit} className="flex gap-2">
                <input
                  value={simInput}
                  onChange={(e) => setSimInput(e.target.value)}
                  placeholder="Simulate caller speech (e.g. TW402A, check tomorrow morning, I need wheelchair assistance)..."
                  className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busy || !simInput.trim()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
                >
                  <Send className="h-4 w-4" />
                  Send
                </button>
              </form>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
