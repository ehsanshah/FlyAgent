from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Booking, BookingPassenger, BookingStatus, Conversation, PaymentAttempt
from app.ports import FlightQuote, InventoryPort, PaymentPort
from app.schemas import BookingCreate
from app.services.flights import is_compatible_return
from app.services.passengers import resolve_booking_passengers
from app.services.persian_dates import PERSIAN_DIGITS


def _revalidate_flight(
    inventory: InventoryPort, flight_id: int, travelers: int, price: int | None, label: str,
) -> FlightQuote:
    flight = inventory.get_flight(flight_id)
    if not flight or flight.capacity < travelers:
        raise HTTPException(status_code=409, detail=f"ظرفیت {label} تغییر کرده است")
    if price is not None and flight.price_irr != price:
        raise HTTPException(status_code=409, detail=f"قیمت {label} تغییر کرده است")
    return flight


def _flight_snapshot(flight: FlightQuote) -> dict[str, str]:
    return {
        "airline": flight.airline,
        "flight_number": flight.flight_number,
        "origin": flight.origin,
        "destination": flight.destination,
        "departure_date": flight.departure_date.isoformat(),
        "departure_time": flight.departure_time,
    }


def create_booking(db: Session, user_id: int, payload: BookingCreate, inventory: InventoryPort) -> Booking:
    if not payload.flight_id and not payload.hotel_id:
        raise HTTPException(status_code=422, detail="حداقل یک پرواز یا هتل انتخاب کنید")
    if len(payload.passengers) != payload.travelers:
        raise HTTPException(status_code=422, detail="تعداد مسافران با اطلاعات واردشده یکسان نیست")

    conversation = None
    if payload.conversation_id is not None:
        conversation = db.scalar(select(Conversation).where(
            Conversation.id == payload.conversation_id, Conversation.user_id == user_id,
        ))
        if not conversation:
            raise HTTPException(status_code=404, detail="گفتگو پیدا نشد")
        if conversation.requires_return_flight and not payload.return_flight_id:
            raise HTTPException(status_code=422, detail="برای سفر رفت‌وبرگشت، پرواز برگشت را انتخاب کنید")
        if payload.return_flight_id and not conversation.requires_return_flight:
            raise HTTPException(status_code=422, detail="پرواز برگشت با درخواست فعلی سازگار نیست")

    passengers = resolve_booking_passengers(
        db, user_id=user_id, passengers=payload.passengers
    )
    document_ids = {
        (person.document_type, person.document_number.translate(PERSIAN_DIGITS).strip().casefold())
        for person in passengers
    }
    if len(document_ids) != len(passengers):
        raise HTTPException(status_code=422, detail="هر مسافر را فقط یک‌بار در رزرو وارد کنید")

    outbound_total = 0
    return_total = 0
    outbound = None
    itinerary: dict[str, dict[str, str]] = {}
    if payload.flight_id:
        outbound = _revalidate_flight(
            inventory, payload.flight_id, payload.travelers, payload.expected_flight_price_irr, "پرواز رفت",
        )
        if conversation and (outbound.origin, outbound.destination, outbound.departure_date) != (
            conversation.origin, conversation.destination, conversation.departure_date,
        ):
            raise HTTPException(status_code=422, detail="پرواز رفت با مسیر یا تاریخ گفتگو سازگار نیست")
        outbound_total = outbound.price_irr * payload.travelers
        itinerary["outbound"] = _flight_snapshot(outbound)
    if payload.return_flight_id:
        inbound = _revalidate_flight(
            inventory, payload.return_flight_id, payload.travelers,
            payload.expected_return_flight_price_irr, "پرواز برگشت",
        )
        if not outbound or not is_compatible_return(outbound, inbound):
            raise HTTPException(status_code=422, detail="پرواز برگشت باید در مسیر معکوس و پس از پرواز رفت باشد")
        if conversation and inbound.departure_date != conversation.return_date:
            raise HTTPException(status_code=422, detail="تاریخ پرواز برگشت با تاریخ گفتگو سازگار نیست")
        return_total = inbound.price_irr * payload.travelers
        itinerary["inbound"] = _flight_snapshot(inbound)

    nights = 0
    hotel_total = 0
    if payload.hotel_id:
        hotel = inventory.get_hotel(payload.hotel_id)
        if (
            not hotel
            or not hotel.available
            or hotel.available_rooms < 1
            or hotel.max_guests < payload.travelers
        ):
            raise HTTPException(status_code=409, detail="ظرفیت هتل تغییر کرده است")
        if (
            payload.expected_hotel_price_per_night_irr is not None
            and hotel.price_per_night_irr
            != payload.expected_hotel_price_per_night_irr
        ):
            raise HTTPException(status_code=409, detail="قیمت هتل تغییر کرده است")
        if not payload.check_in or not payload.check_out or payload.check_out <= payload.check_in:
            raise HTTPException(status_code=422, detail="تاریخ ورود و خروج هتل معتبر نیست")
        nights = (payload.check_out - payload.check_in).days
        hotel_total = hotel.price_per_night_irr * nights
        itinerary["hotel"] = {
            "name": hotel.name, "city": hotel.city,
            "check_in": payload.check_in.isoformat(), "check_out": payload.check_out.isoformat(),
        }

    booking = Booking(
        user_id=user_id,
        flight_id=payload.flight_id,
        return_flight_id=payload.return_flight_id,
        hotel_id=payload.hotel_id,
        travelers=payload.travelers,
        nights=nights,
        flight_total_irr=outbound_total + return_total,
        return_flight_total_irr=return_total,
        itinerary=itinerary,
        hotel_total_irr=hotel_total,
        total_irr=outbound_total + return_total + hotel_total,
    )
    db.add(booking)
    db.flush()
    for passenger in passengers:
        db.add(BookingPassenger(booking_id=booking.id, **passenger.model_dump()))
    db.commit()
    db.refresh(booking)
    return booking


def pay_booking(
    db: Session, booking: Booking, idempotency_key: str, payment_provider: PaymentPort
) -> Booking:
    existing = db.scalar(
        select(PaymentAttempt).where(
            PaymentAttempt.booking_id == booking.id,
            PaymentAttempt.idempotency_key == idempotency_key,
        )
    )
    if existing:
        return booking
    if booking.status not in {BookingStatus.DRAFT, BookingStatus.PENDING_PAYMENT, BookingStatus.PAYMENT_FAILED}:
        raise HTTPException(status_code=409, detail="این رزرو قابل پرداخت نیست")

    booking.status = BookingStatus.PENDING_PAYMENT
    result = payment_provider.charge(
        booking_id=booking.id,
        amount_irr=booking.total_irr,
        idempotency_key=idempotency_key,
    )
    tracking_code = result.provider_reference
    attempt = PaymentAttempt(
        booking_id=booking.id,
        idempotency_key=idempotency_key,
        succeeded=result.succeeded,
        tracking_code=tracking_code,
    )
    db.add(attempt)
    booking.status = BookingStatus.PAID if result.succeeded else BookingStatus.PAYMENT_FAILED
    booking.tracking_code = tracking_code if result.succeeded else None
    db.commit()
    db.refresh(booking)
    return booking
