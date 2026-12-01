from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Flight, Hotel


def seed_inventory(db: Session) -> None:
    flight_templates = (
        ("تهران", "کیش", "08:30", "ماهان", "W5-1001", 48_000_000, 6),
        ("تهران", "کیش", "13:15", "کیش ایر", "Y9-2022", 44_500_000, 4),
        ("مشهد", "کیش", "10:00", "وارش", "VR-3033", 52_000_000, 5),
        ("تهران", "شیراز", "09:45", "آسمان", "EP-4044", 31_000_000, 8),
        ("کیش", "تهران", "17:30", "کیش ایر", "Y9-2203", 41_500_000, 5),
        ("کیش", "تهران", "21:00", "ماهان", "W5-1002", 46_000_000, 7),
        ("کیش", "مشهد", "18:10", "وارش", "VR-3034", 49_500_000, 4),
        ("شیراز", "تهران", "18:45", "آسمان", "EP-4045", 29_500_000, 7),
    )
    for day_offset in range(1, 31):
        departure_date = date.today() + timedelta(days=day_offset)
        for origin, destination, time, airline, number, price, capacity in flight_templates:
            dated_number = f"{number}-{departure_date:%m%d}"
            exists = db.scalar(
                select(func.count(Flight.id)).where(
                    Flight.origin == origin,
                    Flight.destination == destination,
                    Flight.departure_date == departure_date,
                    Flight.flight_number == dated_number,
                )
            )
            if not exists:
                db.add(
                    Flight(
                        origin=origin,
                        destination=destination,
                        departure_date=departure_date,
                        departure_time=time,
                        airline=airline,
                        flight_number=dated_number,
                        price_irr=price,
                        capacity=capacity,
                    )
                )

    hotel_templates = (
        ("کیش", "هتل شایان", 5, 95_000_000, 4, "صبحانه، استخر، ترانسفر"),
        ("کیش", "هتل فلامینگو", 4, 62_000_000, 6, "صبحانه، اینترنت"),
        ("شیراز", "هتل زندیه", 5, 88_000_000, 4, "صبحانه، استخر"),
    )
    for city, name, stars, price, guests, amenities in hotel_templates:
        exists = db.scalar(
            select(func.count(Hotel.id)).where(Hotel.city == city, Hotel.name == name)
        )
        if not exists:
            db.add(
                Hotel(
                    city=city,
                    name=name,
                    stars=stars,
                    price_per_night_irr=price,
                    max_guests=guests,
                    amenities=amenities,
                )
            )
    db.commit()
