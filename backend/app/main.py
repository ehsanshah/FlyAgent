from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth import TEST_OTP, create_session, get_current_user
from app.config import get_settings
from app.database import Base, SessionLocal, engine, ensure_schema_compatibility, get_db
from app.dependencies import (
    get_agent_provider,
    get_inventory,
    get_inventory_admin,
    get_ocr_provider,
    get_payment_provider,
    get_speech_to_text_provider,
)
from app.models import Booking, Conversation, User
from app.ports import (
    AgentPort,
    InventoryAdminPort,
    InventoryPort,
    OCRPort,
    PaymentPort,
    SpeechToTextPort,
)
from app.schemas import (
    BookingCreate,
    BookingOut,
    ChatAttachmentOut,
    ChatMessageIn,
    ChatReply,
    ConversationOut,
    OCRResultOut,
    OTPRequest,
    OTPVerify,
    PassengerIn,
    PaymentIn,
    SavedPassengerOut,
    SpeechTranscriptOut,
    TokenResponse,
)
from app.seed import seed_inventory
from app.services.agent import apply_active_chat_limit, apply_attachment, apply_message
from app.services.bookings import create_booking, pay_booking
from app.services.passengers import (
    create_saved_passenger,
    get_saved_passenger,
    list_saved_passengers,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_compatibility()
    with SessionLocal() as db:
        seed_inventory(db)
    yield


settings = get_settings()
app = FastAPI(title="FlyAgent MVP API", version="0.1.0", lifespan=lifespan)
allowed_origins = {settings.frontend_origin}
if settings.is_development:
    allowed_origins.update({"http://localhost:5173", "http://127.0.0.1:5173"})
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    agent_mode = "claude" if (settings.anthropic_api_key or "").strip() else "deterministic"
    return {
        "status": "ok",
        "mode": "demo",
        "agent": agent_mode,
        "ocr": settings.ocr_provider.casefold(),
        "speech": settings.speech_to_text_provider.strip().casefold(),
    }


@app.post("/api/v1/auth/request-otp")
def request_otp(payload: OTPRequest) -> dict:
    response = {"message": "اگر شماره معتبر باشد، کد ارسال می‌شود."}
    if settings.is_development:
        response["test_code"] = TEST_OTP
    return response


@app.post("/api/v1/auth/verify-otp", response_model=TokenResponse)
def verify_otp(payload: OTPVerify, db: Session = Depends(get_db)) -> TokenResponse:
    if payload.code != TEST_OTP:
        raise HTTPException(status_code=401, detail="کد آزمایشی نادرست است")
    user = db.scalar(select(User).where(User.phone == payload.phone))
    if not user:
        user = User(phone=payload.phone)
        db.add(user)
        db.commit()
        db.refresh(user)
    session = create_session(db, user)
    return TokenResponse(token=session.token, user_id=user.id)


@app.post("/api/v1/chat/conversations", response_model=ConversationOut)
def start_conversation(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> ConversationOut:
    conversation = Conversation(user_id=user.id)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return ConversationOut(
        id=conversation.id,
        reply="سلام! فقط پرواز، فقط هتل یا پرواز و هتل می‌خواهید؟",
        speech_provider=settings.speech_to_text_provider.strip().casefold(),
    )


@app.post("/api/v1/chat/conversations/{conversation_id}/messages", response_model=ChatReply)
def send_message(
    conversation_id: int,
    payload: ChatMessageIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    inventory: InventoryPort = Depends(get_inventory),
    inventory_admin: InventoryAdminPort = Depends(get_inventory_admin),
    agent: AgentPort = Depends(get_agent_provider),
) -> dict:
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="گفتگو پیدا نشد")
    return apply_message(
        db,
        conversation,
        user.id,
        payload.text,
        inventory,
        agent,
        reference_flight_id=payload.reference_flight_id,
        reference_return_flight_id=payload.reference_return_flight_id,
        reference_hotel_id=payload.reference_hotel_id,
        inventory_admin=inventory_admin,
        allow_inventory_admin=settings.is_development,
    )


@app.post(
    "/api/v1/chat/conversations/{conversation_id}/attachments",
    response_model=ChatAttachmentOut,
)
async def send_attachment(
    conversation_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ChatAttachmentOut:
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
        )
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="گفتگو پیدا نشد")
    active_limit = apply_active_chat_limit(db, conversation, user.id)
    if active_limit:
        await file.close()
        return ChatAttachmentOut(**active_limit)
    if file.content_type not in {"application/pdf"} and not (
        file.content_type or ""
    ).startswith("image/"):
        await file.close()
        raise HTTPException(status_code=422, detail="فقط تصویر یا PDF قابل ارسال است")
    contents = await file.read(5 * 1024 * 1024 + 1)
    await file.close()
    if len(contents) > 5 * 1024 * 1024:
        del contents
        raise HTTPException(status_code=413, detail="حجم فایل بیشتر از ۵ مگابایت است")
    del contents
    return ChatAttachmentOut(**apply_attachment(db, conversation))


@app.post("/api/v1/passengers", response_model=SavedPassengerOut, status_code=201)
def add_passenger(
    payload: PassengerIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SavedPassengerOut:
    return create_saved_passenger(db, user_id=user.id, passenger=payload)


@app.get("/api/v1/passengers", response_model=list[SavedPassengerOut])
def list_passengers(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[SavedPassengerOut]:
    return list_saved_passengers(db, user_id=user.id)


@app.get("/api/v1/passengers/{passenger_id}", response_model=SavedPassengerOut)
def read_passenger(
    passenger_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SavedPassengerOut:
    return get_saved_passenger(db, user_id=user.id, passenger_id=passenger_id)


@app.post("/api/v1/bookings", response_model=BookingOut)
def make_booking(
    payload: BookingCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    inventory: InventoryPort = Depends(get_inventory),
) -> Booking:
    return create_booking(db, user.id, payload, inventory)


@app.get("/api/v1/bookings/{booking_id}", response_model=BookingOut)
def get_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user.id))
    if not booking:
        raise HTTPException(status_code=404, detail="رزرو پیدا نشد")
    return booking


@app.post("/api/v1/bookings/{booking_id}/pay", response_model=BookingOut)
def pay(
    booking_id: int,
    payload: PaymentIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    payment_provider: PaymentPort = Depends(get_payment_provider),
) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user.id))
    if not booking:
        raise HTTPException(status_code=404, detail="رزرو پیدا نشد")
    return pay_booking(db, booking, payload.idempotency_key, payment_provider)


@app.post("/api/v1/ocr/extract", response_model=OCRResultOut)
async def extract_ocr(
    document_type: str = Form(...),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    ocr: OCRPort = Depends(get_ocr_provider),
) -> OCRResultOut:
    contents = await file.read(5 * 1024 * 1024 + 1)
    await file.close()
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="حجم فایل بیشتر از ۵ مگابایت است")
    try:
        result = ocr.extract(document_type=document_type, file_bytes=contents)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        del contents
    return OCRResultOut(
        first_name=result.first_name,
        last_name=result.last_name,
        document_type=result.document_type,
        document_number=result.document_number,
        birth_date=result.birth_date,
        simulated=result.simulated,
        warning=(
            "خروجی آزمایشی است و باید توسط کاربر تایید شود."
            if result.simulated
            else "تصویر روی همین سرور خوانده شد؛ نتیجه را با مدرک تطبیق و تأیید کنید. این پردازش احراز هویت نیست."
        ),
    )


SUPPORTED_AUDIO_TYPES = {
    "audio/mp4",
    "audio/x-m4a",
    "audio/mpeg",
    "audio/ogg",
    "audio/wav",
    "audio/webm",
    "video/webm",
}


@app.post("/api/v1/speech/transcribe", response_model=SpeechTranscriptOut)
async def transcribe_speech(
    file: UploadFile = File(...),
    language: str = Form("fa-IR"),
    acknowledged_provider: str | None = Form(None),
    user: User = Depends(get_current_user),
    speech_to_text: SpeechToTextPort = Depends(get_speech_to_text_provider),
) -> SpeechTranscriptOut:
    del user
    content_type = (file.content_type or "").split(";", 1)[0].strip().casefold()
    if content_type not in SUPPORTED_AUDIO_TYPES:
        await file.close()
        raise HTTPException(status_code=415, detail="فرمت فایل صوتی پشتیبانی نمی‌شود")
    if language.casefold() not in {"fa", "fa-ir"}:
        await file.close()
        raise HTTPException(status_code=422, detail="فقط تشخیص گفتار فارسی فعال است")
    if settings.speech_to_text_provider.strip().casefold() == "openai" and acknowledged_provider != "openai":
        await file.close()
        raise HTTPException(status_code=409, detail="سرویس تبدیل صدا تغییر کرده است. صفحه را تازه کنید و دوباره ضبط کنید.")
    contents = await file.read(settings.speech_max_upload_bytes + 1)
    await file.close()
    if len(contents) > settings.speech_max_upload_bytes:
        del contents
        raise HTTPException(status_code=413, detail="حجم فایل صوتی بیشتر از حد مجاز است")
    try:
        result = await run_in_threadpool(
            speech_to_text.transcribe,
            file_bytes=contents,
            content_type=content_type,
            language="fa-IR",
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="سرویس تبدیل گفتار به متن موقتاً در دسترس نیست",
        ) from exc
    finally:
        del contents
    return SpeechTranscriptOut(
        text=result.text,
        language=result.language,
        provider=result.provider,
        stored=False,
    )
