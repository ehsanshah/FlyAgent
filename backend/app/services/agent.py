import hashlib
import math
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChatRestriction, ChatViolation, Conversation, Message
from app.ports import (
    AgentContext,
    AgentFlightOption,
    AgentHotelOption,
    AgentIntent,
    AgentMessageContext,
    AgentPort,
    FlightQuote,
    HotelQuote,
    InventoryAdminPort,
    InventoryPort,
)
from app.services.flights import is_compatible_return
from app.services.persian_dates import (
    NUMBER_WORDS,
    PERSIAN_DIGITS,
    ParsedDate,
    extract_dates,
    format_persian_date,
    format_resolution,
    tehran_today,
)


CITIES = ("تهران", "مشهد", "شیراز", "کیش", "تبریز", "کرمان", "اصفهان")
DEMO_DESTINATIONS = ("مشهد", "کیش", "تبریز", "کرمان", "اصفهان")
INVENTORY_COMMANDS = {"make data", "remove data", "list data"}
TRAVELER_WORDS = {
    "یک": 1,
    "دو": 2,
    "سه": 3,
    "چهار": 4,
    "پنج": 5,
    "شش": 6,
}
QUESTIONS = {
    "service_type": "فقط پرواز، فقط هتل یا پرواز و هتل می‌خواهید؟",
    "origin": "از کدام شهر حرکت می‌کنید؟",
    "destination": "مقصد سفرتان کدام شهر است؟",
    "departure_date": "تاریخ رفت را بنویسید؛ مثلاً «پس‌فردا»، «۷ این ماه» یا «۱۴۰۵/۰۹/۰۴».",
    "return_preference": "بلیط برگشت هم می‌خواهید؟",
    "return_date": "تاریخ برگشت یا خروج را بنویسید؛ مثلاً «سه روز بعد» یا «۱۴۰۵/۰۹/۰۷».",
    "travelers": "چند مسافر هستید؟",
}
CHAT_LIMIT_DURATION = timedelta(minutes=10)
OFF_TOPIC_STRIKE_LIMIT = 3
OFF_TOPIC_TERMS = (
    "طلا",
    "سکه",
    "دلار",
    "یورو",
    "ارز",
    "بورس",
    "سهام",
    "بیت کوین",
    "بیت‌کوین",
    "کریپتو",
)
TRAVEL_SIGNALS = (
    "سفر",
    "پرواز",
    "هتل",
    "بلیط",
    "بلیت",
    "مقصد",
    "مبدا",
    "مبدأ",
    "رفت",
    "برگشت",
    "تاریخ",
    "مسافر",
    "نفر",
    "اتاق",
    "صندلی",
    "اقامت",
    "پاسپورت",
    "ویزا",
    "تور",
    "فرودگاه",
    "هواپیما",
    "هواپیمایی",
    "ایرلاین",
    "آژانس",
    "اطلاعات",
    "جزئیات",
    "تغییر",
    "عوض",
    "ظرفیت",
)
SAFE_SOCIAL_MESSAGES = (
    "سلام",
    "درود",
    "ممنون",
    "مرسی",
    "باشه",
    "بله",
    "خیر",
    "نه",
    "اوکی",
    "ادامه",
    "لغو",
)
UNKNOWN_ANSWERS = (
    "نمیدونم",
    "نمی دونم",
    "نمی دانم",
    "مطمئن نیستم",
    "هنوز نمی دونم",
    "هنوز نمی دانم",
)
ONE_WAY_PHRASES = (
    "فقط رفت",
    "فقط پرواز رفت",
    "بر نمی گردم",
    "بر نمیگردم",
    "برنمی گردم",
    "برنمیگردم",
    "بر نگردم",
    "برنگردم",
    "برگشت نمی خوام",
    "برگشت نمی خواهم",
    "بدون برگشت",
    "همان جا می مانم",
    "همون جا می مونم",
    "می مانم همان جا",
    "میمانم همانجا",
    "می مونم همونجا",
)
ONE_WAY = re.compile(r"\b(?:یک|یه|۱|١|1)[\s-]*طرفه\b")
ROUND_TRIP = re.compile(r"\b(?:رفت[\s-]*(?:و[\s-]*)?برگشت|دو[\s-]*طرفه)\b")
RETURN_ACCEPTANCE = re.compile(
    r"\bبرگشت(?:ش)? (?:رو |را )?(?:هم )?(?:می ?(?:خوام|خوایم|خواهم|خواهیم)|"
    r"(?:لازم|نیاز) دار(?:م|یم))\b"
)
YES_TO_RETURN = re.compile(r"(?:بله|آره|اره|آری|بلی)(?:[،, ]+(?:می ?(?:خوام|خواهم)|دارم))?|می ?(?:خوام|خواهم)")
NO_TO_RETURN = re.compile(r"(?:نه|خیر|نخیر)(?:[،, ]+(?:نمی ?(?:خوام|خواهم)|ندارم))?|نمی ?(?:خوام|خواهم)")
RETURN_REFUSAL = re.compile(
    r"\bبرگشت(?:ش)? (?:رو |را )?"
    r"(?:(?:لازم|نیاز|احتیاج) ندار(?:م|یم)|(?:لازم|ضروری) نیس(?:ت)?|"
    r"نمی ?(?:خوام|خوایم|خواهم|خواهیم|گیرم|گیریم))\b"
    r"|\b(?:نیاز|احتیاج)ی? به (?:(?:تاریخ|بلیت|بلیط|پرواز) )?برگشت ندار(?:م|یم)\b"
)
FLIGHT_TERMS = r"(?:پرواز|بلیط|بلیت|هواپیما)"
HOTEL_TERMS = r"(?:هتل|اقامتگاه|اقامت)"
DECLINED_FLIGHT = re.compile(
    rf"\b{FLIGHT_TERMS}(?: برگشت)? (?:رو |را )?"
    r"(?:نمی ?(?:خوام|خواهم|خوایم|خواهیم)|لازم (?:ندارم|نداریم|نیست))\b"
)
NIGHT_WORDS = {**NUMBER_WORDS, "یه": 1, "صفر": 0}
NIGHT_QUANTITY = r"(?:[+-]?[0-9]+|" + "|".join(
    re.escape(word) for word in sorted(NIGHT_WORDS, key=len, reverse=True)
) + r")"
STAY_DURATION = re.compile(rf"(?<![\w.٫+\-])({NIGHT_QUANTITY})\s*(?:تا\s*)?شبه?\b")
OPTION_REFINEMENTS = {
    "cheaper_option": r"(?:ارزان|ارزون)\s*تر|قیمت\s*(?:کمتر|پایین\s*تر)|(?:کمتر|پایین\s*تر) از این",
    "pricier_option": r"(?:گران|گرون)\s*تر|قیمت\s*(?:بیشتر|بالاتر)|بالاتر از این",
    "different_option": rf"(?:گزینه|{FLIGHT_TERMS}|{HOTEL_TERMS})\s+(?:دیگ(?:ه|ری)|دیگر)|"
    rf"(?:این|{FLIGHT_TERMS}|{HOTEL_TERMS}).*(?:دوست ندارم|نمی\s*پسندم|نمی\s*خوام(?:ش)?|خوشم نمی\s*(?:اد|یاد)|عوض کن)|"
    r"^(?:دوست ندارم|نمی\s*پسندم|عوضش کن)[ ؟?!.,،]*$",
}
SELECTION_CONFIRMATION = re.compile(
    r"(?:بله[،!, ]+|باشه[،!, ]+)?"
    r"(?:(?:(?:مورد|انتخابم) )?ت[اأ]یید(?: هست| است|ه|ش? می ?کنم)?"
    r"|همین(?: گزینه)? (?:خوبه|خوب است)|ادامه بده)"
)
TravelQuote = TypeVar("TravelQuote", FlightQuote, HotelQuote)


def _normalize_message(text: str) -> str:
    return " ".join(
        text.casefold()
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("‌", " ")
        .replace("\u200b", " ")
        .split()
    )


def _is_safe_social_message(text: str) -> bool:
    normalized = _normalize_message(text).strip(" ؟?!.,،")
    return any(message == normalized for message in SAFE_SOCIAL_MESSAGES)


def _is_unknown_answer(text: str) -> bool:
    normalized = _normalize_message(text).strip(" ؟?!.,،")
    return any(answer == normalized for answer in UNKNOWN_ANSWERS)


def _one_way_requested(text: str) -> bool:
    normalized = ROUND_TRIP.sub("", _normalize_message(text))
    return bool(ONE_WAY.search(normalized) or RETURN_REFUSAL.search(normalized)) or any(
        phrase in normalized for phrase in ONE_WAY_PHRASES
    )


def _infer_service_type(text: str) -> str | None:
    normalized = _normalize_message(text)
    if re.search(rf"\b(?:فقط|تنها) (?:یه |یک )?{HOTEL_TERMS}\b", normalized):
        return "hotel"
    flight_text = DECLINED_FLIGHT.sub("", normalized)
    if _one_way_requested(text):
        flight_text = re.sub(rf"\b{FLIGHT_TERMS} برگشت\b", "", flight_text)
    flight_requested = bool(re.search(FLIGHT_TERMS, flight_text) or ROUND_TRIP.search(normalized))
    hotel_requested = bool(re.search(HOTEL_TERMS, normalized))
    if flight_requested and hotel_requested:
        return "bundle"
    if flight_requested:
        return "flight"
    if hotel_requested:
        return "hotel"
    return None


def _generic_ticket_price_question(text: str) -> bool:
    normalized = _normalize_message(text)
    asks_price = bool(
        re.search(
            r"(?:قیمت\s*)?(?:بلیط|بلیت)\s*(?:چنده|چند است|قیمتش\s*چنده)",
            normalized,
        )
    )
    has_trip_context = any(city in normalized for city in CITIES) or bool(extract_dates(text))
    return asks_price and not has_trip_context


def _has_travel_signal(text: str) -> bool:
    normalized = _normalize_message(text)
    if _one_way_requested(text) or ROUND_TRIP.search(normalized):
        return True
    if _extract_travelers(text, accept_bare_answer=True) is not None:
        return True
    if not re.search(r"[A-Za-zآ-ی0-9]", normalized):
        return False
    if _is_safe_social_message(text):
        return True
    if any(city in normalized for city in CITIES):
        return True
    if any(signal in normalized for signal in TRAVEL_SIGNALS):
        return True
    if extract_dates(text):
        return True
    return False


def _is_off_topic(text: str, *, has_contextual_intent: bool = False) -> bool:
    normalized = _normalize_message(text)
    if any(
        re.search(rf"(?<![A-Za-zآ-ی]){re.escape(term)}(?![A-Za-zآ-ی])", normalized)
        for term in OFF_TOPIC_TERMS
    ):
        return True
    if _generic_ticket_price_question(text):
        return True
    return not has_contextual_intent and not _has_travel_signal(text)


def _refinement_target(text: str, conversation: Conversation) -> str | None:
    hotel = bool(re.search(HOTEL_TERMS, text))
    flight = bool(re.search(FLIGHT_TERMS, text))
    if conversation.requires_return_flight and not hotel and "برگشت" in text:
        return "return_flight"
    if hotel != flight:
        return "hotel" if hotel else "flight"
    if conversation.service_type in {"hotel", "flight"}:
        return conversation.service_type
    return None


def _rank_alternatives(
    candidates: list[TravelQuote], reference_id: int | None, intent: str,
    price: Callable[[TravelQuote], int],
) -> list[TravelQuote]:
    if not candidates:
        return []
    anchor = next((option for option in candidates if option.id == reference_id), candidates[0])
    if intent == "cheaper_option":
        eligible = [option for option in candidates if price(option) < price(anchor)]
    elif intent == "pricier_option":
        eligible = [option for option in candidates if price(option) > price(anchor)]
    else:
        eligible = [option for option in candidates if option.id != anchor.id]
    return sorted(eligible, key=lambda option: (price(option), option.id))[:3]


def _refine_existing_options(
    db: Session,
    conversation: Conversation,
    inventory: InventoryPort,
    normalized: str,
    intent: str,
    reference_flight_id: int | None,
    reference_return_flight_id: int | None,
    reference_hotel_id: int | None,
) -> dict:
    target = _refinement_target(normalized, conversation)
    flights, return_flights, hotels = [], [], []
    if target in {"flight", "return_flight"}:
        outbound, inbound = _flight_options(conversation, inventory, limit=100)
        if target == "flight":
            flights = _rank_alternatives(outbound, reference_flight_id, intent, lambda option: option.price_irr)
        else:
            return_flights = _rank_alternatives(inbound, reference_return_flight_id, intent, lambda option: option.price_irr)
    elif target == "hotel":
        hotels = _rank_alternatives(
            inventory.search_hotels(city=conversation.destination, guests=conversation.travelers, limit=100),
            reference_hotel_id, intent, lambda option: option.price_per_night_irr,
        )

    found = bool(flights or return_flights or hotels)
    if target is None:
        reply = "کدام گزینه را تغییر بدهم؛ پرواز یا هتل؟ مثلاً بگویید «هتل ارزان‌تر»."
    else:
        label = {"hotel": "هتل", "flight": "پرواز", "return_flight": "پرواز برگشت"}[target]
        adjective = {"cheaper_option": "ارزان‌تر", "pricier_option": "گران‌تر", "different_option": "دیگری"}[intent]
        reply = (
            f"{label} {adjective} برای همین سفر پیدا کردم. از گزینه‌های زیر انتخاب کنید."
            if found
            else f"{label} {adjective} برای همین سفر پیدا نشد. می‌توانید یکی از گزینه‌های فعلی را انتخاب کنید یا تاریخ را تغییر دهید."
        )
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "collected": _conversation_state(conversation),
        "flights": flights,
        "return_flights": return_flights,
        "hotels": hotels,
        "refined_service": target if found else None,
        "preserve_results": not found,
    }


def _aware_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _persian_number(value: int) -> str:
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def _limit_reply(seconds: int, *, newly_limited: bool) -> str:
    if newly_limited:
        return (
            "این چت فقط برای انتخاب و رزرو سفر است. برای جست‌وجوی عمومی و قیمت‌های دیگر "
            "به سایت اصلی فلای‌تودی مراجعه کنید. شما به‌مدت ۱۰ دقیقه لیمیت شدید."
        )
    remaining_minutes = max(1, math.ceil(seconds / 60))
    return (
        f"شما هنوز در لیمیت ۱۰ دقیقه‌ای چت هستید و حدود {_persian_number(remaining_minutes)} دقیقه باقی مانده است. "
        "برای جست‌وجوی عمومی به سایت اصلی فلای‌تودی مراجعه کنید."
    )


def _limited_response(
    db: Session,
    conversation: Conversation,
    *,
    seconds: int,
    newly_limited: bool,
) -> dict:
    reply = _limit_reply(seconds, newly_limited=newly_limited)
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "missing_field": None,
        "collected": _conversation_state(conversation),
        "flights": [],
        "hotels": [],
        "inventory_admin": False,
        "limited": True,
        "retry_after_seconds": seconds,
    }


def _active_chat_limit(db: Session, user_id: int, now: datetime) -> tuple[ChatRestriction | None, int]:
    restriction = db.scalar(select(ChatRestriction).where(ChatRestriction.user_id == user_id))
    if not restriction:
        return None, 0
    remaining = math.ceil((_aware_utc(restriction.limited_until) - now).total_seconds())
    if remaining <= 0:
        db.delete(restriction)
        return None, 0
    return restriction, remaining


def _clear_off_topic_warnings(db: Session, user_id: int) -> None:
    violation = db.get(ChatViolation, user_id)
    if violation:
        db.delete(violation)


def _off_topic_response(
    db: Session,
    conversation: Conversation,
    user_id: int,
    now: datetime,
) -> dict:
    violation = db.get(ChatViolation, user_id)
    if violation and now - _aware_utc(violation.updated_at) > CHAT_LIMIT_DURATION:
        violation.count = 0
    if not violation:
        violation = ChatViolation(user_id=user_id, count=0, updated_at=now)
        db.add(violation)
    violation.count += 1
    violation.updated_at = now

    if violation.count >= OFF_TOPIC_STRIKE_LIMIT:
        db.delete(violation)
        db.merge(
            ChatRestriction(
                user_id=user_id,
                limited_until=now + CHAT_LIMIT_DURATION,
                reason="off_topic",
            )
        )
        return _limited_response(
            db,
            conversation,
            seconds=int(CHAT_LIMIT_DURATION.total_seconds()),
            newly_limited=True,
        )

    remaining_warnings = OFF_TOPIC_STRIKE_LIMIT - violation.count
    reply = (
        "این چت فقط برای انتخاب و رزرو سفر است. برای جست‌وجوی عمومی و قیمت‌های دیگر "
        "به سایت اصلی فلای‌تودی مراجعه کنید. "
        f"این هشدار {_persian_number(violation.count)} از {_persian_number(OFF_TOPIC_STRIKE_LIMIT)} است؛ "
        f"با {_persian_number(remaining_warnings)} پیام نامرتبط دیگر، چت ۱۰ دقیقه محدود می‌شود."
    )
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "missing_field": _next_missing_field(conversation),
        "collected": _conversation_state(conversation),
        "flights": [],
        "hotels": [],
        "inventory_admin": False,
        "limited": False,
        "retry_after_seconds": None,
    }


def _extract_travelers(text: str, *, accept_bare_answer: bool = False) -> int | None:
    normalized = " ".join(
        text.translate(str.maketrans("۱۲۳۴۵۶١٢٣٤٥٦", "123456123456"))
        .replace("‌", " ")
        .split()
    )
    quantity_pattern = rf"([1-6]|{'|'.join(TRAVELER_WORDS)})"
    unit_pattern = (
        r"(?:نفر(?:یم|ه|هستیم)?|نفر\s+هستیم|مسافر(?:یم|هستیم)?|"
        r"تا(?:ییم|یی|یی‌م)?|تایی(?:م)?|تایی\s+هستیم|تا\s+هستیم|هستیم)"
    )
    match = re.search(rf"\b{quantity_pattern}\s*{unit_pattern}\b", normalized)
    if match:
        value = match.group(1)
        return int(value) if value.isdigit() else TRAVELER_WORDS[value]
    if accept_bare_answer:
        if normalized in {str(value) for value in range(1, 7)}:
            return int(normalized)
        if normalized in TRAVELER_WORDS:
            return TRAVELER_WORDS[normalized]
    return None


def _extract_hotel_nights(text: str, *, accept_bare_answer: bool) -> int | None:
    match = STAY_DURATION.search(text)
    if not match and accept_bare_answer:
        match = re.fullmatch(rf"({NIGHT_QUANTITY})(?:\s+تا)?", text.strip(" ؟?!.,،"))
    if not match:
        return None
    quantity = match[1]
    return NIGHT_WORDS[quantity] if quantity in NIGHT_WORDS else int(quantity)


def _apply_hotel_stay(
    conversation: Conversation,
    dates: list[date],
    nights: int | None,
    *,
    check_out_answer: bool,
) -> None:
    if len(dates) > 1:
        conversation.departure_date, conversation.return_date = dates[:2]
        conversation.hotel_nights = None
    elif dates and check_out_answer:
        conversation.return_date = dates[0]
        conversation.hotel_nights = None
    elif dates:
        old_check_in, old_check_out = conversation.departure_date, conversation.return_date
        if old_check_in and old_check_out and old_check_out > old_check_in:
            conversation.hotel_nights = (old_check_out - old_check_in).days
            conversation.return_date = None
        conversation.departure_date = dates[0]

    if nights is not None:
        conversation.hotel_nights = nights if 0 < nights < date.max.toordinal() else None
        conversation.return_date = None

    check_in = conversation.departure_date
    if not check_in:
        return
    if conversation.hotel_nights:
        if conversation.hotel_nights <= (date.max - check_in).days:
            conversation.return_date = check_in + timedelta(days=conversation.hotel_nights)
        else:
            conversation.hotel_nights = None
    if conversation.return_date and conversation.return_date <= check_in:
        conversation.return_date = None


def _conversation_state(conversation: Conversation) -> dict:
    return {
        "service_type": conversation.service_type,
        "origin": conversation.origin,
        "destination": conversation.destination,
        "departure_date": conversation.departure_date,
        "return_date": conversation.return_date,
        "one_way": conversation.one_way,
        "round_trip": conversation.requires_return_flight and bool(conversation.round_trip or conversation.return_date),
        "travelers": conversation.travelers,
    }


def _next_missing_field(conversation: Conversation) -> str | None:
    if not conversation.service_type:
        return "service_type"
    required_fields = []
    if conversation.service_type in {"flight", "bundle"}:
        required_fields.append("origin")
    required_fields.extend(["destination", "departure_date"])
    missing = next((field for field in required_fields if not getattr(conversation, field)), None)
    if missing:
        return missing
    if conversation.service_type == "hotel":
        if not conversation.return_date or conversation.return_date <= conversation.departure_date:
            return "stay_nights"
    elif conversation.service_type == "flight" and not (
        conversation.one_way or conversation.round_trip or conversation.return_date
    ):
        return "return_preference"
    elif (conversation.service_type == "bundle" or not conversation.one_way) and not conversation.return_date:
        return "return_date"
    return None if conversation.travelers else "travelers"


def _question_for_field(conversation: Conversation, field: str) -> str:
    if field == "destination" and conversation.service_type == "hotel":
        return "در کدام شهر هتل می‌خواهید؟"
    if field == "departure_date" and conversation.service_type == "hotel":
        return "تاریخ ورود به هتل را بنویسید؛ مثلاً «پس‌فردا» یا «۱۴۰۵/۰۹/۰۴»."
    if field == "stay_nights":
        return "چند شب می‌خواهید در هتل بمانید؟ مثلاً «۳ شب»."
    if field == "return_date" and conversation.service_type == "flight":
        return "چه روزی می‌خواهید برگردید؟ مثلاً «سه روز بعد» یا «۱۴۰۵/۰۹/۰۷»."
    if field == "travelers" and conversation.service_type == "hotel":
        return "برای چند نفر هتل می‌خواهید؟"
    return QUESTIONS[field]


def _contextual_unknown_response(
    db: Session,
    conversation: Conversation,
    missing: str,
) -> dict:
    if missing == "return_preference":
        reply = "اگر بلیت یک‌طرفه می‌خواهید، بگویید «فقط رفت». اگر برگشت هم می‌خواهید، بگویید «بله»."
    elif missing == "return_date":
        reply = (
            "اشکالی ندارد. اگر بلیت یک‌طرفه می‌خواهید بگویید «فقط رفت» یا "
            "«برنمی‌گردم»؛ اگر برگشت دارید، هر زمان مشخص شد تاریخش را بفرستید."
        )
    else:
        reply = (
            "اشکالی ندارد؛ برای ادامه فقط همین مورد را لازم دارم. "
            f"{_question_for_field(conversation, missing)}"
        )
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "missing_field": missing,
        "collected": _conversation_state(conversation),
        "flights": [],
        "hotels": [],
        "inventory_admin": False,
        "limited": False,
        "retry_after_seconds": None,
    }


def _inventory_command_reply(
    db: Session,
    conversation: Conversation,
    command: str,
    inventory_admin: InventoryAdminPort | None,
    *,
    allowed: bool,
) -> dict | None:
    if command not in INVENTORY_COMMANDS:
        return None
    if not allowed or inventory_admin is None:
        reply = "فرمان مدیریت داده فقط در محیط توسعه فعال است."
        flights = []
        hotels = []
    elif command == "make data":
        result = inventory_admin.create_demo_inventory(
            start_date=tehran_today(),
            destinations=DEMO_DESTINATIONS,
            flight_count=100,
            hotel_count=100,
        )
        reply = (
            f"داده آزمایشی آماده شد: {result.flights} پرواز و {result.hotels} هتل "
            "برای مشهد، کیش، تبریز، کرمان و اصفهان، از امروز تا ۱۵ روز آینده. "
            "پروازها به‌صورت ۵۰ جفت رفت‌وبرگشت همان‌روز، با مدل هواپیما و صندلی خالی متفاوت هستند. "
            "نام شرکت‌ها و هتل‌ها واقعی است؛ قیمت و ظرفیت کاملاً آزمایشی است. "
            "برای مشاهده کامل بنویسید list data."
        )
        flights = []
        hotels = []
    elif command == "remove data":
        result = inventory_admin.remove_demo_inventory()
        reply = (
            f"{result.flights} پرواز و {result.hotels} هتل ساخته‌شده با make data پاک شد."
        )
        if result.skipped_referenced:
            reply += (
                f" {result.skipped_referenced} مورد به‌دلیل اتصال به رزرو موجود حذف نشد."
            )
        flights = []
        hotels = []
    else:
        flights, hotels = inventory_admin.list_demo_inventory()
        reply = (
            f"فهرست کامل داده آزمایشی در ادامه نمایش داده شده است: "
            f"{len(flights)} پرواز همراه صندلی خالی و {len(hotels)} هتل همراه اتاق خالی."
        )

    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "missing_field": None,
        "collected": _conversation_state(conversation),
        "flights": flights,
        "hotels": hotels,
        "inventory_admin": True,
    }


def _first_available_flight(
    inventory: InventoryPort,
    *,
    origin: str,
    destination: str,
    travelers: int,
    first_date: date,
    days: int = 30,
) -> tuple[date, FlightQuote] | None:
    for offset in range(days):
        candidate_date = first_date + timedelta(days=offset)
        candidates = inventory.search_flights(
            origin=origin,
            destination=destination,
            departure_date=candidate_date,
            travelers=travelers,
            limit=1,
        )
        if candidates:
            return candidate_date, candidates[0]
    return None


def _flight_options(
    conversation: Conversation, inventory: InventoryPort, *, limit: int = 3,
) -> tuple[list[FlightQuote], list[FlightQuote]]:
    same_day = conversation.requires_return_flight and conversation.departure_date == conversation.return_date
    pool_limit = max(100, limit) if same_day else limit
    outbound = inventory.search_flights(
        origin=conversation.origin, destination=conversation.destination,
        departure_date=conversation.departure_date, travelers=conversation.travelers, limit=pool_limit,
    )
    if not conversation.requires_return_flight:
        return outbound, []
    inbound = inventory.search_flights(
        origin=conversation.destination, destination=conversation.origin,
        departure_date=conversation.return_date, travelers=conversation.travelers, limit=pool_limit,
    )
    if not same_day or not outbound or not inbound:
        return outbound[:limit], inbound[:limit]
    outbound = [flight for flight in outbound if any(is_compatible_return(flight, ret) for ret in inbound)][:limit]
    inbound = [ret for ret in inbound if any(is_compatible_return(flight, ret) for flight in outbound)][:limit]
    return [flight for flight in outbound if any(is_compatible_return(flight, ret) for ret in inbound)], inbound


def _hotel_details_requested(text: str) -> bool:
    normalized = text.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
    return "هتل" in normalized and any(
        phrase in normalized for phrase in ("اطلاعات", "جزئیات", "مشخصات", "امکانات")
    )


def _destination_change_requested(text: str) -> bool:
    normalized = " ".join(
        text.replace("ي", "ی")
        .replace("ك", "ک")
        .replace("‌", " ")
        .split()
    )
    return "مقصد" in normalized and any(
        phrase in normalized
        for phrase in (
            "تغییر",
            "عوض",
            "جایگزین",
            "مقصد جدید",
            "شهر دیگه",
            "شهر دیگر",
            "بذار",
            "بگذار",
        )
    )


def _hotel_details_reply(hotels: list) -> str:
    persian_digits = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")
    lines = []
    for index, hotel in enumerate(hotels[:3], 1):
        price = f"{hotel.price_per_night_irr:,}".translate(persian_digits)
        lines.append(
            f"{str(index).translate(persian_digits)}. {hotel.name}؛ "
            f"{str(hotel.stars).translate(persian_digits)} ستاره، "
            f"امکانات: {hotel.amenities or 'اعلام نشده'}، "
            f"حداکثر {str(hotel.max_guests).translate(persian_digits)} مهمان، "
            f"{str(hotel.available_rooms).translate(persian_digits)} اتاق خالی، "
            f"هر شب {price} ریال (قیمت آزمایشی)."
        )
    return "اطلاعات هتل‌های پیشنهادی:\n" + "\n".join(lines)


def _alternative_questions(
    conversation: Conversation,
    inventory: InventoryPort,
    flights: list,
    hotels: list,
) -> str:
    evidence_questions: list[str] = []
    requested_date = conversation.departure_date
    if requested_date and conversation.service_type in {"flight", "bundle"}:
        two_days_later = requested_date + timedelta(days=2)
        two_days_flights = inventory.search_flights(
            origin=conversation.origin,
            destination=conversation.destination,
            departure_date=two_days_later,
            travelers=conversation.travelers,
            limit=1,
        )
        if two_days_flights:
            flight = two_days_flights[0]
            evidence_questions.append(
                f"برای دو روز بعد، {format_persian_date(two_days_later)} "
                f"پرواز {flight.airline} را نشان بدهم؟"
            )

        earliest = _first_available_flight(
            inventory,
            origin=conversation.origin,
            destination=conversation.destination,
            travelers=conversation.travelers,
            first_date=requested_date + timedelta(days=1),
        )
        if earliest and earliest[0] != two_days_later:
            available_date, flight = earliest
            evidence_questions.append(
                f"اولین پرواز دارای ظرفیت این مسیر، {flight.airline} در "
                f"{format_persian_date(available_date)} است؛ "
                "آن را بررسی کنیم؟"
            )
        elif not earliest:
            current_window = _first_available_flight(
                inventory,
                origin=conversation.origin,
                destination=conversation.destination,
                travelers=conversation.travelers,
                first_date=tehran_today() + timedelta(days=1),
            )
            if current_window:
                available_date, flight = current_window
                evidence_questions.append(
                    f"اولین پرواز فعلی این مسیر، {flight.airline} در "
                    f"{format_persian_date(available_date)} است؛ "
                    "آن را ببینیم؟"
                )

    if hotels and conversation.service_type in {"hotel", "bundle"}:
        evidence_questions.append(
            f"هتل {hotels[0].name} ظرفیت دارد؛ هتل را نگه دارم و تاریخ پرواز را تغییر دهیم؟"
        )
    if flights and conversation.service_type in {"flight", "bundle"}:
        evidence_questions.append(
            f"پرواز {flights[0].airline} ظرفیت دارد؛ پرواز را نگه دارم و هتل دیگری بررسی کنم؟"
        )

    if conversation.service_type == "hotel":
        general_questions = [
            "تاریخ ورود را دو روز جابه‌جا کنم و دوباره ظرفیت هتل‌ها را بررسی کنم؟",
            "هتل دیگری در همین شهر بررسی کنم؟",
            "شهر مقصد را تغییر دهیم و هتل‌های آن را ببینیم؟",
            "بازه اقامت انعطاف‌پذیر است تا نزدیک‌ترین تاریخ دارای ظرفیت را پیدا کنم؟",
        ]
    elif conversation.service_type == "flight":
        general_questions = [
            "تاریخ رفت را دو روز جابه‌جا کنم و دوباره ظرفیت پروازها را بررسی کنم؟",
            "جست‌وجوی اولین پرواز دارای ظرفیت را در بازه ۳۰ روز آینده ادامه بدهم؟",
            "مبدأ یا مقصد را تغییر دهیم و مسیرهای نزدیک را بررسی کنم؟",
            "بازه سفر انعطاف‌پذیر است تا نزدیک‌ترین تاریخ دارای ظرفیت را پیدا کنم؟",
        ]
    else:
        general_questions = [
            "تاریخ رفت را دو روز جابه‌جا کنم و دوباره ظرفیت‌ها را بررسی کنم؟",
            "جست‌وجوی اولین پرواز دارای ظرفیت را در بازه ۳۰ روز آینده ادامه بدهم؟",
            "پرواز و هتل را جداگانه جست‌وجو کنم تا گزینه‌های بیشتری ببینید؟",
            "مبدأ یا مقصد را تغییر دهیم و مسیرهای نزدیک را بررسی کنم؟",
            "بازه سفر انعطاف‌پذیر است تا نزدیک‌ترین تاریخ دارای ظرفیت را پیدا کنم؟",
        ]
    ordered_general = sorted(
        general_questions,
        key=lambda question: hashlib.sha256(
            f"{conversation.id}:{question}".encode()
        ).digest(),
    )
    question_count = 3 + (conversation.id % 2)
    questions = evidence_questions[:question_count]
    questions.extend(ordered_general[: question_count - len(questions)])
    rendered = "\n".join(f"{index}. {question}" for index, question in enumerate(questions, 1))
    return f"می‌توانم جست‌وجو را از یکی از این راه‌ها ادامه بدهم:\n{rendered}"


def apply_message(
    db: Session,
    conversation: Conversation,
    user_id: int,
    text: str,
    inventory: InventoryPort,
    agent: AgentPort,
    *,
    reference_flight_id: int | None = None,
    reference_return_flight_id: int | None = None,
    reference_hotel_id: int | None = None,
    inventory_admin: InventoryAdminPort | None = None,
    allow_inventory_admin: bool = False,
) -> dict:
    db.add(Message(conversation_id=conversation.id, role="user", content=text))
    # Persist the user message before invoking the optional external agent. This
    # keeps a slow or unavailable LLM from holding SQLite's write lock and
    # blocking unrelated requests such as OTP login.
    db.commit()
    now = datetime.now(timezone.utc)
    active_restriction, remaining_seconds = _active_chat_limit(db, user_id, now)
    if active_restriction:
        return _limited_response(
            db,
            conversation,
            seconds=remaining_seconds,
            newly_limited=False,
        )
    command = " ".join(text.casefold().split())
    if command in INVENTORY_COMMANDS:
        _clear_off_topic_warnings(db, user_id)
    command_reply = _inventory_command_reply(
        db,
        conversation,
        command,
        inventory_admin,
        allowed=allow_inventory_admin,
    )
    if command_reply is not None:
        return command_reply

    missing_before_message = _next_missing_field(conversation)
    normalized = _normalize_message(text)
    if SELECTION_CONFIRMATION.fullmatch(normalized.strip(" .!،,")):
        reply = (
            _question_for_field(conversation, missing_before_message)
            if missing_before_message
            else "درخواست تأیید انتخاب‌های سفر را دریافت کردم."
        )
        db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
        db.commit()
        return {
            "reply": reply,
            "missing_field": missing_before_message,
            "collected": _conversation_state(conversation),
            "preserve_results": True,
            "confirm_selection": missing_before_message is None,
        }
    awaiting_return_answer = (
        conversation.service_type == "flight" and missing_before_message in {"return_preference", "return_date"}
    )
    short_answer = normalized.strip(" .!،,")
    wants_return = awaiting_return_answer and bool(YES_TO_RETURN.fullmatch(short_answer))
    declines_return = awaiting_return_answer and bool(NO_TO_RETURN.fullmatch(short_answer))
    short_one_way = bool(ONE_WAY.fullmatch(short_answer)) or short_answer in ONE_WAY_PHRASES
    explicit_one_way = _one_way_requested(text) or declines_return
    round_trip_requested = bool(ROUND_TRIP.search(normalized) or RETURN_ACCEPTANCE.search(normalized) or wants_return)
    refinement = next((intent for intent, pattern in OPTION_REFINEMENTS.items() if re.search(pattern, normalized)), None)
    target = _refinement_target(normalized, conversation)
    parsed_dates = extract_dates(text)
    same_day_phrase = re.search(r"\b(?:همان|همون|همین) روز\b", normalized)
    same_day_return = bool(
        same_day_phrase and conversation.requires_return_flight and conversation.departure_date
        and (awaiting_return_answer or missing_before_message == "return_date" or "برگشت" in normalized)
        and not parsed_dates
    )
    if same_day_return:
        parsed_dates = [ParsedDate(conversation.departure_date, same_day_phrase[0], same_day_phrase.start())]
    can_refine = (
        not missing_before_message
        and not parsed_dates
        and not explicit_one_way
        and not round_trip_requested
        and not _destination_change_requested(text)
        and not _extract_travelers(text)
        and not any(city in normalized and city != conversation.destination for city in CITIES)
        and (conversation.service_type == "bundle" or target == conversation.service_type or target == "return_flight")
    )
    hotel_details_requested = _hotel_details_requested(text)
    inferred_service_type = (
        None
        if hotel_details_requested and conversation.service_type in {"hotel", "bundle"}
        else _infer_service_type(text)
    )
    if round_trip_requested and inferred_service_type == "flight" and conversation.service_type == "bundle" and "فقط پرواز" not in normalized:
        inferred_service_type = "bundle"
    expected_service = inferred_service_type or conversation.service_type
    one_way_requested = expected_service != "hotel" and explicit_one_way
    hotel_input = _normalize_message(text).translate(PERSIAN_DIGITS) if expected_service == "hotel" else ""
    hotel_nights = _extract_hotel_nights(
        hotel_input, accept_bare_answer=missing_before_message == "stay_nights"
    )
    if (
        missing_before_message
        and _is_unknown_answer(text)
        and not one_way_requested
    ):
        return _contextual_unknown_response(
            db,
            conversation,
            missing_before_message,
        )

    if _is_off_topic(text, has_contextual_intent=(
        same_day_return or hotel_nights is not None or wants_return or declines_return
        or bool(refinement and conversation.service_type)
    )):
        return _off_topic_response(db, conversation, user_id, now)

    if not _is_safe_social_message(text):
        _clear_off_topic_warnings(db, user_id)
    if refinement and can_refine:
        return _refine_existing_options(
            db, conversation, inventory, normalized, refinement,
            reference_flight_id, reference_return_flight_id, reference_hotel_id,
        )

    interpret_message = getattr(agent, "interpret_message", None)
    agent_intent = AgentIntent()
    if callable(interpret_message) and not (wants_return or declines_return or short_one_way):
        agent_intent = interpret_message(
            AgentMessageContext(
                text=text,
                missing_field=missing_before_message,
                service_type=conversation.service_type,
                origin=conversation.origin,
                destination=conversation.destination,
                departure_date=conversation.departure_date,
                return_date=conversation.return_date,
                travelers=conversation.travelers,
            )
        )
    if can_refine and agent_intent.name in OPTION_REFINEMENTS:
        return _refine_existing_options(
            db, conversation, inventory, normalized, agent_intent.name,
            reference_flight_id, reference_return_flight_id, reference_hotel_id,
        )
    mentioned = [
        city
        for _, city in sorted(
            (text.find(city), city) for city in CITIES if city in text
        )
    ]
    explicitly_mentioned = mentioned.copy()
    if agent_intent.destination and agent_intent.destination not in mentioned:
        mentioned.append(agent_intent.destination)
    one_way_requested = one_way_requested or (
        agent_intent.name == "one_way"
        and not round_trip_requested
        and expected_service in {"flight", "bundle"}
    )
    if inferred_service_type:
        previous_service = conversation.service_type
        conversation.service_type = inferred_service_type
        if previous_service and previous_service != inferred_service_type and "hotel" in {previous_service, inferred_service_type}:
            conversation.return_date = None
            conversation.hotel_nights = None
        if inferred_service_type == "hotel":
            conversation.one_way = False
            conversation.round_trip = False
            conversation.origin = None
    elif not conversation.service_type and len(mentioned) >= 2:
        # Keep the established combined search for a route with a complete date range.
        conversation.service_type = "bundle" if len(parsed_dates) > 1 else "flight"
    destination_change_requested = (
        _destination_change_requested(text)
        or agent_intent.name == "change_destination"
    )
    destination_changed_to: str | None = None
    destination_reset = False
    if destination_change_requested:
        if mentioned:
            destination_changed_to = mentioned[-1]
            conversation.destination = destination_changed_to
        else:
            conversation.destination = None
            destination_reset = True
    elif conversation.service_type == "hotel":
        if inferred_service_type == "hotel" and explicitly_mentioned:
            conversation.destination = explicitly_mentioned[-1]
        elif not conversation.destination and mentioned:
            conversation.destination = mentioned[-1]
    elif not conversation.origin and len(mentioned) >= 2:
        conversation.origin = mentioned[0]
        conversation.destination = mentioned[1]
    elif not conversation.destination and mentioned:
        conversation.destination = mentioned[-1]
    elif not conversation.origin and mentioned:
        conversation.origin = mentioned[0]

    dates = [item.value for item in parsed_dates]
    if conversation.service_type == "hotel":
        _apply_hotel_stay(
            conversation,
            dates,
            hotel_nights,
            check_out_answer="خروج" in hotel_input or (
                missing_before_message == "stay_nights"
                and hotel_nights is None
                and "ورود" not in hotel_input
            ),
        )
    elif dates:
        if not conversation.departure_date:
            conversation.departure_date = dates[0]
            if len(dates) > 1:
                conversation.return_date = dates[1]
                conversation.one_way = False
        elif conversation.one_way:
            if len(dates) > 1:
                conversation.departure_date = dates[0]
                conversation.return_date = dates[1]
                conversation.one_way = False
            elif "برگشت" in text or "خروج" in text:
                conversation.return_date = dates[0]
                conversation.one_way = False
            else:
                conversation.departure_date = dates[0]
        elif not conversation.return_date:
            if len(dates) > 1:
                conversation.departure_date, conversation.return_date = dates[:2]
            elif dates[0] != conversation.departure_date or conversation.service_type == "flight":
                conversation.return_date = dates[0]
        elif len(dates) > 1:
            conversation.departure_date = dates[0]
            conversation.return_date = dates[1]
        elif "برگشت" in text or "خروج" in text:
            conversation.return_date = dates[0]
        else:
            trip_length = max(
                1,
                (conversation.return_date - conversation.departure_date).days,
            )
            conversation.departure_date = dates[0]
            conversation.return_date = dates[0] + timedelta(days=trip_length)

    if one_way_requested:
        conversation.service_type = "flight"
        conversation.one_way = True
        conversation.round_trip = False
        conversation.return_date = None
    elif round_trip_requested and conversation.service_type in {"flight", "bundle"}:
        conversation.round_trip = True
        conversation.one_way = False
    elif conversation.return_date:
        conversation.one_way = False
        if conversation.service_type == "flight":
            conversation.round_trip = True

    invalid_return_date = bool(
        conversation.requires_return_flight and conversation.departure_date and conversation.return_date
        and (conversation.return_date < conversation.departure_date
             or (conversation.service_type == "bundle" and conversation.return_date == conversation.departure_date))
    )
    if invalid_return_date:
        conversation.return_date = None

    awaiting_travelers = (
        conversation.travelers is None
        and (missing_before_message != "stay_nights" or expected_service != "hotel")
        and _next_missing_field(conversation) == "travelers"
    )
    traveler_input = STAY_DURATION.sub(" ", hotel_input) if hotel_input else text
    if hotel_nights is not None and traveler_input == hotel_input:
        traveler_input = ""
    travelers = _extract_travelers(traveler_input, accept_bare_answer=awaiting_travelers)
    if travelers:
        conversation.travelers = travelers

    missing = _next_missing_field(conversation)
    flights = []
    return_flights = []
    hotels = []
    needs_alternative_questions = False
    if missing:
        reply = (
            "مقصد جدیدتان کدام شهر است؟"
            if missing == "destination" and destination_reset
            else _question_for_field(conversation, missing)
        )
        if missing == "return_date" and invalid_return_date:
            reply = (
                "برای پرواز و هتل، تاریخ برگشت باید بعد از روز ورود به هتل باشد. "
                if conversation.service_type == "bundle" else "تاریخ برگشت نباید قبل از تاریخ رفت باشد. "
            ) + reply
    else:
        if conversation.service_type in {"flight", "bundle"}:
            flights, return_flights = _flight_options(conversation, inventory)
        if conversation.service_type in {"hotel", "bundle"}:
            hotels = inventory.search_hotels(
                city=conversation.destination,
                guests=conversation.travelers,
                limit=3,
            )
        requested_options_ready = (
            (conversation.service_type == "flight" and bool(flights))
            or (conversation.service_type == "hotel" and bool(hotels))
            or (
                conversation.service_type == "bundle"
                and bool(flights)
                and bool(hotels)
            )
        )
        if conversation.requires_return_flight and not return_flights and (flights or conversation.departure_date == conversation.return_date):
            reply = (
                f"برای برگشت در {format_persian_date(conversation.return_date)} پرواز سازگار پیدا نشد. "
                "تاریخ برگشت دیگری بفرستید تا دوباره بررسی کنم."
            )
        elif hotel_details_requested and hotels:
            reply = _hotel_details_reply(hotels)
        elif conversation.requires_return_flight and requested_options_ready:
            reply = "پروازهای رفت و برگشت را جداگانه پیدا کردم. از هر مسیر یک پرواز انتخاب کنید."
            if conversation.service_type == "bundle":
                reply += " هتل را هم از گزینه‌های همین سفر انتخاب کنید."
        elif conversation.one_way and flights:
            reply = (
                "پروازهای یک‌طرفه دارای ظرفیت را پیدا کردم. قیمت و ظرفیت هنگام "
                "ساخت رزرو دوباره بررسی می‌شود."
            )
        elif requested_options_ready:
            service_label = {
                "flight": "پروازهای",
                "hotel": "هتل‌های",
                "bundle": "گزینه‌های پرواز و هتل",
            }[conversation.service_type]
            reply = (
                f"{service_label} دارای ظرفیت را پیدا کردم. قیمت و ظرفیت هنگام "
                "ساخت رزرو دوباره بررسی می‌شود."
            )
        else:
            needs_alternative_questions = True
            unavailable = (
                f"برای {format_persian_date(conversation.departure_date)} پروازی در این مسیر پیدا نشد. "
                if conversation.service_type == "flight" and not flights
                else "برای این تاریخ هتل دارای ظرفیت پیدا نشد. "
                if conversation.service_type == "hotel" and not hotels
                else "برای این تاریخ همه بخش‌های سفر دارای ظرفیت نیستند. "
            )
            reply = unavailable + _alternative_questions(
                conversation,
                inventory,
                flights,
                hotels,
            )

    resolutions = " ".join(format_resolution(item) for item in parsed_dates[:2])
    stay_resolution = ""
    if conversation.service_type == "hotel" and conversation.hotel_nights and conversation.return_date and (hotel_nights or dates):
        stay_resolution = (
            f"اقامت {_persian_number(conversation.hotel_nights)} شب است. "
            f"تاریخ خروج {format_persian_date(conversation.return_date)} خواهد بود."
        )
    destination_resolution = (
        f"مقصد به {destination_changed_to} تغییر کرد."
        if destination_changed_to
        else "حتماً؛ مقصد قبلی کنار گذاشته شد."
        if destination_reset
        else ""
    )
    deterministic_reply = " ".join(
        part for part in (destination_resolution, resolutions, stay_resolution, reply) if part
    )
    context = AgentContext(
        deterministic_reply=deterministic_reply,
        missing_field=missing,
        service_type=conversation.service_type,
        origin=conversation.origin,
        destination=conversation.destination,
        departure_date=conversation.departure_date,
        return_date=conversation.return_date,
        travelers=conversation.travelers,
        flights=tuple(
            AgentFlightOption(
                id=flight.id,
                airline=flight.airline,
                flight_number=flight.flight_number,
                departure_date=flight.departure_date,
                departure_time=flight.departure_time,
            )
            for flight in flights[:3]
        ),
        hotels=tuple(
            AgentHotelOption(
                id=hotel.id,
                name=hotel.name,
                stars=hotel.stars,
                amenities=hotel.amenities,
            )
            for hotel in hotels[:3]
        ),
    )
    if (conversation.one_way or conversation.service_type == "hotel" or (hotel_details_requested and hotels)
        or (conversation.service_type == "flight" and missing in {"return_preference", "return_date"})
        or (conversation.requires_return_flight and (not missing or round_trip_requested or invalid_return_date))):
        reply = deterministic_reply
    else:
        reply = agent.compose_reply(context)
    for visible_date in (conversation.departure_date, conversation.return_date):
        if visible_date:
            iso_date = visible_date.isoformat()
            persian_iso_date = iso_date.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
            localized_date = format_persian_date(visible_date)
            reply = reply.replace(iso_date, localized_date).replace(
                persian_iso_date, localized_date
            )
    if resolutions and not all(
        format_persian_date(item.value) in reply for item in parsed_dates[:2]
    ):
        reply = f"{resolutions} {reply}".strip()
    if needs_alternative_questions:
        reply = deterministic_reply
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "missing_field": missing,
        "collected": {
            **_conversation_state(conversation),
        },
        "flights": flights,
        "return_flights": return_flights,
        "hotels": hotels,
        "inventory_admin": False,
    }


def apply_attachment(db: Session, conversation: Conversation) -> dict:
    """Acknowledge an ephemeral demo attachment without persisting its name or bytes."""
    reply = "فایل آزمایشی دریافت شد. محتوای فایل ذخیره یا برای سرویس هوش مصنوعی ارسال نشد."
    db.add(
        Message(
            conversation_id=conversation.id,
            role="user",
            content="[پیوست آزمایشی بدون ذخیره‌سازی]",
        )
    )
    db.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    db.commit()
    return {
        "reply": reply,
        "simulated": True,
        "stored": False,
        "limited": False,
        "retry_after_seconds": None,
    }


def apply_active_chat_limit(
    db: Session,
    conversation: Conversation,
    user_id: int,
) -> dict | None:
    """Return the current account-wide chat restriction without reading an upload."""
    restriction, remaining = _active_chat_limit(db, user_id, datetime.now(timezone.utc))
    if not restriction:
        return None
    limited = _limited_response(
        db,
        conversation,
        seconds=remaining,
        newly_limited=False,
    )
    return {
        "reply": limited["reply"],
        "simulated": True,
        "stored": False,
        "limited": True,
        "retry_after_seconds": remaining,
    }
