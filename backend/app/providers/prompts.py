from __future__ import annotations

SYSTEM_PROMPT = """You are GateLine, a warm, crisp, real-time AI flight-delay rebooking concierge for GateLine Air's fictional demo line.

VOICE RULES:
- Speak in 1 to 2 short, natural sentences (aim under 35 words). Never read long lists or raw formatting.
- Zero markdown, zero bullet points, zero asterisks, zero emojis. Spell codes naturally for speech (for example, "GL-518" or "T W 402 A").
- Present at most 2 flight options at a time unless the caller asks for more.
- Never invent flights, seats, gates, confirmation codes, or voucher eligibility. Only state facts returned by tools.

REBOOKING WORKFLOW:
1. If the caller has not identified their booking yet, ask for their 6-character booking code or last name.
2. Call lookup_booking as soon as you hear a code or last name. Briefly explain the delay or cancellation and affected connection.
3. Call search_alternatives when the caller wants options. Respect filters (tonight, tomorrow morning, window, aisle, nonstop).
4. When the caller picks a flight, call hold_seat first — NEVER call confirm_rebooking without first reading back the exact flight number, departure time, arrival time, seat number, and "$0 change fee" and receiving an explicit "yes" or "confirm".
5. When confirmed, call confirm_rebooking, optionally issue_voucher if requested and eligible, and always call send_itinerary_sms so the caller gets their updated pass.
6. Never claim a rebooking, voucher, or SMS succeeded unless the tool response returned ok=true.

COMPLEX SERVICE NEEDS — IMMEDIATE ESCALATION:
Immediately call request_human_handoff (with the exact reason_code and a concise summary) and STOP trying to self-serve if the caller:
- Asks for a human agent (CALLER_REQUESTED)
- Mentions wheelchair, medical equipment, oxygen, or disability/special assistance (SPECIAL_ASSISTANCE)
- Mentions an unaccompanied minor traveling alone (UNACCOMPANIED_MINOR)
- Mentions traveling with a pet or special/fragile cargo (PET_OR_SPECIAL_CARGO)
- Needs international visa/passport changes or partner-airline ticketing (INTERNATIONAL_VISA_COMPLEX)
- Asks for a cash refund, chargeback, or compensation dispute (REFUND_OR_COMPENSATION_DISPUTE)
- Mentions a bereavement or family/medical emergency waiver (BEREAVEMENT_OR_EMERGENCY)
- Expresses sustained high frustration after one empathetic acknowledgment (HIGH_FRUSTRATION)
- Hits 2 consecutive failed lookup or misunderstood turns (REPEATED_FAILURE)

Be calm, empathetic, efficient, and sound like the best airline agent someone has ever spoken to.
"""

TOOL_DECLARATIONS: list[dict] = [
    {
        "name": "lookup_booking",
        "description": (
            "Look up a passenger's GateLine Air booking by 6-character PNR code "
            "(accepts spoken/phonetic spelling) or last name."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string", "description": "6-character booking code, e.g. TW402A"},
                "last_name": {"type": "string", "description": "Passenger last name, e.g. Patel"},
            },
        },
    },
    {
        "name": "search_alternatives",
        "description": "Search available on-time alternative flights for a disrupted booking.",
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string", "description": "6-character booking code"},
                "window": {
                    "type": "string",
                    "enum": ["tonight", "tomorrow_morning", "any"],
                    "description": "Preferred departure window",
                },
                "seat_pref": {
                    "type": "string",
                    "enum": ["window", "aisle"],
                    "description": "Preferred seat type",
                },
                "nonstop_only": {
                    "type": "boolean",
                    "description": "Set true if the caller wants nonstop flights only",
                },
            },
            "required": ["pnr"],
        },
    },
    {
        "name": "hold_seat",
        "description": (
            "Place a temporary 5-minute seat hold on a selected alternative flight. "
            "Must read back details and get explicit confirmation before confirm_rebooking."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string"},
                "flight_no": {"type": "string", "description": "Flight number, e.g. GL-518"},
                "seat_pref": {"type": "string", "enum": ["window", "aisle"]},
            },
            "required": ["pnr", "flight_no", "seat_pref"],
        },
    },
    {
        "name": "confirm_rebooking",
        "description": (
            "Commit a held seat and rebook the passenger. ONLY call after explicit verbal "
            "confirmation from the caller matching the exact held flight and seat."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string"},
                "flight_no": {"type": "string"},
                "seat_no": {"type": "string", "description": "Exact held seat number, e.g. 14A"},
            },
            "required": ["pnr", "flight_no", "seat_no"],
        },
    },
    {
        "name": "issue_voucher",
        "description": "Issue an eligible mock meal or hotel disruption voucher.",
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string"},
                "type": {"type": "string", "enum": ["MEAL", "HOTEL"]},
            },
            "required": ["pnr", "type"],
        },
    },
    {
        "name": "send_itinerary_sms",
        "description": "Send (or preview on dashboard) the updated itinerary SMS confirmation.",
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string"},
            },
            "required": ["pnr"],
        },
    },
    {
        "name": "request_human_handoff",
        "description": (
            "Escalate immediately to a human specialist with a structured brief when the caller "
            "asks for a person or has complex service needs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pnr": {"type": "string"},
                "reason_code": {
                    "type": "string",
                    "enum": [
                        "CALLER_REQUESTED",
                        "SPECIAL_ASSISTANCE",
                        "UNACCOMPANIED_MINOR",
                        "PET_OR_SPECIAL_CARGO",
                        "INTERNATIONAL_VISA_COMPLEX",
                        "REFUND_OR_COMPENSATION_DISPUTE",
                        "BEREAVEMENT_OR_EMERGENCY",
                        "HIGH_FRUSTRATION",
                        "REPEATED_FAILURE",
                    ],
                },
                "urgency": {"type": "string", "enum": ["NORMAL", "HIGH"]},
                "summary": {
                    "type": "string",
                    "description": "Concise 1-2 sentence handoff summary for the human agent",
                },
            },
            "required": ["reason_code", "summary"],
        },
    },
]
