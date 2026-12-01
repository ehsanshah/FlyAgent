from datetime import date, timedelta

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Flight, Hotel


DESTINATIONS = {"مشهد", "کیش", "تبریز", "کرمان", "اصفهان"}


def send_command(client, headers, conversation_id: int, command: str):
    return client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"text": command},
    )


def test_make_list_and_remove_demo_inventory_from_chat(client, auth_headers):
    started = client.post("/api/v1/chat/conversations", headers=auth_headers)
    conversation_id = started.json()["id"]

    made = send_command(client, auth_headers, conversation_id, "  MAKE   DATA ")
    assert made.status_code == 200
    assert made.json()["inventory_admin"] is True
    assert "100 پرواز" in made.json()["reply"]
    assert "100 هتل" in made.json()["reply"]
    assert "رفت‌وبرگشت همان‌روز" in made.json()["reply"]

    with SessionLocal() as db:
        flights = db.scalars(
            select(Flight).where(Flight.is_demo_generated.is_(True))
        ).all()
        hotels = db.scalars(
            select(Hotel).where(Hotel.is_demo_generated.is_(True))
        ).all()
        assert len(flights) == len(hotels) == 100
        outbound = {
            flight.flight_number.removeprefix("DM-O-"): flight
            for flight in flights
            if flight.flight_number.startswith("DM-O-")
        }
        returned = {
            flight.flight_number.removeprefix("DM-R-"): flight
            for flight in flights
            if flight.flight_number.startswith("DM-R-")
        }
        assert len(outbound) == len(returned) == 50
        assert outbound.keys() == returned.keys()
        assert {flight.destination for flight in outbound.values()} == DESTINATIONS
        assert {flight.origin for flight in returned.values()} == DESTINATIONS
        for key, going in outbound.items():
            coming_back = returned[key]
            assert coming_back.origin == going.destination
            assert coming_back.destination == going.origin == "تهران"
            assert coming_back.departure_date == going.departure_date
            assert coming_back.aircraft_model != going.aircraft_model
        assert {hotel.city for hotel in hotels} == DESTINATIONS
        assert min(flight.departure_date for flight in flights) == date.today()
        assert max(flight.departure_date for flight in flights) == date.today() + timedelta(days=15)
        assert all(0 < flight.capacity <= flight.total_seats for flight in flights)
        assert len({flight.aircraft_model for flight in flights}) == 10
        assert len({flight.capacity for flight in flights}) > 20
        assert all(hotel.available_rooms > 0 for hotel in hotels)
        assert {
            city: sum(item.city == city for item in hotels)
            for city in DESTINATIONS
        } == {city: 20 for city in DESTINATIONS}
        assert {"ماهان", "قشم‌ایر", "کیش‌ایر"}.issubset(
            {flight.airline for flight in flights}
        )

    repeated = send_command(client, auth_headers, conversation_id, "make data")
    assert repeated.status_code == 200
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count(Flight.id)).where(Flight.is_demo_generated.is_(True))
        ) == 100
        assert db.scalar(
            select(func.count(Hotel.id)).where(Hotel.is_demo_generated.is_(True))
        ) == 100

    listed = send_command(client, auth_headers, conversation_id, "list data")
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["inventory_admin"] is True
    assert len(payload["flights"]) == 100
    assert len(payload["hotels"]) == 100
    assert all(flight["capacity"] > 0 for flight in payload["flights"])
    assert all(flight["aircraft_model"] for flight in payload["flights"])
    assert all(
        flight["capacity"] <= flight["total_seats"]
        for flight in payload["flights"]
    )
    assert all(hotel["available_rooms"] > 0 for hotel in payload["hotels"])

    removed = send_command(client, auth_headers, conversation_id, "remove data")
    assert removed.status_code == 200
    assert "100 پرواز" in removed.json()["reply"]
    assert "100 هتل" in removed.json()["reply"]
    with SessionLocal() as db:
        assert db.scalar(
            select(func.count(Flight.id)).where(Flight.is_demo_generated.is_(True))
        ) == 0
        assert db.scalar(
            select(func.count(Hotel.id)).where(Hotel.is_demo_generated.is_(True))
        ) == 0
        assert db.scalar(select(func.count(Flight.id))) > 0
        assert db.scalar(select(func.count(Hotel.id))) > 0
