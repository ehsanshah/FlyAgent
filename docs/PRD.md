# FlyAgent MVP PRD

Version: 0.1  
Status: implementation baseline  
Audience: product, backend, frontend, QA, and AI engineering

## 1. Problem

Traditional travel search forces users to understand multiple forms and filters. FlyAgent should convert an informal Persian request into a guided booking path while preserving explicit user confirmation for every irreversible step.

## 2. MVP outcome

A test user can complete a simulated combined flight/hotel booking in one responsive web app. The MVP proves the conversation, inventory, passenger, invoice, and payment handoffs. It does not prove production OTP, live FlyToday inventory, production identity verification/KYC, or real payment.

## 3. Personas

- Primary: an existing mobile FlyToday customer who wants a faster booking path.
- Secondary: a product or engineering reviewer evaluating the end-to-end concept.

## 4. In scope

- Test OTP login and bearer session.
- Home entry widget.
- Persian RTL chat.
- Optional Persian voice input with automatic chat submission after transcription.
- Missing-field clarification.
- Independent seeded flight-only, hotel-only, and explicit flight-plus-hotel search.
- Saved passenger selection and manual passenger entry.
- Local Tesseract extraction from national-card or passport images, requiring user review and confirmation.
- Two warnings followed by a ten-minute account-wide chat restriction on the third off-topic, context-free price, or nonsense input.
- One-way flight requests without a return date.
- Draft booking, invoice, price/capacity revalidation, and simulated payment.
- Conversation and booking persistence in SQLite.

## 5. Out of scope

- Real SMS, live supplier APIs, ticket issuance, voucher issuance, refunds, production KYC/identity verification, managed OCR providers, and real payment.
- Multi-city flights, rooms with multiple rate plans, loyalty points, discount codes, and admin panels.
- Storing identity document images.

## 6. Functional requirements

| ID | Requirement | Acceptance criterion |
| --- | --- | --- |
| AUTH-01 | Request a test OTP | Valid Iranian-style mobile input receives a generic success response. In development only, the response identifies `123456` as the test code. |
| AUTH-02 | Verify OTP | `123456` creates or loads a user and returns a bearer token. Other codes fail. |
| CHAT-01 | Understand a trip request | The conversation stores text and extracts supported cities, ISO dates, and traveler count when present. |
| CHAT-02 | Clarify missing data | The agent asks one concise question for the next missing required field. |
| CHAT-03 | Keep chat travel-only | The first two off-topic, generic ticket-price, or nonsense inputs return warnings without calling the LLM. The third starts an account-wide 10-minute restriction and directs the user to the main FlyToday site. A valid trip request clears warnings. |
| CHAT-04 | Accept contextual uncertainty | `نمی‌دونم` in response to a missing-field question is not counted as off-topic. For return preferences and dates, the reply explains how to continue with only an outbound flight. |
| VOICE-01 | Dictate a Persian request | On a secure origin, modern browsers record through `MediaRecorder` and call an authenticated endpoint with `fa-IR`. Local Whisper is the default; a configured OpenAI adapter is disclosed in the composer before recording. One tap starts recording and a second ends it. A successful transcript goes directly into the chat. Browsers without recording support may use native Web Speech. |
| SEARCH-00 | Select a travel service | The conversation distinguishes flight-only, hotel-only, and explicit flight-plus-hotel requests. A flight-only response never contains hotels, and a hotel-only response never contains flights. |
| SEARCH-04 | Search one-way flights | When the return preference is unspecified, a flight-only search first asks whether a return ticket is wanted. `یک‌طرفه`, `نه` as an answer to that question, or `برگشت لازم ندارم` skips the return date. An affirmative answer asks for the return date if missing. |
| SEARCH-07 | Search round-trip flights | The chat shows outbound and reverse-route return options separately and requires one selection in each direction. Same-day returns depart after the outbound flight. The invoice and payment use both legs' revalidated totals. |
| SEARCH-01 | Search flights | Search filters origin, destination, date, and available capacity. |
| SEARCH-02 | Search hotels | Hotel-only chat collects city, check-in, number of nights (or explicit check-out), and guests. It derives check-out from check-in plus nights and uses the dates for the invoice. |
| SEARCH-03 | Limit choices | The chat shows at most three ranked flight and hotel cards. |
| SEARCH-06 | Refine a choice | The user can ask for cheaper, pricier, or alternative options in the current search. Comparisons use the selected card (or first result), keep the same travel dates and party, and preserve the other selected service in a bundle. |
| SEARCH-05 | Explain empty flight inventory | When the requested day has no matching flight, the response names that date and clearly says no flight was found before suggesting alternatives. |
| BOOK-01 | Create a draft | The backend rechecks current price and availability and saves flight names, numbers and times and the selected hotel name in the invoice itinerary. |
| PAX-01 | Use a saved passenger | A user can list and attach only their own saved passengers. |
| PAX-02 | Enter manually | Required identity fields depend on domestic vs international travel, and birth date is selected with Persian-calendar day, month, and year controls. |
| OCR-01 | Extract document fields locally | Tesseract reads Persian/English fields locally. The result is editable, requires explicit confirmation, and is labeled as local OCR—not identity verification. Temporary image bytes are deleted after every success or failure and are never sent to the LLM. |
| PAY-01 | Pay once | A simulated payment uses an idempotency key and returns the same result on retry. |
| PAY-02 | Return proof | Successful payment marks the booking paid and returns a tracking code. |

## 7. Conversation slots

| Slot | Flight | Hotel | Notes |
| --- | --- | --- | --- |
| service type | required | required | `flight`, `hotel`, or explicit `bundle`. |
| origin | required | optional | Supported MVP cities: تهران، مشهد، شیراز، کیش |
| destination/city | required | required | Hotel city defaults to flight destination. |
| departure/check-in | required | required | ISO date internally. |
| return/check-out | optional | required | Must be after start date. Hotel-only chat accepts a night count instead of an explicit check-out date. |
| travelers/guests | required | required | MVP range 1–6. |

## 8. Core entities

- User and Session
- Flight and Hotel
- SavedPassenger
- Conversation (including service type), Message, ChatViolation, and ChatRestriction
- Booking and BookingPassenger
- PaymentAttempt

Money is stored as integer IRR. Booking snapshots preserve selected names, dates, and prices so later inventory changes do not rewrite historical invoices.

## 9. Non-functional requirements

- Mobile viewport is the primary QA target; desktop centers a maximum-width 430px shell.
- Typical local API responses should complete under 500 ms excluding Claude.
- All write endpoints validate ownership.
- Payment is idempotent.
- The demo remains usable when Claude is unavailable.
- Logs contain no raw secrets or identity values.
- Voice input shows sound feedback while recording and submits only a successful final transcript. Canceling, leaving chat, or becoming restricted stops capture and discards pending transcription results.
- Voice capture starts only from a direct user action. The production origin explicitly allows `microphone=(self)`, accepts at most 45 seconds/8 MB per recording, and never stores audio or sends it to Claude.

## 10. Production replacement map

| MVP adapter | Production replacement |
| --- | --- |
| Fixed OTP | FlyToday SMS/identity service |
| SQLite inventory | Flight/hotel supplier gateway |
| Deterministic agent | Claude tool-use orchestrator with policy guardrails |
| Local Tesseract OCR | Approved domestic OCR/KYC service |
| Local faster-whisper STT or optional OpenAI file transcription | Configure an approved speech-to-text provider behind the same port |
| Payment simulator | FlyToday payment orchestration |

All MVP providers are replaceable adapters. UI and booking use cases depend on stable interfaces, not SQLite rows or mock response shapes. A later FlyToday API integration must map live responses into those same contracts.
