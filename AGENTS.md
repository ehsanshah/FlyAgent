# FlyAgent MVP — Codex Instructions

## Product goal

Build a mobile-first AI travel booking demo for FlyToday. The demo must let a test user log in, describe a trip in Persian, review seeded flight and hotel options, choose saved or new passengers, review an invoice, and complete a simulated payment.

## Fixed MVP decisions

- Frontend: React 19, TypeScript, Vite, mobile-first layout with a centered `430px` shell on desktop.
- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2.
- Database: SQLite. Treat seeded travel inventory as a mock provider behind `InventoryPort`; never let UI or use cases query it directly.
- Authentication: test-only OTP. The development code is `123456` and must never be presented as production-ready.
- AI: deterministic Persian conversation flow must always work. Claude is an optional server-side adapter enabled only when `ANTHROPIC_API_KEY` exists.
- OCR and payment: simulated adapters for the MVP. Never claim that real identity verification or a real charge occurred.
- Language: Persian UI with RTL. Code, identifiers, API fields, and logs remain English.
- Security: no API keys or sensitive document images in the frontend, repository, logs, or AI prompts.

## Architecture boundaries

```text
frontend -> REST API -> application services -> repositories -> SQLite
                         |       |       |
                         |       |       +-> payment simulator
                         |       +----------> OCR simulator
                         +------------------> agent adapter (deterministic/Claude)
```

- Routers validate HTTP input and map errors; they do not contain business rules.
- Services own booking, pricing, passenger, and conversation rules.
- Repositories own persistence queries.
- Adapters isolate Claude, OCR, FlyToday inventory, OTP, and payment providers.
- A production integration must implement the existing port and pass its contract tests; it must not fork the booking flow.
- Domain models must not import FastAPI.

## Required user flow

1. Request OTP with a mobile number.
2. Verify `123456` and receive a bearer token.
3. Open the home screen and choose “رزرو با ایجنت هوش مصنوعی”.
4. Enter a conversational request.
5. Ask only for missing trip fields: origin, destination, departure, return/check-out, travelers.
6. Search seeded inventory and show no more than three options of each type.
7. Revalidate price and capacity before creating a draft booking.
8. Select saved passengers or enter a new passenger manually. OCR is a clearly labeled simulator.
9. Show invoice, cancellation warning, and exact payable total.
10. Simulate payment idempotently and return a tracking code.

## Booking states

Only allow these transitions:

```text
DRAFT -> PENDING_PAYMENT -> PAID
DRAFT -> CANCELLED
PENDING_PAYMENT -> PAYMENT_FAILED | PAID | CANCELLED
```

Never mutate a `PAID` or `CANCELLED` booking. Payment requests require an idempotency key.

## Data and privacy rules

- Store the minimum passenger fields needed for the demo.
- Never store uploaded identity document bytes after simulated extraction.
- Redact phone numbers, national IDs, passport numbers, tokens, and API keys in logs.
- Do not send identity values, document images, payment values, or authentication tokens to Claude.
- Use Decimal-compatible integer amounts in IRR; never use binary floats for money.

## API conventions

- Prefix all routes with `/api/v1`.
- Return structured errors: `{ "error": { "code": "...", "message": "...", "details": {} } }`.
- Accept and return ISO-8601 dates.
- Use bearer tokens for protected endpoints.
- Generate an OpenAPI schema from FastAPI and keep frontend types aligned with it.

## Implementation workflow

For every change:

1. Read `docs/PRD.md` and the nearest relevant code.
2. Make the smallest coherent vertical slice.
3. Add or update backend tests for business rules.
4. Run backend tests and frontend type-check/build.
5. Update `README.md` only when setup or behavior changed.
6. Do not silently expand scope beyond the MVP.

## Definition of done

- A new developer can start the full demo from the README.
- The happy path works without external API keys.
- Invalid state transitions, over-capacity booking, changed prices, duplicate payment, and unauthorized access have tests.
- Backend tests pass.
- Frontend TypeScript check and production build pass.
- No secret is committed and `.env.example` contains placeholders only.

