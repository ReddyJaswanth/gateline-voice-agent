import { DashboardState } from '../types'

export async function fetchDashboardState(): Promise<DashboardState> {
  const res = await fetch('/api/state')
  if (!res.ok) throw new Error(`Failed to load state (${res.status})`)
  return res.json()
}

export async function sendSimulatedTurn(callSid: string, text: string) {
  const res = await fetch('/api/simulate/turn', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ call_sid: callSid, text }),
  })
  if (!res.ok) throw new Error(`Turn failed (${res.status})`)
  return res.json()
}

export async function triggerGateChange(pnr: string, newGate: string) {
  const res = await fetch('/api/simulate/gate-change', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pnr, new_gate: newGate }),
  })
  if (!res.ok) throw new Error(`Gate change failed (${res.status})`)
  return res.json()
}

export async function resetDemoData() {
  const res = await fetch('/api/admin/reset', { method: 'POST' })
  if (!res.ok) throw new Error(`Reset failed (${res.status})`)
  return res.json()
}
