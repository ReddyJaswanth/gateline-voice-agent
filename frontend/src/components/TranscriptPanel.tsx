import { Bot, PhoneCall, ShieldAlert, User, Wrench, Zap } from 'lucide-react'
import { CallSession, HandoffBrief } from '../types'

interface TranscriptPanelProps {
  call: CallSession | null
  activeHandoff: HandoffBrief | null
}

export function TranscriptPanel({ call, activeHandoff }: TranscriptPanelProps) {
  const handoff = activeHandoff ?? call?.handoff_summary ?? null

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/70">
      {/* Header + live metrics */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <PhoneCall className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-white">Live Call Transcript & Tool Trace</h2>
        </div>

        {call && (
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <span className="rounded-md bg-slate-800 px-2 py-0.5 text-slate-300">
              {call.turn_count} turns
            </span>
            <span className="rounded-md bg-amber-500/15 px-2 py-0.5 text-amber-300">
              {call.barge_in_count} barge-ins
            </span>
            {call.avg_latency_ms !== null && (
              <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-emerald-300">
                avg {call.avg_latency_ms} ms
              </span>
            )}
          </div>
        )}
      </div>

      {/* Escalation Alert Banner */}
      {handoff && (
        <div className="animate-pulse-in mx-4 mt-4 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3.5">
          <div className="flex items-start gap-2.5">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <div className="min-w-0 flex-1 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold text-rose-200">
                  Human Escalation Brief · {handoff.handoff_ref}
                </span>
                <span className="rounded bg-rose-500/20 px-1.5 py-0.5 font-mono text-[10px] font-bold text-rose-300">
                  {handoff.reason_code}
                </span>
                {handoff.urgency === 'HIGH' && (
                  <span className="rounded bg-amber-500/20 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-300">
                    HIGH URGENCY
                  </span>
                )}
                <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                  transfer: {handoff.transfer_status}
                </span>
              </div>
              <p className="mt-1 text-slate-200">{handoff.summary}</p>
            </div>
          </div>
        </div>
      )}

      {/* Event Stream */}
      <div className="flex-1 space-y-2.5 overflow-y-auto p-4">
        {!call || call.events.length === 0 ? (
          <div className="flex h-48 flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 text-center text-sm text-slate-500">
            <Bot className="mb-2 h-6 w-6 text-slate-600" />
            <p>Dial the GateLine number or send a test turn below.</p>
            <p className="mt-1 text-xs text-slate-600">
              Try: <code className="text-emerald-400">TW402A</code> →{' '}
              <code className="text-emerald-400">check tomorrow morning</code> →{' '}
              <code className="text-emerald-400">hold GL-104 window</code> →{' '}
              <code className="text-emerald-400">yes lock it in</code>
            </p>
          </div>
        ) : (
          call.events.map((ev) => {
            if (ev.role === 'tool') {
              return (
                <div
                  key={ev.id}
                  className="animate-pulse-in flex items-center gap-2 rounded-lg border border-indigo-500/25 bg-indigo-500/10 px-3 py-1.5 font-mono text-[11px] text-indigo-200"
                >
                  <Wrench className="h-3 w-3 shrink-0 text-indigo-400" />
                  <span className="truncate">{ev.content}</span>
                </div>
              )
            }
            if (ev.role === 'system') {
              return (
                <div
                  key={ev.id}
                  className="animate-pulse-in flex items-center gap-2 rounded-lg border border-amber-500/25 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-200"
                >
                  <Zap className="h-3 w-3 shrink-0 text-amber-400" />
                  <span>{ev.content}</span>
                </div>
              )
            }
            const isCaller = ev.role === 'caller'
            return (
              <div
                key={ev.id}
                className={`animate-pulse-in flex gap-2.5 ${isCaller ? 'justify-end' : 'justify-start'}`}
              >
                {!isCaller && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400">
                    <Bot className="h-3.5 w-3.5" />
                  </div>
                )}
                <div
                  className={`max-w-[82%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                    isCaller
                      ? 'bg-slate-800 text-white'
                      : 'border border-emerald-500/20 bg-emerald-500/10 text-emerald-50'
                  }`}
                >
                  <div>{ev.content}</div>
                  {ev.latency_ms !== null && !isCaller && (
                    <div className="mt-1 font-mono text-[10px] text-emerald-400/80">
                      {ev.latency_ms} ms
                    </div>
                  )}
                </div>
                {isCaller && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-800 text-slate-300">
                    <User className="h-3.5 w-3.5" />
                  </div>
                )}
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
