from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import SavedPassenger
from app.repositories.passengers import PassengerRepository
from app.schemas import PassengerIn, SavedPassengerOut, SavedPassengerSelection


def _document(saved: SavedPassenger) -> tuple[str, str]:
    if saved.passport_number:
        return "passport", saved.passport_number
    return "national_id", saved.national_id or ""


def _mask_document(value: str) -> str:
    if len(value) <= 4:
        return "•" * len(value)
    return f"{'•' * (len(value) - 4)}{value[-4:]}"


def to_saved_passenger_out(saved: SavedPassenger) -> SavedPassengerOut:
    document_type, document_number = _document(saved)
    return SavedPassengerOut(
        id=saved.id,
        first_name=saved.first_name,
        last_name=saved.last_name,
        document_type=document_type,
        document_number_masked=_mask_document(document_number),
        birth_date=saved.birth_date,
    )


def create_saved_passenger(
    db: Session, *, user_id: int, passenger: PassengerIn
) -> SavedPassengerOut:
    saved = PassengerRepository(db).create(user_id=user_id, passenger=passenger)
    return to_saved_passenger_out(saved)


def list_saved_passengers(db: Session, *, user_id: int) -> list[SavedPassengerOut]:
    return [
        to_saved_passenger_out(saved)
        for saved in PassengerRepository(db).list_for_user(user_id)
    ]


def get_saved_passenger(
    db: Session, *, user_id: int, passenger_id: int
) -> SavedPassengerOut:
    saved = PassengerRepository(db).get_for_user(
        passenger_id=passenger_id, user_id=user_id
    )
    if not saved:
        raise HTTPException(status_code=404, detail="مسافر ذخیره‌شده پیدا نشد")
    return to_saved_passenger_out(saved)


def resolve_booking_passengers(
    db: Session,
    *,
    user_id: int,
    passengers: list[PassengerIn | SavedPassengerSelection],
) -> list[PassengerIn]:
    repository = PassengerRepository(db)
    resolved: list[PassengerIn] = []
    for passenger in passengers:
        if isinstance(passenger, PassengerIn):
            resolved.append(passenger)
            continue
        saved = repository.get_for_user(
            passenger_id=passenger.saved_passenger_id, user_id=user_id
        )
        if not saved:
            raise HTTPException(status_code=404, detail="مسافر ذخیره‌شده پیدا نشد")
        document_type, document_number = _document(saved)
        resolved.append(
            PassengerIn(
                first_name=saved.first_name,
                last_name=saved.last_name,
                document_type=document_type,
                document_number=document_number,
                birth_date=saved.birth_date,
            )
        )
    return resolved
