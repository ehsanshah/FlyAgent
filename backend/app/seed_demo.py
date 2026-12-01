"""Create the idempotent server-side demo inventory without exposing chat admin commands."""

from app.adapters.sqlite_inventory import SQLiteInventoryAdapter
from app.database import SessionLocal
from app.services.persian_dates import tehran_today


DEMO_DESTINATIONS = ("مشهد", "کیش", "تبریز", "کرمان", "اصفهان")


def main() -> None:
    with SessionLocal() as db:
        result = SQLiteInventoryAdapter(db).create_demo_inventory(
            start_date=tehran_today(),
            destinations=DEMO_DESTINATIONS,
            flight_count=100,
            hotel_count=100,
        )
        db.commit()
    print(f"Demo inventory ready: {result.flights} flights, {result.hotels} hotels.")


if __name__ == "__main__":
    main()
