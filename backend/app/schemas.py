from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class OTPRequest(BaseModel):
    phone: str = Field(min_length=10, max_length=20)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        normalized = "".join(ch for ch in value if ch.isdigit() or ch == "+")
        if len(normalized.replace("+", "")) < 10:
            raise ValueError("شماره موبایل معتبر نیست")
        return normalized


class OTPVerify(OTPRequest):
    code: str = Field(min_length=6, max_length=6)


class TokenResponse(BaseModel):
    token: str
    user_id: int


class FlightOut(BaseModel):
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
    model_config = {"from_attributes": True}


class HotelOut(BaseModel):
    id: int
    city: str
    name: str
    stars: int
    price_per_night_irr: int
    max_guests: int
    amenities: str
    available_rooms: int
    model_config = {"from_attributes": True}


class PassengerIn(BaseModel):
    first_name: str = Field(min_length=2, max_length=80)
    last_name: str = Field(min_length=2, max_length=80)
    document_type: str = Field(pattern="^(national_id|passport)$")
    document_number: str = Field(min_length=5, max_length=32)
    birth_date: date


class PassengerOut(PassengerIn):
    id: int
    model_config = {"from_attributes": True}


class SavedPassengerOut(BaseModel):
    id: int
    first_name: str
    last_name: str
    document_type: str
    document_number_masked: str
    birth_date: date


class SavedPassengerSelection(BaseModel):
    saved_passenger_id: int = Field(gt=0)


class OCRResultOut(PassengerIn):
    simulated: bool
    warning: str


class SpeechTranscriptOut(BaseModel):
    text: str
    language: str
    provider: str
    stored: bool = False


class ConversationOut(BaseModel):
    id: int
    reply: str
    speech_provider: str = "faster_whisper"


class ChatMessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    reference_flight_id: int | None = Field(default=None, gt=0)
    reference_return_flight_id: int | None = Field(default=None, gt=0)
    reference_hotel_id: int | None = Field(default=None, gt=0)


class ChatReply(BaseModel):
    reply: str
    missing_field: str | None = None
    collected: dict
    flights: list[FlightOut] = []
    return_flights: list[FlightOut] = []
    hotels: list[HotelOut] = []
    inventory_admin: bool = False
    limited: bool = False
    retry_after_seconds: int | None = None
    refined_service: Literal["flight", "return_flight", "hotel"] | None = None
    preserve_results: bool = False
    confirm_selection: bool = False


class ChatAttachmentOut(BaseModel):
    reply: str
    simulated: bool = True
    stored: bool = False
    limited: bool = False
    retry_after_seconds: int | None = None


class BookingCreate(BaseModel):
    conversation_id: int | None = Field(default=None, gt=0)
    flight_id: int | None = None
    return_flight_id: int | None = Field(default=None, gt=0)
    hotel_id: int | None = None
    expected_flight_price_irr: int | None = Field(default=None, ge=0)
    expected_return_flight_price_irr: int | None = Field(default=None, ge=0)
    expected_hotel_price_per_night_irr: int | None = Field(default=None, ge=0)
    travelers: int = Field(ge=1, le=6)
    check_in: date | None = None
    check_out: date | None = None
    passengers: list[PassengerIn | SavedPassengerSelection]

    @model_validator(mode="after")
    def require_selected_prices(self) -> "BookingCreate":
        if self.flight_id is not None and self.expected_flight_price_irr is None:
            raise ValueError("قیمت انتخاب‌شده پرواز الزامی است")
        if self.return_flight_id is not None:
            if self.flight_id is None or self.flight_id == self.return_flight_id:
                raise ValueError("پرواز رفت و برگشت را جداگانه انتخاب کنید")
            if self.expected_return_flight_price_irr is None:
                raise ValueError("قیمت انتخاب‌شده پرواز برگشت الزامی است")
        if (
            self.hotel_id is not None
            and self.expected_hotel_price_per_night_irr is None
        ):
            raise ValueError("قیمت انتخاب‌شده هتل الزامی است")
        return self


class BookedFlight(BaseModel):
    airline: str
    flight_number: str
    origin: str
    destination: str
    departure_date: date
    departure_time: str


class BookedHotel(BaseModel):
    name: str
    city: str
    check_in: date
    check_out: date


class BookingItinerary(BaseModel):
    outbound: BookedFlight | None = None
    inbound: BookedFlight | None = None
    hotel: BookedHotel | None = None


class BookingOut(BaseModel):
    id: int
    status: str
    travelers: int
    nights: int
    flight_total_irr: int
    return_flight_id: int | None = None
    outbound_flight_total_irr: int
    return_flight_total_irr: int
    hotel_total_irr: int
    total_irr: int
    tracking_code: str | None = None
    itinerary: BookingItinerary | None = None
    model_config = {"from_attributes": True}


class PaymentIn(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=96)
