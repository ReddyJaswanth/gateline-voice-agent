"""Optional live smoke test for your Gemini API key.

Usage (from backend/):
    uv run python ../scripts/check_gemini.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.config import get_settings
from app.providers.gemini import GeminiProvider


async def main() -> None:
    settings = get_settings()
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is empty. Add it to .env first.")
        sys.exit(1)

    provider = GeminiProvider(settings)

    async def fake_tool(name: str, args: dict) -> dict:
        print(f"Tool called: {name}({args})")
        return {"ok": True, "pnr": "TW402A", "passenger_name": "Maya Patel", "status": "DELAYED"}

    res = await provider.run_turn(
        user_text="Hi, my booking code is TW402A",
        history=[],
        session_context={},
        execute_tool=fake_tool,
    )
    print(f"Model: {settings.gemini_model}")
    print(f"Reply: {res.reply}")
    print(f"Tools: {[t.name for t in res.tool_invocations]}")


if __name__ == "__main__":
    asyncio.run(main())
