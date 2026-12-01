from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SavedPassenger
from app.schemas import PassengerIn


class PassengerRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, *, user_id: int, passenger: PassengerIn) -> SavedPassenger:
        values = passenger.model_dump()
        document_type = values.pop("document_type")
        document_number = values.pop("document_number")
        saved = SavedPassenger(
            user_id=user_id,
            national_id=document_number if document_type == "national_id" else None,
            passport_number=document_number if document_type == "passport" else None,
            **values,
        )
        self.db.add(saved)
        self.db.commit()
        self.db.refresh(saved)
        return saved

    def list_for_user(self, user_id: int) -> list[SavedPassenger]:
        return list(
            self.db.scalars(
                select(SavedPassenger)
                .where(SavedPassenger.user_id == user_id)
                .order_by(SavedPassenger.id)
            ).all()
        )

    def get_for_user(self, *, passenger_id: int, user_id: int) -> SavedPassenger | None:
        return self.db.scalar(
            select(SavedPassenger).where(
                SavedPassenger.id == passenger_id,
                SavedPassenger.user_id == user_id,
            )
        )
