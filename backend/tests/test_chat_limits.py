from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.dependencies import get_agent_provider
from app.main import app
from app.models import ChatRestriction, ChatViolation


def _start_chat(client, headers: dict[str, str]) -> int:
    response = client.post("/api/v1/chat/conversations", headers=headers)
    assert response.status_code == 200
    return response.json()["id"]


@pytest.mark.parametrize("message", ["طلا چنده؟", "بلیط چنده؟", "asdf qwer zxcv"])
def test_off_topic_or_context_free_price_question_starts_ten_minute_limit(
    client, auth_headers, message
):
    conversation_id = _start_chat(client, auth_headers)

    responses = [
        client.post(
            f"/api/v1/chat/conversations/{conversation_id}/messages",
            headers=auth_headers,
            json={"text": message},
        )
        for _ in range(3)
    ]

    assert all(response.status_code == 200 for response in responses)
    assert responses[0].json()["limited"] is False
    assert responses[0].json()["retry_after_seconds"] is None
    assert "هشدار ۱ از ۳" in responses[0].json()["reply"]
    assert responses[1].json()["limited"] is False
    assert "هشدار ۲ از ۳" in responses[1].json()["reply"]
    body = responses[2].json()
    assert body["limited"] is True
    assert body["retry_after_seconds"] == 600
    assert "۱۰ دقیقه" in body["reply"]
    assert "سایت اصلی فلای‌تودی" in body["reply"]
    assert body["flights"] == []
    assert body["hotels"] == []


def test_limit_is_account_wide_and_blocks_agent_calls(client, auth_headers):
    class AgentThatMustNotRun:
        def interpret_message(self, _context):
            raise AssertionError("Claude/agent must not be called for a limited account")

        def compose_reply(self, _context):
            raise AssertionError("Claude/agent must not be called for a limited account")

    app.dependency_overrides[get_agent_provider] = lambda: AgentThatMustNotRun()
    try:
        first_conversation = _start_chat(client, auth_headers)
        first = client.post(
            f"/api/v1/chat/conversations/{first_conversation}/messages",
            headers=auth_headers,
            json={"text": "قیمت سکه چنده؟"},
        )
        second_warning = client.post(
            f"/api/v1/chat/conversations/{first_conversation}/messages",
            headers=auth_headers,
            json={"text": "قیمت دلار چنده؟"},
        )
        limited = client.post(
            f"/api/v1/chat/conversations/{first_conversation}/messages",
            headers=auth_headers,
            json={"text": "طلا چنده؟"},
        )
        second_conversation = _start_chat(client, auth_headers)
        departure = date.today() + timedelta(days=7)
        returned = departure + timedelta(days=3)
        second = client.post(
            f"/api/v1/chat/conversations/{second_conversation}/messages",
            headers=auth_headers,
            json={
                "text": f"از تهران به کیش {departure} تا {returned} برای ۱ نفر"
            },
        )
    finally:
        app.dependency_overrides.pop(get_agent_provider, None)

    assert first.status_code == 200
    assert first.json()["limited"] is False
    assert second_warning.json()["limited"] is False
    assert limited.json()["limited"] is True
    assert second.status_code == 200
    assert second.json()["limited"] is True
    assert 1 <= second.json()["retry_after_seconds"] <= 600
    assert "باقی مانده" in second.json()["reply"]

    attachment = client.post(
        f"/api/v1/chat/conversations/{second_conversation}/attachments",
        headers=auth_headers,
        files={"file": ("ignored.jpg", b"must-not-be-read", "image/jpeg")},
    )
    assert attachment.status_code == 200
    assert attachment.json()["limited"] is True
    assert attachment.json()["stored"] is False


def test_valid_route_specific_ticket_request_is_not_limited(client, auth_headers):
    conversation_id = _start_chat(client, auth_headers)

    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": "قیمت بلیط تهران به کیش برای پس فردا تا سه روز بعد برای ۱ نفر"
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["limited"] is False
    assert body["retry_after_seconds"] is None
    assert body["flights"]


def test_greeting_is_allowed_and_expired_limit_is_removed(client, auth_headers):
    conversation_id = _start_chat(client, auth_headers)
    greeting = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "سلام"},
    )
    assert greeting.status_code == 200
    assert greeting.json()["limited"] is False

    limited = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "قیمت دلار چنده؟"},
    )
    assert limited.json()["limited"] is False
    client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "طلا چنده؟"},
    )
    limited = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "سکه چنده؟"},
    )
    assert limited.json()["limited"] is True

    with SessionLocal() as db:
        restriction = db.scalar(select(ChatRestriction))
        assert restriction is not None
        restriction.limited_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    departure = date.today() + timedelta(days=7)
    returned = departure + timedelta(days=3)
    resumed = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": f"از تهران به کیش {departure} تا {returned} برای ۱ نفر"},
    )

    assert resumed.status_code == 200
    assert resumed.json()["limited"] is False
    assert resumed.json()["flights"]


def test_valid_trip_resets_previous_off_topic_warnings(client, auth_headers):
    conversation_id = _start_chat(client, auth_headers)
    first_warning = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "طلا چنده؟"},
    )
    assert "هشدار ۱ از ۳" in first_warning.json()["reply"]

    departure = date.today() + timedelta(days=7)
    returned = departure + timedelta(days=3)
    valid = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": f"از تهران به کیش {departure} تا {returned} برای ۱ نفر"},
    )
    assert valid.json()["limited"] is False
    assert valid.json()["flights"]

    warning_after_valid_trip = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "دلار چنده؟"},
    )
    assert warning_after_valid_trip.json()["limited"] is False
    assert "هشدار ۱ از ۳" in warning_after_valid_trip.json()["reply"]


def test_unknown_return_answer_is_contextual_and_one_way_trip_can_continue(
    client, auth_headers
):
    conversation_id = _start_chat(client, auth_headers)
    started = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "از تهران به کیش پس فردا"},
    )
    assert started.json()["missing_field"] == "return_preference"
    assert "بلیط برگشت هم می‌خواهید؟" in started.json()["reply"]

    unknown = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "نمی دونم"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["limited"] is False
    assert unknown.json()["missing_field"] == "return_preference"
    assert "فقط رفت" in unknown.json()["reply"]
    with SessionLocal() as db:
        assert db.scalar(select(ChatViolation)) is None

    one_way = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "من ممکنه اصلاً بر نگردم؛ فقط رفت برای ۱ نفر"},
    )
    body = one_way.json()
    assert one_way.status_code == 200
    assert body["limited"] is False
    assert body["missing_field"] is None
    assert body["collected"]["one_way"] is True
    assert body["collected"]["return_date"] is None
    assert body["flights"]
    assert body["hotels"] == []
    assert "یک‌طرفه" in body["reply"]


def test_staying_there_is_a_one_way_answer_not_an_off_topic_violation(
    client, auth_headers
):
    conversation_id = _start_chat(client, auth_headers)
    started = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "فقط پرواز از تهران به کیش پس فردا"},
    )
    assert started.json()["missing_field"] == "return_preference"

    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "می‌مانم همان‌جا، برای ۱ نفر"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["limited"] is False
    assert body["missing_field"] is None
    assert body["collected"]["service_type"] == "flight"
    assert body["collected"]["one_way"] is True
    assert body["flights"]
    assert body["hotels"] == []


@pytest.mark.parametrize("text", [
    "برگشت لازم ندارم",
    "۱-برگشت لازم ندارم",
    "تاریخ برگشت رو لازم نداریم",
    "نیازی به بلیت برگشت ندارم",
    "برگشت لازم نیست",
    "یک طرفه",
    "یک‌طرفه.",
    "یکطرفه",
    "یک-طرفه",
    "یه‌طرفه",
    "۱ طرفه",
    "یک\u200bطرفه",
    "نه",
    "نخیر، نمی‌خوام",
])
def test_declining_return_skips_date_and_continues_one_way(client, auth_headers, text):
    conversation_id = _start_chat(client, auth_headers)
    url = f"/api/v1/chat/conversations/{conversation_id}/messages"
    started = client.post(url, headers=auth_headers, json={"text": "پرواز از تهران به کیش پس‌فردا"})
    assert started.json()["missing_field"] == "return_preference"
    assert "بلیط برگشت هم می‌خواهید؟" in started.json()["reply"]
    assert not started.json()["collected"]["round_trip"]

    declined = client.post(url, headers=auth_headers, json={"text": text})
    assert declined.status_code == 200
    body = declined.json()
    assert body["limited"] is False
    assert body["missing_field"] == "travelers"
    assert body["collected"]["one_way"] is True
    assert body["collected"]["return_date"] is None
    assert "مسافر" in body["reply"]
    assert "برگشت" not in body["reply"]
    with SessionLocal() as db:
        assert db.scalar(select(ChatViolation)) is None

    result = client.post(url, headers=auth_headers, json={"text": "۱"}).json()
    assert result["missing_field"] is None
    assert result["collected"]["departure_date"] == started.json()["collected"]["departure_date"]
    assert result["collected"]["one_way"] is True
    assert result["collected"]["travelers"] == 1
    assert result["flights"]
    assert result["hotels"] == []


def test_one_way_as_first_message_infers_flight_without_warning(client, auth_headers):
    conversation_id = _start_chat(client, auth_headers)
    url = f"/api/v1/chat/conversations/{conversation_id}/messages"
    result = client.post(url, headers=auth_headers, json={"text": "یه طرفه"}).raise_for_status().json()
    assert result["collected"]["service_type"] == "flight"
    assert result["collected"]["one_way"]
    assert result["missing_field"] == "origin"
    with SessionLocal() as db:
        assert db.scalar(select(ChatViolation)) is None


@pytest.mark.parametrize("answer", ["بله", "آره، می‌خوام", "برگشت هم می‌خوام"])
def test_reply_yes_to_return_preference_then_collect_return_date(client, auth_headers, answer):
    conversation_id = _start_chat(client, auth_headers)
    url = f"/api/v1/chat/conversations/{conversation_id}/messages"
    departure = date.today() + timedelta(days=5)
    returned = departure + timedelta(days=2)
    started = client.post(url, headers=auth_headers, json={
        "text": f"پرواز از تهران به کیش {departure} برای ۲ نفر",
    }).raise_for_status().json()
    assert started["missing_field"] == "return_preference"
    assert "بلیط برگشت هم می‌خواهید؟" in started["reply"]

    accepted = client.post(url, headers=auth_headers, json={"text": answer}).raise_for_status().json()
    assert accepted["missing_field"] == "return_date"
    assert "چه روزی می‌خواهید برگردید؟" in accepted["reply"]
    assert accepted["collected"]["round_trip"] and not accepted["collected"]["one_way"]
    assert accepted["flights"] == []
    with SessionLocal() as db:
        assert db.scalar(select(ChatViolation)) is None

    result = client.post(url, headers=auth_headers, json={"text": str(returned)}).raise_for_status().json()
    assert result["missing_field"] is None
    assert result["collected"]["return_date"] == str(returned)
    assert result["flights"] and result["return_flights"]
    assert result["hotels"] == []


def test_return_date_directly_answers_preference(client, auth_headers):
    conversation_id = _start_chat(client, auth_headers)
    url = f"/api/v1/chat/conversations/{conversation_id}/messages"
    departure = date.today() + timedelta(days=5)
    returned = departure + timedelta(days=2)
    started = client.post(url, headers=auth_headers, json={
        "text": f"پرواز از تهران به کیش {departure} برای ۱ نفر",
    }).raise_for_status().json()
    assert started["missing_field"] == "return_preference"

    result = client.post(url, headers=auth_headers, json={
        "text": f"برگشت {returned}",
    }).raise_for_status().json()
    assert result["missing_field"] is None
    assert result["flights"] and result["return_flights"]
    assert result["collected"]["round_trip"]
