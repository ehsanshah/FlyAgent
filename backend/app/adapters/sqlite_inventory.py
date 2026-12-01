from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.demo_catalog import HOTELS_BY_CITY, IRANIAN_AIRLINES
from app.models import Booking, Flight, Hotel
from app.ports import (
    FlightQuote,
    HotelQuote,
    InventoryAdminMutation,
)


AIRCRAFT = (
    ("ایرباس A320", 180),
    ("ایرباس A321", 220),
    ("ایرباس A300-600", 266),
    ("بوئینگ 737-300", 149),
    ("بوئینگ 737-800", 189),
    ("فوکر 100", 109),
    ("مک‌دانل داگلاس MD-82", 172),
    ("ATR 72-600", 74),
    ("BAe 146", 112),
    ("امبرائر 145", 50),
)


def _flight_quote(row: Flight) -> FlightQuote:
    return FlightQuote(
        id=row.id,
        origin=row.origin,
        destination=row.destination,
        departure_date=row.departure_date,
        departure_time=row.departure_time,
        airline=row.airline,
        flight_number=row.flight_number,
        aircraft_model=row.aircraft_model,
        price_irr=row.price_irr,
        capacity=row.capacity,
        total_seats=row.total_seats,
    )


def _hotel_quote(row: Hotel) -> HotelQuote:
    return HotelQuote(
        id=row.id,
        city=row.city,
        name=row.name,
        stars=row.stars,
        price_per_night_irr=row.price_per_night_irr,
        max_guests=row.max_guests,
        amenities=row.amenities,
        available=row.available,
        available_rooms=row.available_rooms,
    )


class SQLiteInventoryAdapter:
    """Seeded mock inventory implementing the replaceable inventory contract."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def search_flights(
        self, *, origin: str, destination: str, departure_date: date, travelers: int, limit: int = 3
    ) -> list[FlightQuote]:
        rows = self.db.scalars(
            select(Flight)
            .where(
                Flight.origin == origin,
                Flight.destination == destination,
                Flight.departure_date == departure_date,
                Flight.capacity >= travelers,
            )
            .order_by(Flight.price_irr)
            .limit(limit)
        ).all()
        return [_flight_quote(row) for row in rows]

    def search_hotels(self, *, city: str, guests: int, limit: int = 3) -> list[HotelQuote]:
        rows = self.db.scalars(
            select(Hotel)
            .where(
                Hotel.city == city,
                Hotel.available.is_(True),
                Hotel.available_rooms > 0,
                Hotel.max_guests >= guests,
            )
            .order_by(Hotel.price_per_night_irr)
            .limit(limit)
        ).all()
        return [_hotel_quote(row) for row in rows]

    def get_flight(self, flight_id: int) -> FlightQuote | None:
        row = self.db.get(Flight, flight_id)
        return _flight_quote(row) if row else None

    def get_hotel(self, hotel_id: int) -> HotelQuote | None:
        row = self.db.get(Hotel, hotel_id)
        return _hotel_quote(row) if row else None

    def create_demo_inventory(
        self,
        *,
        start_date: date,
        destinations: tuple[str, ...],
        flight_count: int,
        hotel_count: int,
    ) -> InventoryAdminMutation:
        existing_numbers = set(
            self.db.scalars(
                select(Flight.flight_number).where(Flight.is_demo_generated.is_(True))
            ).all()
        )
        for index in range(flight_count):
            pair_index = index // 2
            is_return = index % 2 == 1
            sequence = pair_index + 1
            direction = "R" if is_return else "O"
            flight_number = f"DM-{direction}-{sequence:04d}"
            if flight_number in existing_numbers:
                continue
            destination_city = destinations[pair_index % len(destinations)]
            airline = IRANIAN_AIRLINES[pair_index % len(IRANIAN_AIRLINES)]
            outbound_offset = pair_index % 16
            aircraft_index = (pair_index * 2 + (3 if is_return else 0)) % len(AIRCRAFT)
            aircraft_model, total_seats = AIRCRAFT[aircraft_index]
            available_seats = 8 + (pair_index * 17 + index * 5) % (total_seats - 7)
            self.db.add(
                Flight(
                    origin=destination_city if is_return else "تهران",
                    destination="تهران" if is_return else destination_city,
                    departure_date=start_date
                    + timedelta(days=outbound_offset),
                    departure_time=f"{6 + (index * 3) % 17:02d}:{(index * 10) % 60:02d}",
                    airline=airline,
                    flight_number=flight_number,
                    aircraft_model=aircraft_model,
                    price_irr=25_000_000 + (index % 20) * 1_750_000,
                    capacity=available_seats,
                    total_seats=total_seats,
                    is_demo_generated=True,
                )
            )

        existing_hotels = set(
            self.db.scalars(
                select(Hotel.name).where(Hotel.is_demo_generated.is_(True))
            ).all()
        )
        catalog = [
            (city, name)
            for city in destinations
            for name in HOTELS_BY_CITY.get(city, ())
        ]
        for index in range(hotel_count):
            if index < len(catalog):
                city, name = catalog[index]
            else:
                city = destinations[index % len(destinations)]
                name = f"هتل آزمایشی {city} {index + 1}"
            if name in existing_hotels:
                continue
            self.db.add(
                Hotel(
                    city=city,
                    name=name,
                    stars=2 + index % 4,
                    price_per_night_irr=18_000_000 + (index % 25) * 2_200_000,
                    max_guests=2 + index % 5,
                    amenities="صبحانه، اینترنت، پذیرش ۲۴ ساعته",
                    available=True,
                    available_rooms=5 + (index * 3) % 36,
                    is_demo_generated=True,
                )
            )
        self.db.flush()
        flights, hotels = self.list_demo_inventory()
        return InventoryAdminMutation(flights=len(flights), hotels=len(hotels))

    def remove_demo_inventory(self) -> InventoryAdminMutation:
        referenced_flight_ids = set(
            self.db.scalars(
                select(Booking.flight_id).where(Booking.flight_id.is_not(None))
            ).all()
        )
        referenced_flight_ids.update(
            self.db.scalars(select(Booking.return_flight_id).where(Booking.return_flight_id.is_not(None))).all()
        )
        referenced_hotel_ids = set(
            self.db.scalars(
                select(Booking.hotel_id).where(Booking.hotel_id.is_not(None))
            ).all()
        )
        flights = self.db.scalars(
            select(Flight).where(Flight.is_demo_generated.is_(True))
        ).all()
        hotels = self.db.scalars(
            select(Hotel).where(Hotel.is_demo_generated.is_(True))
        ).all()
        removed_flights = 0
        removed_hotels = 0
        skipped = 0
        for flight in flights:
            if flight.id in referenced_flight_ids:
                skipped += 1
            else:
                self.db.delete(flight)
                removed_flights += 1
        for hotel in hotels:
            if hotel.id in referenced_hotel_ids:
                skipped += 1
            else:
                self.db.delete(hotel)
                removed_hotels += 1
        self.db.flush()
        return InventoryAdminMutation(
            flights=removed_flights,
            hotels=removed_hotels,
            skipped_referenced=skipped,
        )

    def list_demo_inventory(self) -> tuple[list[FlightQuote], list[HotelQuote]]:
        flight_rows = self.db.scalars(
            select(Flight)
            .where(Flight.is_demo_generated.is_(True))
            .order_by(Flight.departure_date, Flight.destination, Flight.departure_time)
        ).all()
        hotel_rows = self.db.scalars(
            select(Hotel)
            .where(Hotel.is_demo_generated.is_(True))
            .order_by(Hotel.city, Hotel.name)
        ).all()
        return (
            [_flight_quote(row) for row in flight_rows],
            [_hotel_quote(row) for row in hotel_rows],
        )
