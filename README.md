# GateLine — Instant Flight-Delay Rebooking Concierge

> Real-time voice AI agent built for **Track 1: The Voice AI Agent** (Twilio Voice AI Hackathon).
> Zero hold music. Zero keypad menus. Just call, talk naturally, interrupt mid-sentence, and watch your boarding pass flip live.

## Features
- **Instant Inbound Pickup** via **Twilio ConversationRelay** (`ignoreBackchannel`, speech `hints`, dynamic mid-call config updates, instant barge-in cancellation).
- **Google Gemini** (`google-genai`) fast turn-taking with strict server-side tool calling (`MockProvider` included for offline testing).
- **Safe Two-Step Rebooking**: temporary atomic seat hold → explicit verbal read-back → committed rebooking + optional meal/hotel voucher.
- **Complex Service Needs Escalation**: immediate handoff brief (wheelchair/medical, unaccompanied minors, pets/cargo, visa/international, refund disputes, high frustration) + optional P1 live Twilio warm transfer (`<Dial>` / whisper).
- **Real-Time Companion Dashboard**: React + Tailwind UI displaying live transcript, tool/latency trace, animated Boarding Pass flip, Escalation Alert card, SMS preview, and Judge Quick-Start PNRs.
- **Returning-Caller Memory**: recognizes callers who dial back and greets them with their updated flight.

## Quick Start (Local Offline / Mock Mode)

### Backend
```powershell
cd backend
uv sync
uv run python -m app.seed_demo
uv run uvicorn app.main:app --reload --port 8000
```

### Frontend
```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Run tests with:
```powershell
cd backend; uv run pytest -q; uv run ruff check .
cd ..\frontend; npm run build; npx vitest run
```

## Going Live with Twilio + Gemini
1. Copy `.env.example` → `.env` and fill in `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, and set `LLM_PROVIDER=gemini`.
2. Expose port `8000` over HTTPS/WSS (e.g., `ngrok http 8000`) and set `PUBLIC_BASE_URL=https://<your-subdomain>.ngrok-free.app`.
3. In the Twilio Console, point your phone number's **Voice Webhook (POST)** to:
   `https://<your-subdomain>.ngrok-free.app/twilio/voice`
4. Optional: set `SMS_ENABLED=true` for live confirmation texts and `TRANSFER_ENABLED=true` + `TRANSFER_AGENT_PHONE_NUMBER=+1...` for live warm transfer!

## Seeded Demo PNRs
| PNR | Passenger | Scenario |
| :--- | :--- | :--- |
| `TW402A` | Maya Patel (1 pax) | Delayed 3h 10m, misses connection — ideal hero demo |
| `GL881B` | Jordan Kim (2 pax) | Canceled flight — party-of-2 + hotel/meal vouchers |
| `FR305C` | Priya Nair (1 pax) | Delayed 2h 20m — keep flight, swap seat + meal voucher |
| `CB909D` | Sam Rivera (1 pax) | Already rebooked — returning-caller continuity |

## Safety & Compliance
100% synthetic airline inventory (**GateLine Air / GL**) and fictional bookings. No call audio recording, no real passenger PII, no credit cards, and clear AI disclosure on every call.
