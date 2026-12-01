from collections.abc import Generator

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def ensure_schema_compatibility() -> None:
    """Apply the small SQLite-compatible additions needed by the local demo."""
    inspector = inspect(engine)
    table_columns = {
        table: {column["name"] for column in inspector.get_columns(table)}
        for table in ("flights", "hotels", "conversations", "bookings")
        if inspector.has_table(table)
    }
    statements: list[str] = []
    flight_columns = table_columns.get("flights", set())
    if "aircraft_model" not in flight_columns:
        statements.append(
            "ALTER TABLE flights ADD COLUMN aircraft_model VARCHAR(64) NOT NULL DEFAULT 'نامشخص'"
        )
    if "total_seats" not in flight_columns:
        statements.append(
            "ALTER TABLE flights ADD COLUMN total_seats INTEGER NOT NULL DEFAULT 100"
        )
    if "is_demo_generated" not in flight_columns:
        statements.append(
            "ALTER TABLE flights ADD COLUMN is_demo_generated BOOLEAN NOT NULL DEFAULT 0"
        )
    hotel_columns = table_columns.get("hotels", set())
    if "available_rooms" not in hotel_columns:
        statements.append(
            "ALTER TABLE hotels ADD COLUMN available_rooms INTEGER NOT NULL DEFAULT 1"
        )
    if "is_demo_generated" not in hotel_columns:
        statements.append(
            "ALTER TABLE hotels ADD COLUMN is_demo_generated BOOLEAN NOT NULL DEFAULT 0"
        )
    conversation_columns = table_columns.get("conversations", set())
    if "service_type" not in conversation_columns:
        statements.append(
            "ALTER TABLE conversations ADD COLUMN service_type VARCHAR(16)"
        )
    if "one_way" not in conversation_columns:
        statements.append(
            "ALTER TABLE conversations ADD COLUMN one_way BOOLEAN NOT NULL DEFAULT 0"
        )
    if "hotel_nights" not in conversation_columns:
        statements.append("ALTER TABLE conversations ADD COLUMN hotel_nights INTEGER")
    if "round_trip" not in conversation_columns:
        statements.append("ALTER TABLE conversations ADD COLUMN round_trip BOOLEAN NOT NULL DEFAULT 0")
    booking_columns = table_columns.get("bookings", set())
    if "return_flight_id" not in booking_columns:
        statements.append("ALTER TABLE bookings ADD COLUMN return_flight_id INTEGER REFERENCES flights(id)")
    if "return_flight_total_irr" not in booking_columns:
        statements.append("ALTER TABLE bookings ADD COLUMN return_flight_total_irr INTEGER NOT NULL DEFAULT 0")
    if "itinerary" not in booking_columns:
        statements.append("ALTER TABLE bookings ADD COLUMN itinerary JSON")
    if statements:
        with engine.begin() as connection:
            for statement in statements:
                connection.exec_driver_sql(statement)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
