from datetime import date, timedelta

import pytest

from app.services.agent import _extract_travelers
from app.services.persian_dates import (
    extract_dates,
    format_persian_date,
    gregorian_to_jalali,
    jalali_to_gregorian,
)


REFERENCE = date(2026, 11, 23)


def values(text: str) -> list[date]:
    return [item.value for item in extract_dates(text, reference=REFERENCE)]


@pytest.mark.parametrize(
    "text",
    (
        "۳ نفریم",
        "۳ نفر هستیم",
        "۳ تاییم",
        "۳ تایی هستیم",
        "۳ تا",
        "سه نفریم",
        "سه‌نفریم",
        "برای سه مسافر",
        "ما 3 هستیم",
    ),
)
def test_parses_colloquial_traveler_counts(text):
    assert _extract_travelers(text, accept_bare_answer=True) == 3


def test_jalali_conversion_round_trip():
    assert gregorian_to_jalali(REFERENCE) == (1405, 9, 2)
    assert jalali_to_gregorian(1405, 9, 4) == date(2026, 11, 25)
    assert "۴ آذر ۱۴۰۵" in format_persian_date(date(2026, 11, 25))


def test_parses_relative_persian_dates_and_relative_return():
    assert values("از پس فردا تا سه روز بعد") == [
        REFERENCE + timedelta(days=2),
        REFERENCE + timedelta(days=5),
    ]
    assert values("۵ روز دیگه تا ۸ روز دیگه") == [
        REFERENCE + timedelta(days=5),
        REFERENCE + timedelta(days=8),
    ]


@pytest.mark.parametrize("day", ["چهارشنبه", "چهار شنبه", "چهار‌شنبه", "چهار-شنبه"])
def test_parses_weekdays_with_spacing_used_in_chat(day):
    assert values(f"هتل برای {day}") == [date(2026, 11, 25)]


def test_parses_current_persian_month_day():
    assert values("برای ۷ این ماه") == [date(2026, 11, 28)]
    assert values("برای هفتم ماه جاری") == [date(2026, 11, 28)]


def test_parses_common_numeric_and_named_persian_formats():
    expected = [date(2026, 11, 25)]
    assert values("۱۴۰۵/۰۹/۰۴") == expected
    assert values("۴ آذر ۱۴۰۵") == expected
    assert values("04-09-1405") == expected
    assert values("25-11-2026") == expected
    assert values("چهارشنبه آینده") == expected


def test_chat_resolves_relative_dates_then_searches_inventory(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    response = client.post(
        f"/api/v1/chat/conversations/{started.json()['id']}/messages",
        headers=auth_headers,
        json={"text": "از تهران به کیش پس فردا تا سه روز بعد برای ۲ نفر"},
    )

    assert response.status_code == 200
    body = response.json()
    departure = date.today() + timedelta(days=2)
    returned = departure + timedelta(days=3)
    assert body["collected"]["departure_date"] == departure.isoformat()
    assert body["collected"]["return_date"] == returned.isoformat()
    assert format_persian_date(departure) in body["reply"]
    assert format_persian_date(returned) in body["reply"]
    assert departure.isoformat() not in body["reply"]
    assert returned.isoformat() not in body["reply"]
    assert body["flights"]


def test_chat_can_continue_with_hotel_details(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]
    departure = date.today() + timedelta(days=2)
    returned = departure + timedelta(days=3)
    searched = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": f"از تهران به کیش {departure} تا {returned} برای ۱ نفر"
        },
    )
    assert searched.status_code == 200
    assert searched.json()["hotels"]

    details = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "اطلاعات - هتل رو بهم بده"},
    )

    assert details.status_code == 200
    payload = details.json()
    assert payload["collected"]["service_type"] == "bundle"
    assert "اطلاعات هتل‌های پیشنهادی" in payload["reply"]
    assert "امکانات" in payload["reply"]
    assert "اتاق خالی" in payload["reply"]
    assert "قیمت آزمایشی" in payload["reply"]
    assert all(hotel["name"] in payload["reply"] for hotel in payload["hotels"])


def test_no_inventory_response_asks_varied_follow_up_questions(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    departure = date.today() + timedelta(days=7)
    returned = departure + timedelta(days=3)
    response = client.post(
        f"/api/v1/chat/conversations/{started.json()['id']}/messages",
        headers=auth_headers,
        json={
            "text": f"از کیش به تبریز {departure} تا {returned} برای ۲ نفر"
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["flights"] == []
    assert body["hotels"] == []
    assert "گزینه‌ای در داده‌های آزمایشی پیدا نشد" not in body["reply"]
    assert 3 <= body["reply"].count("؟") <= 4
    assert any(
        phrase in body["reply"]
        for phrase in ("دو روز", "اولین پرواز", "مسیرهای نزدیک", "بازه سفر")
    )


def test_user_can_replace_a_completed_departure_date(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]
    unavailable_departure = date.today() + timedelta(days=40)
    unavailable_return = unavailable_departure + timedelta(days=3)
    client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": (
                f"از تهران به کیش {unavailable_departure} تا "
                f"{unavailable_return} برای ۲ نفر"
            )
        },
    )

    replacement = date.today() + timedelta(days=2)
    changed = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": f"تاریخ رفت {replacement}"},
    )
    body = changed.json()

    assert changed.status_code == 200
    assert body["collected"]["departure_date"] == replacement.isoformat()
    assert body["collected"]["return_date"] == (
        replacement + timedelta(days=3)
    ).isoformat()
    assert body["flights"]


def test_destination_change_hides_previous_options_until_new_city_is_given(
    client, auth_headers
):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]
    departure = date.today() + timedelta(days=7)
    returned = departure + timedelta(days=3)
    searched = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": f"از تهران به کیش {departure} تا {returned} برای ۱ نفر"
        },
    )
    assert searched.json()["flights"]
    assert searched.json()["hotels"]

    changing = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "می خوام مقصدم رو تغییر بدم"},
    )
    body = changing.json()

    assert changing.status_code == 200
    assert body["missing_field"] == "destination"
    assert body["collected"]["destination"] is None
    assert body["flights"] == []
    assert body["hotels"] == []
    assert "مقصد جدیدتان کدام شهر است؟" in body["reply"]

    replaced = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "شیراز"},
    )
    replaced_body = replaced.json()

    assert replaced.status_code == 200
    assert replaced_body["missing_field"] is None
    assert replaced_body["collected"]["destination"] == "شیراز"
    assert replaced_body["flights"]
    assert replaced_body["hotels"]
    assert all(item["destination"] == "شیراز" for item in replaced_body["flights"])
    assert all(item["city"] == "شیراز" for item in replaced_body["hotels"])


def test_bare_persian_digit_answers_traveler_question(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]
    departure = date.today() + timedelta(days=5)
    returned = departure + timedelta(days=3)
    first = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": f"از تهران به کیش {departure} تا {returned}"},
    )
    assert first.json()["missing_field"] == "travelers"

    answered = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": "۱"},
    )
    body = answered.json()
    assert answered.status_code == 200
    assert body["missing_field"] is None
    assert body["collected"]["travelers"] == 1
    assert body["flights"]
