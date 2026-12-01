import os
import subprocess
from types import SimpleNamespace

import pytest

from app import dependencies
from app.adapters.tesseract_ocr import TesseractOCRAdapter
from app.dependencies import get_ocr_provider
from app.services.persian_dates import jalali_to_gregorian


def test_tesseract_national_card_extracts_fields_and_deletes_temporary_image(monkeypatch):
    observed_path: list[str] = []

    def fake_run(command, **_kwargs):
        observed_path.append(command[1])
        assert os.path.exists(command[1])
        with open(command[1], "rb") as image_file:
            assert image_file.read() == b"temporary-national-card"
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=(
                "نام: احسان\n"
                "نام خانوادگی: شاهبختی\n"
                "شماره ملی: 0012345678\n"
                "تاریخ تولد: 1370/01/02\n"
            ),
            stderr="",
        )

    monkeypatch.setattr("app.adapters.tesseract_ocr.subprocess.run", fake_run)
    result = TesseractOCRAdapter().extract(
        document_type="national_id",
        file_bytes=b"temporary-national-card",
    )

    assert result.first_name == "احسان"
    assert result.last_name == "شاهبختی"
    assert result.document_number == "0012345678"
    assert result.birth_date == jalali_to_gregorian(1370, 1, 2)
    assert result.simulated is False
    assert observed_path and not os.path.exists(observed_path[0])


def test_tesseract_passport_reads_machine_readable_zone(monkeypatch):
    first_line = "P<IRNDOE<<JOHN<<<<<<<<<<<<<<<<<<<<<<<<<<<<"
    second_line = "A12345678" + "0" + "IRN" + "900101" + "0M3001010<<<<<<<<<<<<<<00"

    monkeypatch.setattr(
        "app.adapters.tesseract_ocr.subprocess.run",
        lambda command, **_kwargs: subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=f"{first_line}\n{second_line}\n",
            stderr="",
        ),
    )

    result = TesseractOCRAdapter(languages="eng").extract(
        document_type="passport",
        file_bytes=b"passport-image",
    )

    assert result.first_name == "John"
    assert result.last_name == "Doe"
    assert result.document_number == "A12345678"
    assert result.birth_date.isoformat() == "1990-01-01"
    assert result.simulated is False


def test_tesseract_deletes_temporary_image_when_extraction_fails(monkeypatch):
    observed_path: list[str] = []

    def fake_run(command, **_kwargs):
        observed_path.append(command[1])
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout="متن ناخوانا",
            stderr="",
        )

    monkeypatch.setattr("app.adapters.tesseract_ocr.subprocess.run", fake_run)

    with pytest.raises(ValueError, match="خوانده نشد"):
        TesseractOCRAdapter().extract(
            document_type="national_id",
            file_bytes=b"unreadable-image",
        )

    assert observed_path and not os.path.exists(observed_path[0])


def test_ocr_dependency_selects_local_tesseract_adapter(monkeypatch):
    monkeypatch.setattr(
        dependencies,
        "get_settings",
        lambda: SimpleNamespace(
            ocr_provider="tesseract",
            ocr_tesseract_languages="fas+eng",
            ocr_timeout_seconds=12,
        ),
    )

    provider = get_ocr_provider()

    assert isinstance(provider, TesseractOCRAdapter)
    assert provider.languages == "fas+eng"
    assert provider.timeout_seconds == 12
