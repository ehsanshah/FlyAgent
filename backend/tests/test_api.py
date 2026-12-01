from datetime import date, timedelta

import pytest
from sqlalchemy import func, inspect, select

from app.database import SessionLocal, engine
from app.models import Booking, BookingPassenger, Flight, Hotel, Message


def passenger_payload(suffix: str = "0") -> dict:
    return {
        "first_name": "کاربر",
        "last_name": f"آزمایشی {suffix}",
        "document_type": "national_id",
        "document_number": f"000000000{suffix}",
        "birth_date": "2000-01-01",
    }


def auth_for(client, phone: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/verify-otp",
        json={"phone": phone, "code": "123456"},
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


def seeded_selection() -> tuple[Flight, Hotel]:
    with SessionLocal() as db:
        flight = db.scalar(
            select(Flight).where(
                Flight.origin == "تهران", Flight.destination == "کیش"
            )
        )
        hotel = db.scalar(select(Hotel).where(Hotel.city == "کیش"))
        assert flight is not None
        assert hotel is not None
        db.expunge(flight)
        db.expunge(hotel)
        return flight, hotel


def test_test_otp_login(client):
    requested = client.post("/api/v1/auth/request-otp", json={"phone": "09120000000"})
    assert requested.status_code == 200
    assert requested.json()["test_code"] == "123456"
    denied = client.post("/api/v1/auth/verify-otp", json={"phone": "09120000000", "code": "000000"})
    assert denied.status_code == 401


def test_chat_collects_slots_and_returns_seeded_options(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]
    travel_date = date.today() + timedelta(days=7)
    return_date = travel_date + timedelta(days=3)
    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={"text": f"از تهران به کیش {travel_date} تا {return_date} برای 2 نفر"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["missing_field"] is None
    assert body["flights"]
    assert body["hotels"]


def test_flight_only_search_never_returns_hotels(client, auth_headers):
    conversation_id = client.post(
        "/api/v1/chat/conversations", headers=auth_headers
    ).json()["id"]
    departure = date.today() + timedelta(days=7)
    returned = departure + timedelta(days=3)

    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": f"فقط پرواز از تهران به کیش {departure} تا {returned} برای ۱ نفر"
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["missing_field"] is None
    assert body["collected"]["service_type"] == "flight"
    assert body["flights"]
    assert body["return_flights"]
    assert body["hotels"] == []


@pytest.mark.parametrize("confirmation", ["تایید هست", "مورد تأیید است.", "بله، تأییدش می‌کنم", "همین خوبه"])
def test_chat_confirmation_preserves_trip_results_and_does_not_create_booking(client, auth_headers, confirmation):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"
    departure = date.today() + timedelta(days=7)
    search = client.post(url, headers=auth_headers, json={
        "text": f"فقط رفت از تهران به کیش {departure} برای ۲ نفر",
    }).raise_for_status().json()
    assert search["flights"] and search["missing_field"] is None

    result = client.post(url, headers=auth_headers, json={
        "text": confirmation, "reference_flight_id": search["flights"][0]["id"],
    }).raise_for_status().json()

    assert result["confirm_selection"] and result["preserve_results"]
    assert result["collected"] == search["collected"]
    assert not result["flights"] and not result["limited"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Booking)) == 0
        assert db.scalar(select(Message.content).where(
            Message.conversation_id == chat["id"], Message.role == "user", Message.content == confirmation,
        )) == confirmation


def test_chat_confirmation_repeats_missing_field_without_restricting_user(client, auth_headers):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"
    initial = client.post(url, headers=auth_headers, json={"text": "فقط رفت از تهران به کیش"}).raise_for_status().json()
    assert initial["missing_field"] == "departure_date"
    for _ in range(3):
        result = client.post(url, headers=auth_headers, json={"text": "تایید هست"}).raise_for_status().json()
        assert result["missing_field"] == "departure_date"
        assert not result["confirm_selection"] and not result["limited"]


@pytest.mark.parametrize("message", ["تأیید هست؟", "تایید نیست", "تأیید هست ولی پرواز ارزون‌تر می‌خوام"])
def test_chat_confirmation_requires_an_explicit_affirmation(client, auth_headers, message):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"
    departure = date.today() + timedelta(days=7)
    initial = client.post(url, headers=auth_headers, json={
        "text": f"فقط رفت از تهران به کیش {departure} برای ۱ نفر",
    }).raise_for_status().json()
    assert initial["flights"]
    result = client.post(url, headers=auth_headers, json={"text": message}).raise_for_status().json()
    assert not result["confirm_selection"]


def test_hotel_only_search_never_returns_flights(client, auth_headers):
    conversation_id = client.post(
        "/api/v1/chat/conversations", headers=auth_headers
    ).json()["id"]
    check_in = date.today() + timedelta(days=7)
    check_out = check_in + timedelta(days=3)

    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": f"فقط هتل در کیش {check_in} تا {check_out} برای ۱ نفر"
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["missing_field"] is None
    assert body["collected"]["service_type"] == "hotel"
    assert body["collected"]["origin"] is None
    assert body["flights"] == []
    assert body["return_flights"] == []
    assert body["hotels"]


@pytest.mark.parametrize("with_hotel", [False, True])
def test_round_trip_selects_reverse_flight_and_pays_both_legs(client, auth_headers, with_hotel):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"
    service = "پرواز و هتل رفت‌وبرگشت" if with_hotel else "رفت و برگشت"
    departure = date.today() + timedelta(days=2)
    returned = departure + timedelta(days=3)
    options = client.post(url, headers=auth_headers, json={
        "text": f"{service} از تهران به کیش {departure} تا {returned} برای ۲ نفر",
    }).raise_for_status().json()
    assert options["collected"]["round_trip"] is True
    assert options["missing_field"] is None
    outbound, inbound = options["flights"][0], options["return_flights"][0]
    assert (outbound["origin"], outbound["destination"], outbound["departure_date"]) == ("تهران", "کیش", str(departure))
    assert (inbound["origin"], inbound["destination"], inbound["departure_date"]) == ("کیش", "تهران", str(returned))
    refined = client.post(url, headers=auth_headers, json={
        "text": "پرواز برگشت گرون‌تر", "reference_return_flight_id": inbound["id"],
    }).raise_for_status().json()
    assert refined["refined_service"] == "return_flight"
    assert not refined["flights"] and refined["return_flights"]
    assert all(option["price_irr"] > inbound["price_irr"] for option in refined["return_flights"])
    payload = {
        "conversation_id": chat["id"], "flight_id": outbound["id"],
        "expected_flight_price_irr": outbound["price_irr"], "travelers": 2,
        "passengers": [passenger_payload("1"), passenger_payload("2")],
    }
    if with_hotel:
        hotel = options["hotels"][0]
        payload.update(hotel_id=hotel["id"], expected_hotel_price_per_night_irr=hotel["price_per_night_irr"],
                       check_in=str(departure), check_out=str(returned))
    else:
        assert not options["hotels"]
    missing = client.post("/api/v1/bookings", headers=auth_headers, json=payload)
    assert missing.status_code == 422 and "پرواز برگشت" in missing.json()["detail"]
    payload.update(return_flight_id=inbound["id"], expected_return_flight_price_irr=inbound["price_irr"])

    other_user = auth_for(client, "09120000002")
    assert client.post("/api/v1/bookings", headers=other_user, json=payload).status_code == 404
    wrong_direction = {**payload, "return_flight_id": options["flights"][1]["id"],
                       "expected_return_flight_price_irr": options["flights"][1]["price_irr"]}
    assert client.post("/api/v1/bookings", headers=auth_headers, json=wrong_direction).status_code == 422
    changed = client.post("/api/v1/bookings", headers=auth_headers, json={
        **payload, "expected_return_flight_price_irr": inbound["price_irr"] + 1,
    })
    assert changed.status_code == 409 and "قیمت پرواز برگشت" in changed.json()["detail"]
    with SessionLocal() as db:
        flight = db.get(Flight, inbound["id"])
        flight.capacity = 1
        db.commit()
    low_capacity = client.post("/api/v1/bookings", headers=auth_headers, json=payload)
    assert low_capacity.status_code == 409 and "ظرفیت پرواز برگشت" in low_capacity.json()["detail"]
    with SessionLocal() as db:
        db.get(Flight, inbound["id"]).capacity = inbound["capacity"]
        db.commit()

    invoice = client.post("/api/v1/bookings", headers=auth_headers, json=payload).raise_for_status().json()
    assert invoice["return_flight_id"] == inbound["id"]
    assert invoice["outbound_flight_total_irr"] == 2 * outbound["price_irr"]
    assert invoice["return_flight_total_irr"] == 2 * inbound["price_irr"]
    assert invoice["total_irr"] == 2 * (outbound["price_irr"] + inbound["price_irr"]) + invoice["hotel_total_irr"]
    itinerary = invoice["itinerary"]
    assert itinerary["outbound"]["airline"] == outbound["airline"]
    assert itinerary["outbound"]["flight_number"] == outbound["flight_number"]
    assert itinerary["inbound"]["departure_time"] == inbound["departure_time"]
    assert itinerary["hotel"] == (
        {"name": hotel["name"], "city": hotel["city"], "check_in": str(departure), "check_out": str(returned)}
        if with_hotel else None
    )
    with SessionLocal() as db:
        db.get(Flight, outbound["id"]).airline = "نام تغییر یافته"
        if with_hotel:
            db.get(Hotel, hotel["id"]).name = "هتل با نام جدید"
        db.commit()
    stored_booking = client.get(f"/api/v1/bookings/{invoice['id']}", headers=auth_headers).raise_for_status().json()
    assert stored_booking["itinerary"] == itinerary
    pay_url = f"/api/v1/bookings/{invoice['id']}/pay"
    paid = client.post(pay_url, headers=auth_headers, json={"idempotency_key": "round-trip-demo"}).raise_for_status().json()
    retry = client.post(pay_url, headers=auth_headers, json={"idempotency_key": "round-trip-demo"}).raise_for_status().json()
    assert paid["status"] == "PAID" and paid["total_irr"] == invoice["total_irr"]
    assert paid["itinerary"] == itinerary
    assert paid["tracking_code"] == retry["tracking_code"]


def test_round_trip_same_day_filters_incompatible_return_times(client, auth_headers):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"
    departure = date.today() + timedelta(days=2)
    with SessionLocal() as db:
        too_early = Flight(origin="کیش", destination="تهران", departure_date=departure, departure_time="06:00",
                           airline="آزمایشی", flight_number="TEST-EARLY", price_irr=100, capacity=8)
        db.add(too_early)
        db.commit()
        early_id = too_early.id
    question = client.post(url, headers=auth_headers, json={
        "text": f"فقط رفت و برگشت از تهران به کیش {departure} برای یک نفر",
    }).raise_for_status().json()
    assert question["missing_field"] == "return_date"
    result = client.post(url, headers=auth_headers, json={"text": "همون روز"}).raise_for_status().json()
    assert result["collected"]["return_date"] == str(departure)
    assert result["flights"] and result["return_flights"]
    assert all(flight["flight_number"] != "TEST-EARLY" for flight in result["return_flights"])
    outbound, inbound = result["flights"][0], result["return_flights"][0]
    assert inbound["departure_time"] > outbound["departure_time"]
    payload = {
        "conversation_id": chat["id"], "flight_id": outbound["id"],
        "expected_flight_price_irr": outbound["price_irr"], "return_flight_id": early_id,
        "expected_return_flight_price_irr": 100, "travelers": 1, "passengers": [passenger_payload()],
    }
    rejected = client.post("/api/v1/bookings", headers=auth_headers, json=payload)
    assert rejected.status_code == 422 and "پس از پرواز رفت" in rejected.json()["detail"]
    payload.update(return_flight_id=inbound["id"], expected_return_flight_price_irr=inbound["price_irr"])
    invoice = client.post("/api/v1/bookings", headers=auth_headers, json=payload).raise_for_status().json()
    assert invoice["itinerary"]["outbound"]["departure_date"] == invoice["itinerary"]["inbound"]["departure_date"]
    assert invoice["outbound_flight_total_irr"] == outbound["price_irr"]
    assert invoice["return_flight_total_irr"] == inbound["price_irr"]
    assert invoice["total_irr"] == outbound["price_irr"] + inbound["price_irr"]
    paid = client.post(f"/api/v1/bookings/{invoice['id']}/pay", headers=auth_headers, json={
        "idempotency_key": "same-day-round-trip-demo",
    }).raise_for_status().json()
    assert paid["status"] == "PAID" and paid["total_irr"] == invoice["total_irr"]


def test_hotel_price_comparison_and_rejection_use_selected_option(client, auth_headers):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"

    def send(text, hotel_id=None):
        return client.post(url, headers=auth_headers, json={
            "text": text, "reference_hotel_id": hotel_id,
        }).raise_for_status().json()

    initial = send("فقط هتل در کیش پس‌فردا برای ۳ شب و ۲ نفر")
    cheap, expensive = initial["hotels"][0], initial["hotels"][-1]
    assert cheap["price_per_night_irr"] < expensive["price_per_night_irr"]
    before = initial["collected"]

    lower = send("ارزونتر می‌خوام", expensive["id"])
    assert lower["refined_service"] == "hotel"
    assert lower["collected"] == before and lower["flights"] == []
    assert lower["hotels"] and all(h["price_per_night_irr"] < expensive["price_per_night_irr"] for h in lower["hotels"])

    higher = send("هتل گرون‌تر", cheap["id"])
    assert higher["hotels"] and all(h["price_per_night_irr"] > cheap["price_per_night_irr"] for h in higher["hotels"])

    different = send("این هتل رو دوست ندارم", expensive["id"])
    assert different["hotels"] and all(h["id"] != expensive["id"] for h in different["hotels"])
    assert all(h["city"] == "کیش" for h in different["hotels"])

    unavailable = send("ارزان‌تر", cheap["id"])
    assert unavailable["preserve_results"] is True and unavailable["hotels"] == []
    assert "پیدا نشد" in unavailable["reply"]


def test_bundle_refines_only_named_service_and_clarifies_ambiguous_price_request(client, auth_headers):
    chat = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
    url = f"/api/v1/chat/conversations/{chat['id']}/messages"
    initial = client.post(url, headers=auth_headers, json={
        "text": "پرواز و هتل از تهران به کیش پس‌فردا تا سه روز بعد برای یک نفر",
    }).raise_for_status().json()
    assert initial["flights"] and initial["hotels"]

    ambiguous = client.post(url, headers=auth_headers, json={"text": "ارزان‌تر"}).raise_for_status().json()
    assert ambiguous["preserve_results"] and "پرواز یا هتل" in ambiguous["reply"]

    first = initial["flights"][0]
    refined = client.post(url, headers=auth_headers, json={
        "text": "پرواز گرانتر", "reference_flight_id": first["id"],
    }).raise_for_status().json()
    assert refined["collected"] == initial["collected"]
    assert refined["refined_service"] == "flight" and refined["hotels"] == []
    assert refined["flights"] and all(option["price_irr"] > first["price_irr"] for option in refined["flights"])


@pytest.mark.parametrize("night_answer", ["۳", "سه", "٣ شب", "سه تا", "سه تا شب", "۱۲ شب"])
def test_hotel_chat_keeps_hotel_service_and_separates_nights_from_guests(
    client, auth_headers, night_answer
):
    conversation = client.post("/api/v1/chat/conversations", headers=auth_headers).json()
    url = f"/api/v1/chat/conversations/{conversation['id']}/messages"
    check_in = date.today() + timedelta(days=2)

    def send(text):
        return client.post(url, headers=auth_headers, json={"text": text}).raise_for_status().json()

    assert send(f"فقط هتل در کیش از {check_in}")["missing_field"] == "stay_nights"
    for text in ("فعلا بر نمی گردم", "پرواز برگشت لازم ندارم", "نمی‌دونم"):
        body = send(text)
        assert body["collected"]["service_type"] == "hotel"
        assert body["collected"]["origin"] is None
        assert body["collected"]["one_way"] is False
        assert body["missing_field"] == "stay_nights"
        assert "چند شب" in body["reply"]
        assert "پرواز" not in body["reply"]
        assert body["flights"] == [] and not body["limited"]

    assert send("۰ شب")["missing_field"] == "stay_nights"
    duration = send(night_answer)
    expected_nights = 12 if night_answer == "۱۲ شب" else 3
    assert duration["missing_field"] == "travelers"
    assert duration["collected"]["travelers"] is None
    assert duration["collected"]["return_date"] == (check_in + timedelta(days=expected_nights)).isoformat()
    assert "تاریخ خروج" in duration["reply"]

    result = send("۲")
    assert result["missing_field"] is None
    assert result["collected"]["travelers"] == 2
    assert result["flights"] == [] and result["hotels"]


def test_hotel_nights_before_check_in_and_checkout_feed_invoice_and_payment(client, auth_headers):
    conversation = client.post("/api/v1/chat/conversations", headers=auth_headers).json()
    url = f"/api/v1/chat/conversations/{conversation['id']}/messages"
    requested = client.post(
        url, headers=auth_headers, json={"text": "هتل در کیش می‌خواهم، پرواز نمی‌خوام، سه شب برای دو نفر"}
    ).raise_for_status().json()
    assert requested["missing_field"] == "departure_date"
    assert requested["collected"]["service_type"] == "hotel"
    assert requested["collected"]["travelers"] == 2

    check_in = date.today() + timedelta(days=2)
    result = client.post(url, headers=auth_headers, json={"text": str(check_in)}).raise_for_status().json()
    assert result["missing_field"] is None and result["flights"] == []
    assert result["collected"]["return_date"] == (check_in + timedelta(days=3)).isoformat()
    hotel = result["hotels"][0]
    invoice = client.post("/api/v1/bookings", headers=auth_headers, json={
        "hotel_id": hotel["id"],
        "expected_hotel_price_per_night_irr": hotel["price_per_night_irr"],
        "travelers": result["collected"]["travelers"],
        "check_in": result["collected"]["departure_date"],
        "check_out": result["collected"]["return_date"],
        "passengers": [passenger_payload("1"), passenger_payload("2")],
    }).raise_for_status().json()
    assert invoice["nights"] == 3
    assert invoice["hotel_total_irr"] == hotel["price_per_night_irr"] * 3
    assert invoice["flight_total_irr"] == 0

    paid = client.post(f"/api/v1/bookings/{invoice['id']}/pay", headers=auth_headers, json={
        "idempotency_key": "hotel-nights-chat-payment",
    }).raise_for_status().json()
    assert paid["status"] == "PAID"


def test_switching_from_flight_to_hotel_does_not_reuse_flight_return_date(client, auth_headers):
    conversation = client.post("/api/v1/chat/conversations", headers=auth_headers).json()
    url = f"/api/v1/chat/conversations/{conversation['id']}/messages"
    start = date.today() + timedelta(days=7)
    end = start + timedelta(days=3)
    flight = client.post(url, headers=auth_headers, json={
        "text": f"فقط پرواز از تهران به کیش {start} تا {end} برای یک نفر"
    }).raise_for_status().json()
    assert flight["flights"]

    hotel = client.post(url, headers=auth_headers, json={"text": "فقط هتل در مشهد می‌خوام"}).raise_for_status().json()
    assert hotel["collected"]["destination"] == "مشهد"
    assert hotel["collected"]["origin"] is None
    assert hotel["collected"]["return_date"] is None
    assert hotel["missing_field"] == "stay_nights"
    assert hotel["flights"] == []


def test_missing_flight_date_has_explicit_empty_state(client, auth_headers):
    conversation_id = client.post(
        "/api/v1/chat/conversations", headers=auth_headers
    ).json()["id"]
    departure = date.today() + timedelta(days=120)
    returned = departure + timedelta(days=3)

    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=auth_headers,
        json={
            "text": f"فقط پرواز از تهران به کیش {departure} تا {returned} برای ۱ نفر"
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["flights"] == []
    assert body["hotels"] == []
    assert "پروازی" in body["reply"]
    assert "پیدا نشد" in body["reply"]


def test_chat_attachment_is_ephemeral_and_marked_simulated(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]
    unique_bytes = b"chat-attachment-bytes-must-not-be-stored"
    response = client.post(
        f"/api/v1/chat/conversations/{conversation_id}/attachments",
        headers=auth_headers,
        files={"file": ("travel.pdf", unique_bytes, "application/pdf")},
    )
    assert response.status_code == 200
    assert response.json()["simulated"] is True
    assert response.json()["stored"] is False
    with SessionLocal() as db:
        contents = db.scalars(select(Message.content)).all()
        assert all(unique_bytes.decode() not in content for content in contents)
        assert all("travel.pdf" not in content for content in contents)


def test_protected_route_requires_token(client):
    response = client.post("/api/v1/chat/conversations")
    assert response.status_code == 401


def test_development_cors_accepts_loopback_frontend(client):
    response = client.options(
        "/api/v1/auth/request-otp",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_create_and_list_saved_passenger(client, auth_headers):
    created = client.post(
        "/api/v1/passengers", headers=auth_headers, json=passenger_payload()
    )
    assert created.status_code == 201
    body = created.json()
    assert body["first_name"] == "کاربر"
    assert body["document_number_masked"].endswith("0000")
    assert "document_number" not in body

    listed = client.get("/api/v1/passengers", headers=auth_headers)
    assert listed.status_code == 200
    assert listed.json() == [body]


def test_user_cannot_view_or_select_another_users_passenger(client, auth_headers):
    created = client.post(
        "/api/v1/passengers", headers=auth_headers, json=passenger_payload()
    )
    passenger_id = created.json()["id"]
    other_headers = auth_for(client, "09121111111")

    assert client.get(
        f"/api/v1/passengers/{passenger_id}", headers=other_headers
    ).status_code == 404
    assert client.get("/api/v1/passengers", headers=other_headers).json() == []

    flight, _ = seeded_selection()
    attempted_booking = client.post(
        "/api/v1/bookings",
        headers=other_headers,
        json={
            "flight_id": flight.id,
            "expected_flight_price_irr": flight.price_irr,
            "travelers": 1,
            "passengers": [{"saved_passenger_id": passenger_id}],
        },
    )
    assert attempted_booking.status_code == 404


def test_booking_passenger_count_must_match_travelers(client, auth_headers):
    flight, _ = seeded_selection()
    response = client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={
            "flight_id": flight.id,
            "expected_flight_price_irr": flight.price_irr,
            "travelers": 2,
            "passengers": [passenger_payload()],
        },
    )
    assert response.status_code == 422
    assert "تعداد مسافران" in response.json()["detail"]


def test_booking_is_rejected_when_capacity_changes(client, auth_headers):
    flight, _ = seeded_selection()
    with SessionLocal() as db:
        stored = db.get(Flight, flight.id)
        assert stored is not None
        stored.capacity = 1
        db.commit()

    response = client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={
            "flight_id": flight.id,
            "expected_flight_price_irr": flight.price_irr,
            "travelers": 2,
            "passengers": [passenger_payload("1"), passenger_payload("2")],
        },
    )
    assert response.status_code == 409
    assert "ظرفیت" in response.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Booking.id))) == 0


def test_same_document_cannot_be_booked_twice_through_saved_and_manual_entry(client, auth_headers):
    flight, _ = seeded_selection()
    saved = client.post("/api/v1/passengers", headers=auth_headers, json=passenger_payload("1")).raise_for_status().json()
    mixed = {**passenger_payload("1"), "document_number": "۰۰۰۰۰۰۰۰۰۱"}
    rejected = client.post("/api/v1/bookings", headers=auth_headers, json={
        "flight_id": flight.id, "travelers": 2,
        "expected_flight_price_irr": flight.price_irr,
        "passengers": [{"saved_passenger_id": saved["id"]}, mixed],
    })
    assert rejected.status_code == 422
    assert "فقط یک‌بار" in rejected.json()["detail"]


def test_booking_is_rejected_when_selected_price_changes(client, auth_headers):
    flight, _ = seeded_selection()
    response = client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={
            "flight_id": flight.id,
            "expected_flight_price_irr": flight.price_irr - 1,
            "travelers": 1,
            "passengers": [passenger_payload()],
        },
    )
    assert response.status_code == 409
    assert "قیمت" in response.json()["detail"]


def test_flight_only_booking_creates_draft(client, auth_headers):
    flight, _ = seeded_selection()
    response = client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={
            "flight_id": flight.id,
            "expected_flight_price_irr": flight.price_irr,
            "travelers": 1,
            "passengers": [passenger_payload()],
        },
    )

    assert response.status_code == 200
    invoice = response.json()
    assert invoice["status"] == "DRAFT"
    assert invoice["flight_total_irr"] == flight.price_irr
    assert invoice["hotel_total_irr"] == 0
    assert invoice["nights"] == 0


def test_hotel_only_booking_creates_draft(client, auth_headers):
    flight, hotel = seeded_selection()
    check_out = flight.departure_date + timedelta(days=3)
    response = client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={
            "hotel_id": hotel.id,
            "expected_hotel_price_per_night_irr": hotel.price_per_night_irr,
            "travelers": 1,
            "check_in": str(flight.departure_date),
            "check_out": str(check_out),
            "passengers": [passenger_payload()],
        },
    )

    assert response.status_code == 200
    invoice = response.json()
    assert invoice["status"] == "DRAFT"
    assert invoice["flight_total_irr"] == 0
    assert invoice["hotel_total_irr"] == hotel.price_per_night_irr * 3
    assert invoice["nights"] == 3


def test_ocr_response_is_simulated_and_document_image_is_not_stored(client, auth_headers):
    def table_counts() -> dict[str, int]:
        with engine.connect() as connection:
            return {
                table: connection.exec_driver_sql(
                    f'SELECT COUNT(*) FROM "{table}"'
                ).scalar_one()
                for table in inspect(engine).get_table_names()
            }

    before = table_counts()
    response = client.post(
        "/api/v1/ocr/extract",
        headers=auth_headers,
        data={"document_type": "national_id"},
        files={"file": ("identity.jpg", b"temporary-image-bytes", "image/jpeg")},
    )
    assert response.status_code == 200
    assert response.json()["simulated"] is True
    assert "آزمایشی" in response.json()["warning"]
    assert table_counts() == before
    assert all(
        "image" not in column["name"] and "file" not in column["name"]
        for table in inspect(engine).get_table_names()
        for column in inspect(engine).get_columns(table)
    )


def test_saved_passenger_selection_creates_draft_invoice(client, auth_headers):
    saved = client.post(
        "/api/v1/passengers", headers=auth_headers, json=passenger_payload()
    )
    flight, hotel = seeded_selection()
    check_out = flight.departure_date + timedelta(days=3)

    created = client.post(
        "/api/v1/bookings",
        headers=auth_headers,
        json={
            "flight_id": flight.id,
            "hotel_id": hotel.id,
            "expected_flight_price_irr": flight.price_irr,
            "expected_hotel_price_per_night_irr": hotel.price_per_night_irr,
            "travelers": 1,
            "check_in": str(flight.departure_date),
            "check_out": str(check_out),
            "passengers": [{"saved_passenger_id": saved.json()["id"]}],
        },
    )
    assert created.status_code == 200
    invoice = created.json()
    assert invoice["status"] == "DRAFT"
    assert invoice["travelers"] == 1
    assert invoice["flight_total_irr"] == flight.price_irr
    assert invoice["hotel_total_irr"] == hotel.price_per_night_irr * 3
    assert invoice["total_irr"] == (
        flight.price_irr + hotel.price_per_night_irr * 3
    )
    with SessionLocal() as db:
        passengers = db.scalars(
            select(BookingPassenger).where(
                BookingPassenger.booking_id == invoice["id"]
            )
        ).all()
        assert len(passengers) == invoice["travelers"]


def test_booking_payment_is_idempotent(client, auth_headers):
    flight, hotel = seeded_selection()

    payload = {
        "flight_id": flight.id,
        "hotel_id": hotel.id,
        "expected_flight_price_irr": flight.price_irr,
        "expected_hotel_price_per_night_irr": hotel.price_per_night_irr,
        "travelers": 1,
        "check_in": str(flight.departure_date),
        "check_out": str(flight.departure_date + timedelta(days=3)),
        "passengers": [
            {
                "first_name": "کاربر",
                "last_name": "آزمایشی",
                "document_type": "national_id",
                "document_number": "0000000000",
                "birth_date": "2000-01-01",
            }
        ],
    }
    created = client.post("/api/v1/bookings", headers=auth_headers, json=payload)
    assert created.status_code == 200
    booking_id = created.json()["id"]
    first = client.post(
        f"/api/v1/bookings/{booking_id}/pay",
        headers=auth_headers,
        json={"idempotency_key": "same-payment-key"},
    )
    second = client.post(
        f"/api/v1/bookings/{booking_id}/pay",
        headers=auth_headers,
        json={"idempotency_key": "same-payment-key"},
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["tracking_code"] == second.json()["tracking_code"]
    assert second.json()["status"] == "PAID"
