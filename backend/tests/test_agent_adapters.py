import json
from datetime import date, timedelta
from types import SimpleNamespace

import httpx

from app import dependencies
from app.adapters.agents import ClaudeAgentAdapter, DeterministicAgentAdapter
from app.dependencies import get_agent_provider
from app.main import app
from app.ports import (
    AgentContext,
    AgentFlightOption,
    AgentHotelOption,
    AgentMessageContext,
)


def agent_context() -> AgentContext:
    return AgentContext(
        deterministic_reply="مقصد سفرتان کدام شهر است؟",
        missing_field="destination",
        origin="تهران",
        destination=None,
        departure_date=date(2026, 12, 1),
        return_date=date(2026, 12, 4),
        travelers=2,
        flights=(
            AgentFlightOption(
                id=10,
                airline="هواپیمایی آزمایشی",
                flight_number="FA100",
                departure_date=date(2026, 12, 1),
                departure_time="09:30",
            ),
        ),
        hotels=(
            AgentHotelOption(
                id=20,
                name="هتل آزمایشی",
                stars=4,
                amenities="صبحانه",
            ),
        ),
    )


def test_deterministic_agent_returns_authoritative_reply():
    context = agent_context()
    assert DeterministicAgentAdapter().compose_reply(context) == context.deterministic_reply


def test_claude_agent_sends_only_allowlisted_trip_state():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": "لطفاً مقصد سفرتان را بفرمایید."}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = ClaudeAgentAdapter(
        api_key="test-server-key",
        model="claude-sonnet-5-5",
        client=client,
    )

    assert adapter.compose_reply(agent_context()) == "لطفاً مقصد سفرتان را بفرمایید."
    assert captured["headers"]["x-api-key"] == "test-server-key"
    assert captured["headers"]["anthropic-version"] == "2026-10-21"
    assert captured["payload"]["model"] == "claude-sonnet-5-5"

    safe_state = json.loads(captured["payload"]["messages"][0]["content"])
    assert set(safe_state) == {
        "missing_field",
        "service_type",
        "origin",
        "destination",
        "departure_date",
        "return_date",
        "travelers",
        "flights",
        "hotels",
        "deterministic_reply",
    }
    assert safe_state["flights"][0]["flight_number"] == "FA100"
    assert safe_state["hotels"][0]["name"] == "هتل آزمایشی"
    assert "price" not in json.dumps(safe_state)
    assert "capacity" not in json.dumps(safe_state)
    assert not {
        "phone",
        "token",
        "document_number",
        "document_image",
        "payment_amount",
    }.intersection(safe_state)


def test_claude_agent_falls_back_on_provider_error_or_unsafe_reply():
    context = agent_context()

    error_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(503, json={"error": "unavailable"})
        )
    )
    error_adapter = ClaudeAgentAdapter(
        api_key="test-server-key",
        model="claude-sonnet-5-5",
        client=error_client,
    )
    assert error_adapter.compose_reply(context) == context.deterministic_reply

    unsafe_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "content": [
                        {"type": "text", "text": "لطفاً شماره پاسپورت را بفرستید."}
                    ]
                },
            )
        )
    )
    unsafe_adapter = ClaudeAgentAdapter(
        api_key="test-server-key",
        model="claude-sonnet-5-5",
        client=unsafe_client,
    )
    assert unsafe_adapter.compose_reply(context) == context.deterministic_reply


def test_claude_interprets_destination_change_with_redacted_travel_message():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "content": [
                    {
                        "type": "text",
                        "text": '{"intent":"change_destination","destination":null}',
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = ClaudeAgentAdapter(
        api_key="test-server-key",
        model="claude-sonnet-5-5",
        client=client,
    )
    interpretation = adapter.interpret_message(
        AgentMessageContext(
            text="می‌خوام مقصدم رو عوض کنم؛ شماره من 09121111111 است",
            origin="تهران",
            destination="کیش",
            departure_date=date(2026, 12, 1),
            return_date=date(2026, 12, 4),
            travelers=2,
        )
    )

    assert interpretation.name == "change_destination"
    assert interpretation.llm_attempted is True
    assert interpretation.llm_succeeded is True
    assert captured["payload"]["thinking"] == {"type": "between_tools"}
    assert captured["payload"]["output_config"] == {"effort": "low"}
    safe_input = json.loads(captured["payload"]["messages"][0]["content"])
    assert "09121111111" not in safe_input["message"]
    assert "[حذف‌شده]" in safe_input["message"]
    assert safe_input["current_trip"]["destination"] == "کیش"


def test_claude_one_way_intent_advances_chat_for_a_paraphrase(client, auth_headers):
    awaiting_return = "تاریخ برگشت را بنویسید."
    paraphrase = "بلیت هواپیما فقط برای رسیدن به کیش به کارم میاد، بعدش با کشتی ادامه می‌دم"
    response_contexts = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        state = json.loads(payload["messages"][0]["content"])
        if "message" in state:
            if state["message"] == paraphrase:
                assert "one_way" in payload["system"]
                assert state["current_trip"]["missing_field"] == "return_preference"
                assert state["current_trip"]["service_type"] == "flight"
                text = '{"intent":"one_way","destination":null}'
            else:
                text = '{"intent":"other","destination":null}'
        else:
            response_contexts.append(state)
            text = awaiting_return
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as model_client:
        adapter = ClaudeAgentAdapter(api_key="test-server-key", model="claude-sonnet-5-5", client=model_client)
        app.dependency_overrides[get_agent_provider] = lambda: adapter
        try:
            started = client.post("/api/v1/chat/conversations", headers=auth_headers)
            url = f"/api/v1/chat/conversations/{started.json()['id']}/messages"
            initial = client.post(url, headers=auth_headers, json={"text": "پرواز از تهران به کیش پس‌فردا"})
            assert initial.json()["missing_field"] == "return_preference"
            assert "بلیط برگشت هم می‌خواهید؟" in initial.json()["reply"]

            changed = client.post(url, headers=auth_headers, json={"text": paraphrase})
            assert changed.status_code == 200
            body = changed.json()
            assert body["collected"]["one_way"] is True
            assert body["collected"]["return_date"] is None
            assert body["missing_field"] == "travelers"
            assert "برگشت" not in body["reply"]

            result = client.post(url, headers=auth_headers, json={"text": "۱"}).json()
            assert result["missing_field"] is None
            assert result["flights"] and not result["hotels"]
            assert "برگشت" not in result["reply"]
            assert response_contexts == []
        finally:
            app.dependency_overrides.pop(get_agent_provider, None)


def test_agent_dependency_uses_claude_only_when_key_exists(monkeypatch):
    monkeypatch.setattr(
        dependencies,
        "get_settings",
        lambda: SimpleNamespace(
            anthropic_api_key=" test-server-key ",
            anthropic_model="claude-sonnet-5-5",
        ),
    )
    assert isinstance(get_agent_provider(), ClaudeAgentAdapter)

    monkeypatch.setattr(
        dependencies,
        "get_settings",
        lambda: SimpleNamespace(
            anthropic_api_key="",
            anthropic_model="claude-sonnet-5-5",
        ),
    )
    assert isinstance(get_agent_provider(), DeterministicAgentAdapter)


def test_chat_uses_agent_reply_without_sharing_raw_message(client, auth_headers):
    class InspectingAgent:
        def __init__(self) -> None:
            self.context: AgentContext | None = None

        def compose_reply(self, context: AgentContext) -> str:
            self.context = context
            return "پاسخ ایمن آزمایشی"

    agent = InspectingAgent()
    app.dependency_overrides[get_agent_provider] = lambda: agent
    try:
        started = client.post("/api/v1/chat/conversations", headers=auth_headers)
        travel_date = date.today() + timedelta(days=7)
        return_date = travel_date + timedelta(days=3)
        raw_message = (
            f"از تهران به کیش {travel_date} تا {return_date} برای 2 نفر "
            "شناسه-حساس-نباید-ارسال-شود"
        )
        response = client.post(
            f"/api/v1/chat/conversations/{started.json()['id']}/messages",
            headers=auth_headers,
            json={"text": raw_message},
        )
    finally:
        app.dependency_overrides.pop(get_agent_provider, None)

    assert response.status_code == 200
    assert response.json()["reply"].endswith("پاسخ ایمن آزمایشی")
    assert agent.context is not None
    assert "شناسه-حساس" not in repr(agent.context)
    assert agent.context.origin == "تهران"
    assert agent.context.destination == "کیش"
    assert agent.context.travelers == 2
    assert len(agent.context.flights) <= 3
    assert len(agent.context.hotels) <= 3
