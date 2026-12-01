from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class FlightQuote:
    id: int
    origin: str
    destination: str
    departure_date: date
    departure_time: str
    airline: str
    flight_number: str
    aircraft_model: str
    price_irr: int
    capacity: int
    total_seats: int


@dataclass(frozen=True)
class HotelQuote:
    id: int
    city: str
    name: str
    stars: int
    price_per_night_irr: int
    max_guests: int
    amenities: str
    available: bool
    available_rooms: int


@dataclass(frozen=True)
class InventoryAdminMutation:
    flights: int
    hotels: int
    skipped_referenced: int = 0


@dataclass(frozen=True)
class PaymentResult:
    succeeded: bool
    provider_reference: str


@dataclass(frozen=True)
class OCRResult:
    first_name: str
    last_name: str
    document_type: str
    document_number: str
    birth_date: date
    simulated: bool = True


@dataclass(frozen=True)
class SpeechTranscript:
    text: str
    language: str
    provider: str


@dataclass(frozen=True)
class AgentContext:
    deterministic_reply: str
    missing_field: str | None
    origin: str | None
    destination: str | None
    departure_date: date | None
    return_date: date | None
    travelers: int | None
    flights: tuple["AgentFlightOption", ...]
    hotels: tuple["AgentHotelOption", ...]
    service_type: str | None = None


@dataclass(frozen=True)
class AgentFlightOption:
    id: int
    airline: str
    flight_number: str
    departure_date: date
    departure_time: str


@dataclass(frozen=True)
class AgentHotelOption:
    id: int
    name: str
    stars: int
    amenities: str


@dataclass(frozen=True)
class AgentMessageContext:
    text: str
    origin: str | None
    destination: str | None
    departure_date: date | None
    return_date: date | None
    travelers: int | None
    service_type: str | None = None
    missing_field: str | None = None


@dataclass(frozen=True)
class AgentIntent:
    name: str = "other"
    destination: str | None = None
    llm_attempted: bool = False
    llm_succeeded: bool = False


class InventoryPort(Protocol):
    def search_flights(
        self, *, origin: str, destination: str, departure_date: date, travelers: int, limit: int = 3
    ) -> list[FlightQuote]: ...

    def search_hotels(self, *, city: str, guests: int, limit: int = 3) -> list[HotelQuote]: ...

    def get_flight(self, flight_id: int) -> FlightQuote | None: ...

    def get_hotel(self, hotel_id: int) -> HotelQuote | None: ...


class InventoryAdminPort(Protocol):
    def create_demo_inventory(
        self,
        *,
        start_date: date,
        destinations: tuple[str, ...],
        flight_count: int,
        hotel_count: int,
    ) -> InventoryAdminMutation: ...

    def remove_demo_inventory(self) -> InventoryAdminMutation: ...

    def list_demo_inventory(self) -> tuple[list[FlightQuote], list[HotelQuote]]: ...


class PaymentPort(Protocol):
    def charge(self, *, booking_id: int, amount_irr: int, idempotency_key: str) -> PaymentResult: ...


class OCRPort(Protocol):
    def extract(self, *, document_type: str, file_bytes: bytes) -> OCRResult: ...


class SpeechToTextPort(Protocol):
    def transcribe(
        self, *, file_bytes: bytes, content_type: str, language: str
    ) -> SpeechTranscript: ...


class AgentPort(Protocol):
    def interpret_message(self, context: AgentMessageContext) -> AgentIntent: ...

    def compose_reply(self, context: AgentContext) -> str: ...
