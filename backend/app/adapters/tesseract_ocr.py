from __future__ import annotations

import os
import re
import subprocess
import tempfile
from datetime import date

from app.ports import OCRResult
from app.services.persian_dates import PERSIAN_DIGITS, jalali_to_gregorian


def _normalized_text(value: str) -> str:
    return (
        value.translate(PERSIAN_DIGITS)
        .replace("ي", "ی")
        .replace("ك", "ک")
        .replace("\u200c", " ")
    )


def _clean_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-zآ-ی\s'-]", " ", value)
    return " ".join(cleaned.split()).strip("-'")


def _value_after_label(lines: list[str], pattern: str) -> str:
    compiled = re.compile(pattern, re.IGNORECASE)
    for index, line in enumerate(lines):
        match = compiled.search(line)
        if not match:
            continue
        value = (match.groupdict().get("value") or "").strip(" :：-")
        if value:
            return value
        if index + 1 < len(lines):
            return lines[index + 1].strip(" :：-")
    return ""


def _extract_birth_date(text: str, *, prefer_jalali: bool) -> date | None:
    normalized = _normalized_text(text)
    matches = re.findall(r"(?<!\d)(\d{2,4})[./-](\d{1,2})[./-](\d{1,2})(?!\d)", normalized)
    for year_text, month_text, day_text in matches:
        year = int(year_text)
        month = int(month_text)
        day = int(day_text)
        try:
            if prefer_jalali and 1200 <= year <= 1600:
                return jalali_to_gregorian(year, month, day)
            if year >= 1900:
                return date(year, month, day)
        except ValueError:
            continue
    return None


def _mrz_date(value: str) -> date | None:
    if not re.fullmatch(r"\d{6}", value):
        return None
    year = int(value[:2])
    month = int(value[2:4])
    day = int(value[4:6])
    current_two_digit_year = date.today().year % 100
    full_year = 2000 + year if year <= current_two_digit_year else 1900 + year
    try:
        return date(full_year, month, day)
    except ValueError:
        return None


def _extract_passport_mrz(text: str) -> tuple[str, str, str, date] | None:
    lines = [re.sub(r"[^A-Z0-9<]", "", line.upper()) for line in text.splitlines()]
    lines = [line for line in lines if line]
    for index, first_line in enumerate(lines[:-1]):
        if not first_line.startswith("P<"):
            continue
        second_line = lines[index + 1]
        if len(second_line) < 19:
            continue
        name_block = first_line[5:]
        surname_block, _, given_block = name_block.partition("<<")
        last_name = " ".join(part for part in surname_block.split("<") if part).title()
        first_name = " ".join(part for part in given_block.split("<") if part).title()
        passport_number = second_line[:9].replace("<", "")
        birth_date = _mrz_date(second_line[13:19])
        if first_name and last_name and len(passport_number) >= 5 and birth_date:
            return first_name, last_name, passport_number, birth_date
    return None


def _parse_national_card(text: str) -> OCRResult:
    normalized = _normalized_text(text)
    lines = [" ".join(line.split()) for line in normalized.splitlines() if line.strip()]
    last_name = _clean_name(
        _value_after_label(
            lines,
            r"(?:نام\s*خانوادگی|نام\s*خانوادگي)\s*[:：-]?\s*(?P<value>.*)$",
        )
    )
    first_name = ""
    for index, line in enumerate(lines):
        if "نام خانوادگی" in line:
            continue
        match = re.search(r"(?:^|\s)نام\s*[:：-]?\s*(?P<value>.*)$", line)
        if match:
            first_name = _clean_name(match.group("value"))
            if not first_name and index + 1 < len(lines):
                first_name = _clean_name(lines[index + 1])
            break

    national_id = ""
    for line in lines:
        if "ملی" not in line:
            continue
        match = re.search(r"(?<!\d)(\d{10})(?!\d)", line)
        if match:
            national_id = match.group(1)
            break
    if not national_id:
        match = re.search(r"(?<!\d)(\d{10})(?!\d)", normalized)
        national_id = match.group(1) if match else ""

    birth_text = "\n".join(line for line in lines if "تولد" in line) or normalized
    birth_date = _extract_birth_date(birth_text, prefer_jalali=True)
    missing = [
        label
        for label, value in (
            ("نام", first_name),
            ("نام خانوادگی", last_name),
            ("کد ملی", national_id),
            ("تاریخ تولد", birth_date),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "بخشی از اطلاعات مدرک خوانده نشد: "
            + "، ".join(missing)
            + ". عکس را صاف، روشن و بدون بازتاب بگیرید یا اطلاعات را دستی وارد کنید."
        )
    return OCRResult(
        first_name=first_name,
        last_name=last_name,
        document_type="national_id",
        document_number=national_id,
        birth_date=birth_date,
        simulated=False,
    )


def _parse_passport(text: str) -> OCRResult:
    mrz = _extract_passport_mrz(text)
    if mrz:
        first_name, last_name, passport_number, birth_date = mrz
    else:
        normalized = _normalized_text(text)
        lines = [" ".join(line.split()) for line in normalized.splitlines() if line.strip()]
        first_name = _clean_name(
            _value_after_label(lines, r"(?:given\s*names?|نام)\s*[:：-]?\s*(?P<value>.*)$")
        )
        last_name = _clean_name(
            _value_after_label(lines, r"(?:surname|نام\s*خانوادگی)\s*[:：-]?\s*(?P<value>.*)$")
        )
        number_match = re.search(
            r"(?:passport\s*(?:no|number)?|شماره\s*پاسپورت)\s*[:：-]?\s*([A-Z0-9]{5,12})",
            normalized,
            re.IGNORECASE,
        )
        passport_number = number_match.group(1).upper() if number_match else ""
        birth_date = _extract_birth_date(normalized, prefer_jalali=False)
    missing = [
        label
        for label, value in (
            ("نام", first_name),
            ("نام خانوادگی", last_name),
            ("شماره پاسپورت", passport_number),
            ("تاریخ تولد", birth_date),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "بخشی از اطلاعات پاسپورت خوانده نشد: "
            + "، ".join(missing)
            + ". صفحه مشخصات را صاف، روشن و کامل عکس بگیرید یا اطلاعات را دستی وارد کنید."
        )
    return OCRResult(
        first_name=first_name,
        last_name=last_name,
        document_type="passport",
        document_number=passport_number,
        birth_date=birth_date,
        simulated=False,
    )


class TesseractOCRAdapter:
    """Run OCR locally; document bytes never leave the backend host."""

    def __init__(
        self,
        *,
        executable: str = "tesseract",
        languages: str = "fas+eng",
        timeout_seconds: float = 20,
    ) -> None:
        self.executable = executable
        self.languages = languages
        self.timeout_seconds = timeout_seconds

    def extract(self, *, document_type: str, file_bytes: bytes) -> OCRResult:
        if document_type not in {"national_id", "passport"}:
            raise ValueError("نوع مدرک پشتیبانی نمی‌شود")
        if not file_bytes:
            raise ValueError("فایل مدرک خالی است")

        suffix = ".jpg"
        if file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            suffix = ".png"
        elif file_bytes.startswith((b"II*\x00", b"MM\x00*")):
            suffix = ".tiff"

        path: str | None = None
        try:
            descriptor, path = tempfile.mkstemp(prefix="flyagent-ocr-", suffix=suffix)
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as image_file:
                image_file.write(file_bytes)
            completed = subprocess.run(
                [
                    self.executable,
                    path,
                    "stdout",
                    "-l",
                    self.languages,
                    "--psm",
                    "6",
                ],
                capture_output=True,
                check=False,
                encoding="utf-8",
                errors="replace",
                timeout=self.timeout_seconds,
            )
            if completed.returncode != 0:
                raise ValueError(
                    "تصویر خوانده نشد. یک عکس JPG یا PNG صاف، روشن و بدون بازتاب بارگذاری کنید."
                )
            text = completed.stdout.strip()
            if not text:
                raise ValueError("متنی در تصویر تشخیص داده نشد؛ کیفیت عکس را بهتر کنید.")
            return _parse_national_card(text) if document_type == "national_id" else _parse_passport(text)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("پردازش تصویر بیش از حد طول کشید؛ تصویر کوچک‌تری بارگذاری کنید.") from exc
        except OSError as exc:
            raise ValueError("سرویس OCR محلی در دسترس نیست.") from exc
        finally:
            if path:
                try:
                    os.unlink(path)
                except FileNotFoundError:
                    pass
