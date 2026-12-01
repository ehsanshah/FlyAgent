import hashlib
from datetime import date

from app.ports import OCRResult, PaymentResult


class SimulatedPaymentAdapter:
    def charge(self, *, booking_id: int, amount_irr: int, idempotency_key: str) -> PaymentResult:
        digest = hashlib.sha256(f"{booking_id}:{amount_irr}:{idempotency_key}".encode()).hexdigest()[:8]
        return PaymentResult(succeeded=True, provider_reference=f"FT-{digest.upper()}")


class SimulatedOCRAdapter:
    def extract(self, *, document_type: str, file_bytes: bytes) -> OCRResult:
        if document_type not in {"national_id", "passport"}:
            raise ValueError("Unsupported document type")
        # Demo output only. Bytes are deliberately ignored and never persisted.
        return OCRResult(
            first_name="نام آزمایشی",
            last_name="نام خانوادگی آزمایشی",
            document_type=document_type,
            document_number="0000000000" if document_type == "national_id" else "TEST0000",
            birth_date=date(2000, 1, 1),
        )
