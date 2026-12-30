from __future__ import annotations

import re
import time
from typing import Any

from google import genai
from google.genai import types

from app.config import Settings
from app.providers.base import AgentTurnResult, ToolExecutor, ToolInvocation
from app.providers.prompts import SYSTEM_PROMPT, TOOL_DECLARATIONS


def sanitize_for_tts(text: str) -> str:
    """Strip markdown, bullets, and emojis so ConversationRelay TTS sounds natural."""
    cleaned = text.replace("**", "").replace("__", "").replace("`", "")
    cleaned = re.sub(r"^\s*[-*•#]+\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # Keep replies punchy for phone playback
    if len(cleaned) > 420:
        cleaned = cleaned[:417].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return cleaned


def _extract_hints(tool_name: str, result: dict[str, Any]) -> list[str]:
    hints: list[str] = []
    if not result.get("ok"):
        return hints
    if tool_name == "lookup_booking":
        for key in ("pnr", "final_destination"):
            val = result.get(key)
            if val:
                hints.append(str(val))
        orig = result.get("original_flight") or {}
        if orig.get("flight_no"):
            hints.append(str(orig["flight_no"]))
    elif tool_name == "search_alternatives":
        for opt in result.get("options", []):
            if opt.get("flight_no"):
                hints.append(str(opt["flight_no"]))
    elif tool_name == "hold_seat":
        if result.get("held_seat_no"):
            hints.append(str(result["held_seat_no"]))
    return hints


def _build_gemini_tools() -> list[types.Tool]:
    declarations = [
        types.FunctionDeclaration(
            name=decl["name"],
            description=decl["description"],
            parameters_json_schema=decl["parameters"],
        )
        for decl in TOOL_DECLARATIONS
    ]
    return [types.Tool(function_declarations=declarations)]


class GeminiProvider:
    """Native async Google Gemini provider using google-genai SDK."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = genai.Client(api_key=settings.gemini_api_key)
        self._tools = _build_gemini_tools()

    def _build_contents(
        self,
        history: list[dict[str, str]],
        user_text: str,
        session_context: dict[str, Any],
    ) -> list[types.Content]:
        contents: list[types.Content] = []
        recent = history[-12:]
        for item in recent:
            role = "user" if item.get("role") == "caller" else "model"
            text = str(item.get("content", "")).strip()
            if text:
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))

        ctx_bits: list[str] = []
        if session_context.get("pnr"):
            ctx_bits.append(f"active_pnr={session_context['pnr']}")
        if session_context.get("booking_status"):
            ctx_bits.append(f"status={session_context['booking_status']}")
        if session_context.get("held_flight_no"):
            ctx_bits.append(
                f"held={session_context['held_flight_no']} seat={session_context.get('held_seat_no')}"
            )
        if session_context.get("consecutive_failures"):
            ctx_bits.append(f"consecutive_failures={session_context['consecutive_failures']}")

        prompt_text = user_text
        if ctx_bits:
            prompt_text = f"[Session state: {', '.join(ctx_bits)}]\nCaller said: {user_text}"
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=prompt_text)]))
        return contents

    async def _generate_with_fallback(
        self,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> Any:
        models_to_try = [self._settings.gemini_model]
        fb = self._settings.gemini_model_fallback
        if fb and fb != self._settings.gemini_model:
            models_to_try.append(fb)

        last_err: Exception | None = None
        for model_name in models_to_try:
            try:
                return await self._client.aio.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                if "not found" in msg or "404" in msg or "unsupported" in msg:
                    continue
                raise
        assert last_err is not None
        raise last_err

    async def run_turn(
        self,
        *,
        user_text: str,
        history: list[dict[str, str]],
        session_context: dict[str, Any],
        execute_tool: ToolExecutor,
        max_tool_rounds: int = 3,
    ) -> AgentTurnResult:
        contents = self._build_contents(history, user_text, session_context)
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=self._tools,
            temperature=0.3,
            max_output_tokens=220,
        )

        invocations: list[ToolInvocation] = []
        hints: list[str] = []
        should_end_call = False
        transfer_requested = False
        handoff_ref: str | None = None

        for _ in range(max_tool_rounds + 1):
            response = await self._generate_with_fallback(contents, config)
            function_calls = getattr(response, "function_calls", None) or []

            if not function_calls:
                raw_text = getattr(response, "text", None) or ""
                reply = sanitize_for_tts(raw_text) or (
                    "Sorry, could you say that one more time? I'm right here."
                )
                return AgentTurnResult(
                    reply=reply,
                    tool_invocations=invocations,
                    should_end_call=should_end_call,
                    transfer_requested=transfer_requested,
                    handoff_ref=handoff_ref,
                    updated_hints=hints,
                )

            # Append model turn (including function_call parts & any thought signatures)
            if response.candidates and response.candidates[0].content:
                contents.append(response.candidates[0].content)

            fn_response_parts: list[types.Part] = []
            for fc in function_calls:
                name = str(fc.name)
                args = dict(fc.args or {})
                t0 = time.perf_counter()
                result = await execute_tool(name, args)
                dt_ms = int((time.perf_counter() - t0) * 1000)
                invocations.append(
                    ToolInvocation(name=name, args=args, result=result, latency_ms=dt_ms)
                )
                hints.extend(_extract_hints(name, result))

                if name == "request_human_handoff" and result.get("ok"):
                    handoff_ref = str(result.get("handoff_ref"))
                    transfer_requested = bool(result.get("transfer_enabled"))
                    should_end_call = True

                fn_response_parts.append(
                    types.Part.from_function_response(name=name, response=result)
                )

            contents.append(types.Content(role="user", parts=fn_response_parts))

        return AgentTurnResult(
            reply="I hit a snag checking that. Let me get a teammate to follow up with your full trip details.",
            tool_invocations=invocations,
            should_end_call=should_end_call,
            transfer_requested=transfer_requested,
            handoff_ref=handoff_ref,
            updated_hints=hints,
        )
