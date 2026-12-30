from __future__ import annotations

import re
import time
from typing import Any

from app.providers.base import AgentTurnResult, ToolExecutor, ToolInvocation
from app.providers.gemini import _extract_hints
from app.services.bookings import normalize_pnr

COMPLEX_TRIGGERS: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("wheelchair", "oxygen", "medical", "disability", "special assistance", "service animal"),
        "SPECIAL_ASSISTANCE",
        "HIGH",
    ),
    (
        ("unaccompanied minor", "child alone", "kid flying alone", "minor traveling alone"),
        "UNACCOMPANIED_MINOR",
        "HIGH",
    ),
    (
        ("bereavement", "funeral", "family emergency", "hospital emergency"),
        "BEREAVEMENT_OR_EMERGENCY",
        "HIGH",
    ),
    (
        ("pet", "dog", "cat", "cargo", "cello", "fragile equipment"),
        "PET_OR_SPECIAL_CARGO",
        "NORMAL",
    ),
    (
        ("visa", "passport", "international connection", "partner airline", "customs"),
        "INTERNATIONAL_VISA_COMPLEX",
        "NORMAL",
    ),
    (
        ("refund", "cash back", "compensation", "chargeback", "dispute"),
        "REFUND_OR_COMPENSATION_DISPUTE",
        "NORMAL",
    ),
    (
        ("human", "real person", "representative", "agent please", "speak to someone"),
        "CALLER_REQUESTED",
        "NORMAL",
    ),
]


class MockProvider:
    """Deterministic offline provider supporting the full GateLine rebooking & escalation flows."""

    async def run_turn(
        self,
        *,
        user_text: str,
        history: list[dict[str, str]],
        session_context: dict[str, Any],
        execute_tool: ToolExecutor,
        max_tool_rounds: int = 3,
    ) -> AgentTurnResult:
        low = user_text.lower().strip()
        invocations: list[ToolInvocation] = []
        hints: list[str] = []

        async def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
            t0 = time.perf_counter()
            res = await execute_tool(name, args)
            invocations.append(
                ToolInvocation(
                    name=name,
                    args=args,
                    result=res,
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                )
            )
            hints.extend(_extract_hints(name, res))
            return res

        active_pnr: str | None = session_context.get("pnr")

        # 1. Immediate complex-service-needs / human escalation check
        for keywords, reason_code, urgency in COMPLEX_TRIGGERS:
            if any(kw in low for kw in keywords):
                res = await call(
                    "request_human_handoff",
                    {
                        "pnr": active_pnr,
                        "reason_code": reason_code,
                        "urgency": urgency,
                        "summary": f"Caller requested assistance regarding: {user_text[:180]}",
                    },
                )
                ref = res.get("handoff_ref", "HO-0000")
                if res.get("transfer_enabled"):
                    return AgentTurnResult(
                        reply=(
                            f"I'm connecting you straight to a specialist with your full trip summary, "
                            f"reference {ref}. One moment while I bring them on."
                        ),
                        tool_invocations=invocations,
                        should_end_call=True,
                        transfer_requested=True,
                        handoff_ref=ref,
                        updated_hints=hints,
                    )
                return AgentTurnResult(
                    reply=(
                        f"I want a specialist to handle that personally so nothing gets missed. "
                        f"I've sent your full summary with reference {ref} for immediate follow-up."
                    ),
                    tool_invocations=invocations,
                    should_end_call=True,
                    handoff_ref=ref,
                    updated_hints=hints,
                )

        # 2. High frustration detection
        frustration_words = ("ridiculous", "unacceptable", "furious", "terrible", "useless")
        if any(w in low for w in frustration_words):
            prior_frust = int(session_context.get("frustration_count", 0))
            if prior_frust >= 1:
                res = await call(
                    "request_human_handoff",
                    {
                        "pnr": active_pnr,
                        "reason_code": "HIGH_FRUSTRATION",
                        "urgency": "HIGH",
                        "summary": "Caller remained frustrated after empathetic recovery attempt.",
                    },
                )
                ref = res.get("handoff_ref", "HO-0000")
                return AgentTurnResult(
                    reply=(
                        f"I'm sorry for the stress — let me hand this to a human specialist right away. "
                        f"Your reference is {ref}, and they have everything we discussed."
                    ),
                    tool_invocations=invocations,
                    should_end_call=True,
                    handoff_ref=ref,
                    updated_hints=hints,
                )
            session_context["frustration_count"] = prior_frust + 1
            return AgentTurnResult(
                reply=(
                    "I'm really sorry for how frustrating this delay is. "
                    "I can fix your flight right now or connect you to a specialist — what works best?"
                ),
                tool_invocations=invocations,
                updated_hints=hints,
            )

        # 3. Booking lookup if PNR / last name provided
        pnr_match = re.search(r"\b([A-Za-z]{2}\s*[- ]?\s*\d{3}\s*[- ]?\s*[A-Za-z])\b", user_text)
        known_names = {"patel": "Patel", "kim": "Kim", "nair": "Nair", "rivera": "Rivera"}
        name_match = next((v for k, v in known_names.items() if k in low), None)
        if pnr_match or (not active_pnr and name_match):
            lookup_args: dict[str, Any] = {}
            if pnr_match:
                lookup_args["pnr"] = normalize_pnr(pnr_match.group(1))
            elif name_match:
                lookup_args["last_name"] = name_match
            res = await call("lookup_booking", lookup_args)
            if not res.get("ok"):
                fails = int(session_context.get("consecutive_failures", 0)) + 1
                session_context["consecutive_failures"] = fails
                if fails >= 2:
                    ho = await call(
                        "request_human_handoff",
                        {
                            "reason_code": "REPEATED_FAILURE",
                            "urgency": "NORMAL",
                            "summary": "Unable to locate booking after two attempts.",
                        },
                    )
                    ref = ho.get("handoff_ref", "HO-0000")
                    return AgentTurnResult(
                        reply=(
                            f"I still couldn't match that code. I've logged reference {ref} "
                            f"so a teammate can pull it up and help right away."
                        ),
                        tool_invocations=invocations,
                        should_end_call=True,
                        handoff_ref=ref,
                    )
                return AgentTurnResult(
                    reply="I didn't find that booking code. Could you repeat the six letters and numbers, or your last name?",
                    tool_invocations=invocations,
                )

            session_context["consecutive_failures"] = 0
            active_pnr = res["pnr"]
            orig = res["original_flight"]
            curr = res["current_flight"]
            first_name = res["passenger_name"].split()[0]

            if res["status"] == "REBOOKED":
                return AgentTurnResult(
                    reply=(
                        f"Welcome back, {first_name}! You're confirmed on {curr['flight_no']} "
                        f"leaving at {curr['scheduled_dep']} from Gate {curr['gate']}, seat {res['seat_no']}. "
                        f"Want to tweak anything or resend your confirmation text?"
                    ),
                    tool_invocations=invocations,
                    updated_hints=hints,
                )

            if orig["status"] == "CANCELED":
                status_line = f"your flight {orig['flight_no']} to {orig['destination_city']} was canceled due to {orig['disruption_reason'].lower()}"
            elif res.get("connection_flight"):
                conn = res["connection_flight"]
                status_line = (
                    f"{orig['flight_no']} is delayed {orig['delay_minutes'] // 60} hours "
                    f"and {orig['delay_minutes'] % 60} minutes, so you'll miss your {conn['destination_city']} connection"
                )
            else:
                status_line = f"{orig['flight_no']} is delayed {orig['delay_minutes']} minutes"

            return AgentTurnResult(
                reply=(
                    f"Got it, {first_name}. {status_line[0].upper() + status_line[1:]}. "
                    f"Want me to check nonstop options for tonight or tomorrow morning?"
                ),
                tool_invocations=invocations,
                updated_hints=hints,
            )

        if not active_pnr:
            fails = int(session_context.get("consecutive_failures", 0)) + 1
            session_context["consecutive_failures"] = fails
            if fails >= 2:
                ho = await call(
                    "request_human_handoff",
                    {
                        "reason_code": "REPEATED_FAILURE",
                        "urgency": "NORMAL",
                        "summary": "Could not capture booking code after two prompts.",
                    },
                )
                ref = ho.get("handoff_ref", "HO-0000")
                return AgentTurnResult(
                    reply=f"I'm having trouble catching your booking code. Reference {ref} is logged for a teammate.",
                    tool_invocations=invocations,
                    should_end_call=True,
                    handoff_ref=ref,
                )
            return AgentTurnResult(
                reply="I'd be happy to help rebook that. What's your six-character booking code or last name?",
                tool_invocations=invocations,
            )

        # 4. SMS resend
        if ("resend" in low or "text" in low or "sms" in low) and "voucher" not in low and "confirm" not in low and "yes" not in low:
            res = await call("send_itinerary_sms", {"pnr": active_pnr})
            return AgentTurnResult(
                reply="Done — I've sent your updated itinerary text to your screen and phone.",
                tool_invocations=invocations,
                updated_hints=hints,
            )

        # 5. Voucher-only request
        if "voucher" in low and session_context.get("booking_status") != "SEAT_HELD":
            vtype = "HOTEL" if "hotel" in low else "MEAL"
            res = await call("issue_voucher", {"pnr": active_pnr, "type": vtype})
            if not res.get("ok"):
                return AgentTurnResult(
                    reply=str(res.get("reason") or "That voucher isn't eligible for this booking."),
                    tool_invocations=invocations,
                )
            await call("send_itinerary_sms", {"pnr": active_pnr})
            return AgentTurnResult(
                reply=(
                    f"All set — I issued your {vtype.lower()} voucher for ${res['amount_usd']}, "
                    f"code {res['code']}, and updated your itinerary text."
                ),
                tool_invocations=invocations,
                updated_hints=hints,
            )

        # 6. Explicit confirmation of held seat
        confirm_words = ("yes", "confirm", "lock it in", "book it", "sounds good", "go ahead")
        if session_context.get("held_flight_no") and any(w in low for w in confirm_words):
            held_flight = str(session_context["held_flight_no"])
            held_seat = str(session_context["held_seat_no"])
            res = await call(
                "confirm_rebooking",
                {"pnr": active_pnr, "flight_no": held_flight, "seat_no": held_seat},
            )
            if not res.get("ok"):
                return AgentTurnResult(
                    reply=str(res.get("message") or "That hold expired — want me to grab the seat again?"),
                    tool_invocations=invocations,
                )
            voucher_note = ""
            if "hotel" in low or res.get("hotel_voucher_eligible"):
                v_res = await call("issue_voucher", {"pnr": active_pnr, "type": "HOTEL"})
                if v_res.get("ok"):
                    voucher_note = f" Plus a hotel voucher, code {v_res['code']}."
            elif "meal" in low:
                v_res = await call("issue_voucher", {"pnr": active_pnr, "type": "MEAL"})
                if v_res.get("ok"):
                    voucher_note = f" Plus a ${v_res['amount_usd']} meal voucher, code {v_res['code']}."

            await call("send_itinerary_sms", {"pnr": active_pnr})
            return AgentTurnResult(
                reply=(
                    f"Confirmed! You're booked on {res['flight_no']}, seat {res['seat_no']}, "
                    f"Gate {res['gate']}, code {res['confirmation_code']}, no fee.{voucher_note} "
                    f"I just sent your updated pass by text."
                ),
                tool_invocations=invocations,
                updated_hints=hints,
            )

        # 7. Select a specific flight or hold a seat
        flight_match = re.search(r"\b(GL\s*-?\s*\d{3})\b", user_text, flags=re.I)
        wants_hold = any(w in low for w in ("hold", "take ", "pick ", "book ", "first one"))
        seat_pref = "window" if "window" in low else ("aisle" if "aisle" in low else None)
        window = (
            "tomorrow_morning"
            if any(w in low for w in ("tomorrow", "morning", "hotel"))
            else ("tonight" if "tonight" in low else "any")
        )

        if flight_match or (wants_hold and session_context.get("last_options")):
            target_flight = (
                flight_match.group(1).upper().replace(" ", "")
                if flight_match
                else session_context["last_options"][0]["flight_no"]
            )
            if not target_flight.startswith("GL-"):
                target_flight = "GL-" + target_flight[2:]
            pref = seat_pref or "window"
            res = await call(
                "hold_seat",
                {"pnr": active_pnr, "flight_no": target_flight, "seat_pref": pref},
            )
            if not res.get("ok"):
                alt = res.get("alternative_seat_pref")
                if alt:
                    return AgentTurnResult(
                        reply=f"{res.get('message')} Want me to hold an {alt} seat on {target_flight} instead?",
                        tool_invocations=invocations,
                    )
                return AgentTurnResult(
                    reply=str(res.get("message") or "That flight isn't available — want to hear other options?"),
                    tool_invocations=invocations,
                )
            hotel_note = " It also qualifies for a hotel voucher." if res.get("hotel_voucher_eligible") else ""
            return AgentTurnResult(
                reply=(
                    f"I'm holding seat {res['held_seat_no']} ({res['seat_pref']}) on {res['held_flight_no']}, "
                    f"departing {res['departure']}, arriving {res['arrival']}, zero change fee.{hotel_note} "
                    f"Want me to lock that in?"
                ),
                tool_invocations=invocations,
                updated_hints=hints,
            )

        # 8. Search alternatives (default action for options / pivots / seat checks)
        search_res = await call(
            "search_alternatives",
            {
                "pnr": active_pnr,
                "window": window,
                "seat_pref": seat_pref,
                "nonstop_only": "nonstop" in low or "direct" in low,
            },
        )
        options = search_res.get("options", [])
        session_context["last_options"] = options
        if not options:
            return AgentTurnResult(
                reply="I didn't see flights matching all of those filters. Want me to check both tonight and tomorrow morning?",
                tool_invocations=invocations,
                updated_hints=hints,
            )
        top = options[:2]
        if len(top) == 1:
            o = top[0]
            h = " plus a hotel voucher" if o["hotel_voucher_eligible"] else ""
            return AgentTurnResult(
                reply=(
                    f"I have {o['flight_no']} departing {o['departure']}, arriving {o['arrival']}, "
                    f"no change fee{h}. Want me to hold a seat on it?"
                ),
                tool_invocations=invocations,
                updated_hints=hints,
            )
        o1, o2 = top[0], top[1]
        o2_extra = " with a hotel voucher" if o2["hotel_voucher_eligible"] else ""
        return AgentTurnResult(
            reply=(
                f"I have {o1['flight_no']} at {o1['departure']} nonstop, or "
                f"{o2['flight_no']} at {o2['departure']}{o2_extra}, both zero change fee. "
                f"Which should I hold for you?"
            ),
            tool_invocations=invocations,
            updated_hints=hints,
        )
