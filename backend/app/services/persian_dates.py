import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


TEHRAN_TIME_ZONE = ZoneInfo("Asia/Tehran")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
LATIN_TO_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
PERSIAN_MONTHS = (
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)
PERSIAN_WEEKDAYS = {
    0: "دوشنبه",
    1: "سه‌شنبه",
    2: "چهارشنبه",
    3: "پنجشنبه",
    4: "جمعه",
    5: "شنبه",
    6: "یکشنبه",
}
WEEKDAY_NUMBERS = {name.replace("‌", ""): number for number, name in PERSIAN_WEEKDAYS.items()}
NUMBER_WORDS = {
    "یک": 1,
    "اول": 1,
    "یکم": 1,
    "دو": 2,
    "دوم": 2,
    "سه": 3,
    "سوم": 3,
    "چهار": 4,
    "چهارم": 4,
    "پنج": 5,
    "پنجم": 5,
    "شش": 6,
    "ششم": 6,
    "هفت": 7,
    "هفتم": 7,
    "هشت": 8,
    "هشتم": 8,
    "نه": 9,
    "نهم": 9,
    "ده": 10,
    "دهم": 10,
    "یازده": 11,
    "یازدهم": 11,
    "دوازده": 12,
    "دوازدهم": 12,
    "سیزده": 13,
    "سیزدهم": 13,
    "چهارده": 14,
    "چهاردهم": 14,
    "پانزده": 15,
    "پانزدهم": 15,
    "شانزده": 16,
    "شانزدهم": 16,
    "هفده": 17,
    "هفدهم": 17,
    "هجده": 18,
    "هجدهم": 18,
    "نوزده": 19,
    "نوزدهم": 19,
    "بیست": 20,
    "بیستم": 20,
    "بیست و یک": 21,
    "بیست و یکم": 21,
    "بیست و دو": 22,
    "بیست و دوم": 22,
    "بیست و سه": 23,
    "بیست و سوم": 23,
    "بیست و چهار": 24,
    "بیست و چهارم": 24,
    "بیست و پنج": 25,
    "بیست و پنجم": 25,
    "بیست و شش": 26,
    "بیست و ششم": 26,
    "بیست و هفت": 27,
    "بیست و هفتم": 27,
    "بیست و هشت": 28,
    "بیست و هشتم": 28,
    "بیست و نه": 29,
    "بیست و نهم": 29,
    "سی": 30,
    "سی‌ام": 30,
    "سی و یک": 31,
    "سی و یکم": 31,
}


@dataclass(frozen=True)
class ParsedDate:
    value: date
    phrase: str
    position: int


def tehran_today() -> date:
    return datetime.now(TEHRAN_TIME_ZONE).date()


def gregorian_to_jalali(value: date) -> tuple[int, int, int]:
    gy = value.year
    gm = value.month
    gd = value.day
    day_offsets = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        - 80
        + gd
        + day_offsets[gm - 1]
    )
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        return jy, 1 + days // 31, 1 + days % 31
    return jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30


def _jalali_to_gregorian_unchecked(year: int, month: int, day: int) -> date:
    adjusted_year = year + 1595
    days = (
        -355668
        + (365 * adjusted_year)
        + (adjusted_year // 33) * 8
        + ((adjusted_year % 33 + 3) // 4)
        + day
    )
    days += (month - 1) * 31 if month < 7 else (month - 7) * 30 + 186
    gregorian_year = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gregorian_year += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gregorian_year += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gregorian_year += (days - 1) // 365
        days = (days - 1) % 365
    gregorian_day = days + 1
    month_lengths = [
        0,
        31,
        29 if gregorian_year % 4 == 0 and (gregorian_year % 100 != 0 or gregorian_year % 400 == 0) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ]
    gregorian_month = 1
    while gregorian_month <= 12 and gregorian_day > month_lengths[gregorian_month]:
        gregorian_day -= month_lengths[gregorian_month]
        gregorian_month += 1
    return date(gregorian_year, gregorian_month, gregorian_day)


def jalali_to_gregorian(year: int, month: int, day: int) -> date:
    if year < 1200 or year > 1600 or month < 1 or month > 12 or day < 1 or day > 31:
        raise ValueError("تاریخ شمسی معتبر نیست")
    result = _jalali_to_gregorian_unchecked(year, month, day)
    if gregorian_to_jalali(result) != (year, month, day):
        raise ValueError("تاریخ شمسی معتبر نیست")
    return result


def format_persian_date(value: date) -> str:
    year, month, day = gregorian_to_jalali(value)
    formatted = f"{PERSIAN_WEEKDAYS[value.weekday()]} {day} {PERSIAN_MONTHS[month - 1]} {year}"
    return formatted.translate(LATIN_TO_PERSIAN_DIGITS)


def format_resolution(parsed: ParsedDate) -> str:
    return f"«{parsed.phrase.strip()}» یعنی {format_persian_date(parsed.value)} در نظر گرفته شد."


def _word_pattern() -> str:
    return "|".join(re.escape(word) for word in sorted(NUMBER_WORDS, key=len, reverse=True))


def extract_dates(text: str, *, reference: date | None = None) -> list[ParsedDate]:
    reference = reference or tehran_today()
    normalized = text.translate(PERSIAN_DIGITS).replace("ي", "ی").replace("ك", "ک")
    parsed: list[ParsedDate] = []
    occupied: list[tuple[int, int]] = []

    def add(match: re.Match[str], value: date) -> None:
        if any(match.start() < end and match.end() > start for start, end in occupied):
            return
        occupied.append(match.span())
        parsed.append(ParsedDate(value=value, phrase=text[match.start() : match.end()], position=match.start()))

    numeric_pattern = re.compile(r"(?<!\d)(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})(?!\d)")
    for match in numeric_pattern.finditer(normalized):
        first, second, third = (int(part) for part in match.groups())
        try:
            if first >= 1000:
                year, month, day = first, second, third
            elif third >= 1000:
                day, month, year = first, second, third
            else:
                continue
            value = (
                jalali_to_gregorian(year, month, day)
                if 1200 <= year <= 1600
                else date(year, month, day)
            )
        except ValueError:
            continue
        add(match, value)

    month_pattern = re.compile(
        rf"(?<!\d)(\d{{1,2}}|{_word_pattern()})\s+({'|'.join(PERSIAN_MONTHS)})(?:\s+(\d{{4}}))?"
    )
    current_jalali_year, current_jalali_month, _ = gregorian_to_jalali(reference)
    for match in month_pattern.finditer(normalized):
        day_text, month_text, year_text = match.groups()
        day = int(day_text) if day_text.isdigit() else NUMBER_WORDS[day_text]
        month = PERSIAN_MONTHS.index(month_text) + 1
        year = int(year_text) if year_text else current_jalali_year
        try:
            value = jalali_to_gregorian(year, month, day)
            if not year_text and value < reference:
                value = jalali_to_gregorian(year + 1, month, day)
        except ValueError:
            continue
        add(match, value)

    this_month_pattern = re.compile(
        rf"(?<!\d)(\d{{1,2}}|{_word_pattern()})(?:ام|م)?\s+(?:این\s+ماه|ماه\s+جاری)"
    )
    for match in this_month_pattern.finditer(normalized):
        day_text = match.group(1)
        day = int(day_text) if day_text.isdigit() else NUMBER_WORDS[day_text]
        try:
            value = jalali_to_gregorian(current_jalali_year, current_jalali_month, day)
        except ValueError:
            continue
        add(match, value)

    relative_offsets = {
        "امروز": 0,
        "فردا": 1,
        "پس فردا": 2,
        "پس‌فردا": 2,
        "پس-فردا": 2,
        "هفته بعد": 7,
        "هفته آینده": 7,
    }
    relative_pattern = re.compile(
        "|".join(re.escape(term) for term in sorted(relative_offsets, key=len, reverse=True))
    )
    for match in relative_pattern.finditer(normalized):
        add(match, reference + timedelta(days=relative_offsets[match.group(0)]))

    offset_pattern = re.compile(
        rf"(?<!\d)(\d{{1,2}}|{_word_pattern()})\s+روز\s+(بعد|دیگر|دیگه)"
    )
    for match in offset_pattern.finditer(normalized):
        amount_text, relation = match.groups()
        amount = int(amount_text) if amount_text.isdigit() else NUMBER_WORDS[amount_text]
        previous = [item for item in parsed if item.position < match.start()]
        base = (
            max(previous, key=lambda item: item.position).value
            if relation == "بعد" and previous
            else reference
        )
        add(match, base + timedelta(days=amount))

    weekday_pattern = re.compile(
        r"(?<!\S)(شنبه|یک[‌ -]?شنبه|دو[‌ -]?شنبه|سه[‌ -]?شنبه|چهار[‌ -]?شنبه|پنج[‌ -]?شنبه|جمعه)(?:\s+(?:بعد|آینده))?"
    )
    for match in weekday_pattern.finditer(normalized):
        name = re.sub(r"[‌ -]", "", match.group(1))
        target_weekday = WEEKDAY_NUMBERS[name]
        distance = (target_weekday - reference.weekday()) % 7
        add(match, reference + timedelta(days=distance or 7))

    return sorted(parsed, key=lambda item: item.position)
