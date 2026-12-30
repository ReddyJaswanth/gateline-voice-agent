from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    db_file = tmp_path / "test_gateline.db"
    test_settings = Settings(
        app_env="development",
        llm_provider="mock",
        twilio_validate_signature=False,
        sms_enabled=False,
        transfer_enabled=False,
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        public_base_url="https://demo.example",
        _env_file=None,  # type: ignore[call-arg]
    )
    import app.db as db_module

    db_module._engine = None
    db_module._session_factory = None

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings

    # Ensure routes using get_settings() directly see test settings
    import app.config as cfg_module

    cfg_module.get_settings.cache_clear()
    orig_get_settings = cfg_module.get_settings
    import app.twilio.routes as tw_routes

    tw_routes.get_settings = lambda: test_settings
    db_module.get_settings = lambda: test_settings

    try:
        with TestClient(app) as tc:
            yield tc
    finally:
        tw_routes.get_settings = orig_get_settings
        db_module.get_settings = orig_get_settings
        db_module._engine = None
        db_module._session_factory = None
        cfg_module.get_settings.cache_clear()


def test_health_and_state(client: TestClient) -> None:
    assert client.get("/healthz").json()["status"] == "ok"
    state = client.get("/api/state").json()
    pnrs = {b["pnr"] for b in state["bookings"]}
    assert {"TW402A", "GL881B", "FR305C", "CB909D"}.issubset(pnrs)


def test_twilio_voice_returns_conversation_relay_twiml(client: TestClient) -> None:
    res = client.post("/twilio/voice", data={"From": "+15550001111", "CallSid": "CA-TEST-1"})
    assert res.status_code == 200
    body = res.text
    assert "<ConversationRelay" in body
    assert 'ignoreBackchannel="true"' in body
    assert 'wss://demo.example/twilio/relay' in body


def test_simulator_full_flow_and_complex_escalation(client: TestClient) -> None:
    r1 = client.post("/api/simulate/turn", json={"call_sid": "SIM-1", "text": "TW402A"}).json()
    assert "Maya" in r1["reply"]
    assert any(t["name"] == "lookup_booking" for t in r1["tool_calls"])

    r2 = client.post(
        "/api/simulate/turn", json={"call_sid": "SIM-1", "text": "check tomorrow morning nonstop"}
    ).json()
    assert "GL-104" in r2["reply"]

    r3 = client.post(
        "/api/simulate/turn", json={"call_sid": "SIM-1", "text": "hold GL-104 window"}
    ).json()
    assert "holding seat" in r3["reply"].lower()

    r4 = client.post(
        "/api/simulate/turn", json={"call_sid": "SIM-1", "text": "yes lock it in"}
    ).json()
    assert "confirmed" in r4["reply"].lower()
    assert "GL-104" in r4["reply"]

    # Complex service need triggers immediate high-urgency escalation
    r5 = client.post(
        "/api/simulate/turn",
        json={"call_sid": "SIM-2", "text": "I need wheelchair assistance for my flight"},
    ).json()
    assert r5["should_end_call"] is True
    assert r5["handoff_ref"].startswith("HO-")
    assert any(t["name"] == "request_human_handoff" for t in r5["tool_calls"])


def test_relay_ws_barge_in_and_dynamic_hints(client: TestClient) -> None:
    with client.websocket_connect("/twilio/relay") as ws:
        ws.send_text(
            json.dumps({"type": "setup", "callSid": "CA-WS-01", "from": "+15559990000"})
        )
        ws.send_text(json.dumps({"type": "prompt", "voicePrompt": "TW402A", "last": True}))

        messages = []
        for _ in range(3):
            msg = json.loads(ws.receive_text())
            messages.append(msg)
            if msg.get("type") == "text":
                break

        assert any(m["type"] == "config" and "TW402A" in m.get("hints", "") for m in messages)
        text_msg = next(m for m in messages if m["type"] == "text")
        assert "Maya" in text_msg["token"]
        assert text_msg["last"] is True

        # Send barge-in interrupt
        ws.send_text(
            json.dumps(
                {
                    "type": "interrupt",
                    "utteranceUntilInterrupt": "Got it, Maya",
                    "durationUntilInterruptMs": 420,
                }
            )
        )
        # Follow-up pivot prompt after interruption
        ws.send_text(
            json.dumps(
                {
                    "type": "prompt",
                    "voicePrompt": "Actually check tomorrow morning nonstop",
                    "last": True,
                }
            )
        )
        pivot_msgs = []
        for _ in range(3):
            m = json.loads(ws.receive_text())
            pivot_msgs.append(m)
            if m.get("type") == "text":
                break
        pivot_text = next(m for m in pivot_msgs if m["type"] == "text")
        assert "GL-104" in pivot_text["token"]
