<div align="center">

# فلای‌ایجنت · FlyAgent

### سفر را به فارسی تعریف کنید، انتخاب‌ها را ببینید و رزرو را کامل کنید

**پرواز یک‌طرفه و رفت‌وبرگشت · هتل · گفتگوی فارسی · ورودی صوتی · پیش‌فاکتور**

[مشاهدهٔ دمو](https://flyagent.ir/) · [بک‌لاگ و شواهد داوری](docs/JURY_BACKLOG_FA.md) · [دریافت ارائهٔ فارسی](docs/FlyAgent-Jury-FA.pptx) · [نیازمندی‌های محصول](docs/PRD.md)

</div>

## یک سفر با چند جمله

> «برای پس‌فردا از تهران به کیش پرواز می‌خوام، دو نفریم.»

فلای‌ایجنت درخواست سفر را به یک مسیر قابل انتخاب تبدیل می‌کند. وقتی اطلاعاتی کم باشد، همان مورد را می‌پرسد. مسافر می‌تواند مقصدش را تغییر دهد، پرواز ارزان‌تر بخواهد، هتل دیگری انتخاب کند و پس از تأیید انتخاب‌ها، اطلاعات همراهان و پیش‌فاکتور را بررسی کند.

| گفتگوی مسافر | رفتار محصول |
| --- | --- |
| «یک طرفه» یا «برگشت لازم ندارم» | ادامه با بلیت رفت |
| «بله» در پاسخ به سؤال بلیت برگشت | پرسیدن تاریخ برگشت و نمایش دو مسیر مستقل |
| «۳ نفریم» یا انتخاب دکمهٔ «۳ نفر» | تنظیم تعداد مسافر و فرم‌های متناظر |
| «برای پس‌فردا» یا «۷ این ماه» | تفسیر تاریخ فارسی و نمایش تأیید شمسی |
| «ارزان‌تر می‌خواهم» | مقایسه با گزینهٔ مرجع همین سفر |
| «این هتل رو دوست ندارم» | پیشنهاد هتل جایگزین |
| «تأیید هست» | ورود به انتخاب مسافران پس از مشخص‌شدن گزینه‌ها |

## مسیر تجربهٔ کاربر

۱. ورود با شماره و کد آزمایشی `123456` و بازکردن دستیار از خانه.

۲. درخواست پرواز، هتل یا هر دو با متن فارسی یا صدای ضبط‌شده.

۳. تکمیل جزئیات سفر. برای هتل، تعداد شب و مهمان پرسیده می‌شود. در جست‌وجوی پرواز با نوع نامشخص، دستیار ابتدا می‌پرسد «بلیط برگشت هم می‌خواهید؟».

۴. انتخاب کارت‌های سفر. در رفت‌وبرگشت، هر مسیر انتخاب مستقل دارد. دکمه‌های تعداد، پاسخ‌های یک تا چهار نفر را مستقیم ارسال می‌کنند و امکان نوشتن «۵ نفر» هم وجود دارد.

۵. انتخاب مسافر ذخیره‌شده یا ثبت مشخصات جدید با تاریخ تولد شمسی. استخراج مدرک، نتیجهٔ قابل اصلاح و تأیید می‌دهد.

۶. بررسی پیش‌فاکتور با نام هتل، شمارهٔ پروازها، ریز هزینه و مبلغ نهایی ریالی. سامانه پیش از ساخت رزرو قیمت و ظرفیت را بازبینی می‌کند.

۷. پرداخت شبیه‌سازی‌شده، دریافت کد پیگیری و امکان ادامهٔ همان گفتگو.

## قابلیت‌های پیاده‌شده

- رابط فارسی راست‌به‌چپ با قلم IRANSans، رنگ سرمه‌ای و پوستهٔ موبایل با حداکثر عرض ۴۳۰ پیکسل.
- جست‌وجوی مستقل پرواز و هتل، سفر ترکیبی و برگشت هم‌روز با کنترل ترتیب ساعت حرکت.
- فرم مسافر متناسب با تعداد نفرات و دسترسی به مسافران ذخیره‌شدهٔ همان حساب.
- OCR محلی با Tesseract و مسیر شبیه‌ساز قابل تنظیم.
- ورودی صوتی فارسی با نشانگر ضبط، لغو و تلاش دوباره و ارسال مستقیم متن پس از پایان ضبط.
- تبدیل گفتار با faster-whisper محلی یا OpenAI سمت سرور و اعلام ارائه‌دهندهٔ خارجی پیش از ضبط.
- مفسر اختیاری Claude همراه با مسیر قطعی فارسی برای اجرای بدون کلید خارجی.
- پرداخت با کلید idempotency برای بازگرداندن نتیجهٔ یکسان در تکرار درخواست.
- Docker Compose، سلامت کانتینرها و پیکربندی Nginx برای HTTPS دامنه.

## معماری و فناوری

```text
React + TypeScript + Vite
           |
       REST /api/v1
           |
    FastAPI application services
           |
           +-- InventoryPort --> SQLite inventory adapter
           +-- AgentPort -----> deterministic / Claude
           +-- OCRPort -------> Tesseract / simulator
           +-- SpeechToTextPort -> faster-whisper / OpenAI
           +-- PaymentPort ---> payment simulator
           |
     SQLAlchemy + SQLite
```

قواعد رزرو، مسافر و گفتگو در سرویس‌های بک‌اند قرار دارند. ارائه‌دهندگان پشت قراردادهای مشخص هستند. رابط کاربری از REST استفاده می‌کند و قیمت و موجودی از مسیر `InventoryPort` به منطق رزرو می‌رسند.

| بخش | فناوری |
| --- | --- |
| رابط کاربری | React 19، TypeScript، Vite |
| API | Python 3.12، FastAPI، Pydantic 2 |
| ذخیره‌سازی | SQLAlchemy 2، SQLite |
| گفتار و متن | faster-whisper، OpenAI اختیاری، Claude اختیاری |
| اجرا | Docker Compose، Nginx، HTTPS |

## دامنهٔ نسخهٔ فعلی

این پروژه یک MVP قابل اجرا با دادهٔ موجودی محلی است. نام بعضی شرکت‌ها و هتل‌ها از کاتالوگ‌های مرجع گرفته شده، اما قیمت، برنامهٔ پرواز و ظرفیت شبیه‌سازی‌شده‌اند. ورود از OTP ثابت دمو استفاده می‌کند و پرداخت مبلغ بانکی کسر نمی‌کند. OCR به استخراج متن و بازبینی کاربر کمک می‌کند.

برای عرضه با دادهٔ واقعی، اتصال تأمین‌کننده، OTP واقعی، درگاه پرداخت و کنترل‌های نگهداری داده در بک‌لاگ مشخص شده‌اند. آزمون میکروفن و OCR روی دستگاه واقعی همچنان بخشی از ارزیابی میدانی است.

## امنیت و حریم خصوصی

کلیدهای Claude و OpenAI فقط در تنظیمات بک‌اند قرار می‌گیرند. فایل‌های محیط واقعی، دیتابیس‌ها، کلیدهای خصوصی، پوشه‌های وابستگی و خروجی ساخت از Git کنار گذاشته می‌شوند. فایل‌های نمونهٔ محیط شامل جای‌خالی تنظیمات هستند.

تصویر مدرک و فایل صوت در SQLite نگهداری نمی‌شود. استخراج OCR محلی فایل موقت را در موفقیت و خطا حذف می‌کند. پیام ارسالی به Claude پالایش می‌شود و وضعیت سفر به فیلدهای مجاز محدود است. اطلاعات رزرو شامل دادهٔ هویتی است و سیاست نگهداری و حفاظت از بکاپ باید پیش از استفادهٔ واقعی تکمیل شود.

## مستندات و ارائه

- [بک‌لاگ فارسی اولویت‌بندی‌شده](docs/JURY_BACKLOG_FA.md) شامل Epic، User Story، مسائل، UI، ریسک و برچسب‌های تفکیک.
- [ارائهٔ پاورپوینت فارسی](docs/FlyAgent-Jury-FA.pptx) با تصاویر واقعی سایت و نمونهٔ فاکتور.
- [PRD و معیارهای پذیرش](docs/PRD.md) برای دامنهٔ محصول و جریان‌های اصلی.
- تست‌های بک‌اند در [backend/tests](backend/tests) شامل مالکیت داده، ظرفیت، قیمت، پرداخت، تاریخ فارسی، OCR و گفتار.
- آخرین بررسی ثبت‌شده در مستند داوری شامل ۱۱۴ تست موفق بک‌اند و بررسی و ساخت موفق فرانت‌اند است.

## راه‌اندازی و تنظیمات توسعه

راهنمای اجرایی زیر جزئیات اجرای محلی، ارائه‌دهندگان اختیاری، تولید موجودی و استقرار Docker را پوشش می‌دهد.

## Quick start

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

API docs: <http://localhost:8000/docs>

### Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Web app: <http://localhost:5173>

Use any mobile number accepted by the form and OTP `123456`.

### Optional Claude agent adapter

The complete Persian flow remains deterministic without an external key. To enable
Claude as a server-side travel-intent interpreter and response composer, set these
values in `backend/.env`:

```dotenv
ANTHROPIC_API_KEY=replace-with-your-server-side-key
ANTHROPIC_MODEL=claude-sonnet-5-5
```

The adapter receives a sanitized travel message plus allow-listed trip state and
returns a constrained intent such as `change_destination`. Phone numbers, national
IDs, passport values, bank-card values, tokens, and API keys are redacted before
the request. Attachments, payment values, and authentication tokens are never sent.
After local inventory tools run, Claude receives only allow-listed structured trip
state and options to compose the Persian reply. Every provider error falls back to
the deterministic flow. Never put the API key in the frontend or commit
`backend/.env`.

When a user asks to change the destination, the previous flight and hotel cards are
cleared immediately. The chat asks only for the new destination, keeps the other
trip fields, and searches fresh inventory after the user supplies the city.

Persian date parsing is deterministic before inventory search. The chat accepts
Persian digits, Jalali dates such as `۱۴۰۵/۰۹/۰۴` and `۴ آذر ۱۴۰۵`, common
day-first formats, weekdays, and relative phrases such as `پس‌فردا`, `سه روز بعد`,
and `۷ این ماه`. The confirmation shown to the user is fully Persian and Jalali;
the API continues to carry ISO dates for its stable contract before querying `InventoryPort`.
The demo inventory contains rolling flight
fixtures for the next 30 days.

### Development inventory chat commands

Authenticated users can use these exact commands only while `APP_ENV=development`:

- `make data` creates an idempotent demo catalog of 100 flights (50 paired outbound
  and same-day return itineraries with varied aircraft models and seat counts) and 100 hotels
  for Mashhad, Kish, Tabriz, Kerman, and Isfahan from today through 15 days ahead.
- `list data` displays every generated flight with remaining seats and every
  generated hotel with remaining rooms.
- `remove data` removes only records generated by `make data`; records referenced
  by bookings and the base seeded inventory are preserved.

Airline and hotel names are reference names from real Iranian travel catalogs.
Flight numbers, schedules, prices, room counts, seat counts, ratings, and
availability are simulated and must not be presented as live provider data. These
commands bypass the LLM and never run in production mode.

## Passenger and invoice flow

When the chat asks for traveler count, buttons submit 1–4 travelers directly.
For other counts, the user can focus the composer and type a count such as `۵ نفر`.

After choosing the requested service, the demo loads only the signed-in user's saved passengers. Each traveler can use a saved passenger or editable manual details. A new manual passenger can optionally be saved for later use.

Flight and hotel searches are independent: an explicit flight-only request never
returns hotels, a hotel-only request never returns flights, and a combined request
requires both selections. After a completed flight-only payment, the success screen
offers hotel search as an optional cross-sell. From the passenger screen, the user can return to the same
chat without losing the conversation or current selections. Returning to the home
screen and reopening the agent also resumes the same in-memory conversation. Each
search result set remains in the chat timeline; older cards are labeled as previous
results while only the latest result set can be selected for a new booking. Asking for
`اطلاعات هتل` or `جزئیات هتل` returns the current hotel options with
amenities, remaining rooms, guest capacity, and clearly simulated prices.
While reviewing results, select a card and ask for `ارزان‌تر`, `گرون‌تر` or
`این هتل رو دوست ندارم`. The search compares with that choice and keeps the current
itinerary, including the other service in a combined booking. If no card is
selected, the first shown option is the reference. If no alternative matches, the
existing cards stay available. The payment receipt returns to the same chat with
the old cards marked as previous results.
Hotel-only chat asks for city, arrival date, nights, and guest count. It accepts
answers such as `۳`, `سه شب`, or an explicit check-out date. The check-out date
is calculated from the night count and used to price the stay. A statement about
the return trip does not switch an active hotel-only search to flights.
For flight-only searches with an unspecified return preference, the agent first
asks `بلیط برگشت هم می‌خواهید؟`. An answer such as `بله` leads to a return-date
question. The user can say `نه`, `یک‌طرفه`, `فقط رفت`, or `برگشت لازم ندارم`
to continue with a one-way flight search. `نمی‌دونم` is accepted as a contextual
answer, and a return date provided up front goes directly into the search.
For a round trip, the chat shows separate outbound and return cards. Choose one
from each direction. The invoice shows each flight's airline, number, route, time,
and fare, plus the selected hotel's name if included. The simulated payment uses
the sum of the selected services. Same-day returns must leave after the outbound
departure time.
When Claude is configured, it can also classify more conversational one-way
requests using the current trip and the field the agent just asked for.

Passenger birth dates are selected with separate Persian-calendar day, Persian
month, and year controls. The selected Jalali date is displayed with Persian digits
and converted to ISO only at the API boundary. Invalid Jalali dates are rejected
before a passenger can be confirmed.

In Docker deployments, national-card and passport images are read locally by
Tesseract (`fas+eng`). The image is written only to a permission-restricted
temporary file, deleted in `finally`, never persisted in SQLite, and never sent to
Claude. Extracted fields are editable and require explicit user confirmation. This
is text extraction for the demo, not identity verification or production KYC. Set
`OCR_PROVIDER=simulated` to retain the fixture adapter during local development.
Creating the draft invoice revalidates current price and capacity through
`InventoryPort`.

The chat composer also accepts images and PDF files up to 5 MB. Chat attachments are acknowledged as simulated, are never persisted, and are not sent to the AI adapter.

The chat composer includes optional Persian voice-to-text input (`fa-IR`). On
desktop and mobile browsers that support recording, `getUserMedia` and
`MediaRecorder` capture audio for the authenticated `/api/v1/speech/transcribe`
endpoint. The default provider runs the bundled faster-whisper `small` model locally. Browsers
without recording support can fall back to native Web Speech if available.
Recordings stop after 45 seconds and are limited to 8 MB. The local adapter
deletes its temporary files after success or failure. Audio is never stored in
SQLite or sent to Claude. Tap the microphone to start, then tap the stop button
in the same spot to send the transcript directly as a message in the current chat.
After the results appear, say or type `تأیید هست` to open passenger selection.
The app keeps selected cards and can continue with a single unambiguous option.
When several options are available, choose the desired cards before confirming.
The recording indicator shows live microphone levels for MediaRecorder or a
sound-detected signal from native speech recognition when the browser provides it.
Native recognition can also end after a pause. Canceling recording or transcription
discards the result. Any typed draft and selected attachment stay in the composer.

Microphone capture begins only from a direct click. It requires a valid HTTPS
origin (or localhost), browser permission, and the production
`Permissions-Policy: microphone=(self)` header. The UI distinguishes insecure
origin, permission denial, unsupported capture, recording failure, processing,
cancellation, and retry states. Native browser recognition may use the browser or
operating-system provider under its own privacy terms.

To use OpenAI for voice transcription, set these values in `backend/.env` for
local development or `.env.deploy` for Docker. Keep the API key server-side.

```dotenv
SPEECH_TO_TEXT_PROVIDER=openai
OPENAI_API_KEY=<your-api-key>
OPENAI_TRANSCRIPTION_MODEL=gpt-transcribe
```

Restart the backend and reload the chat after changing the provider. This mode
shows a notice before recording, validates audio duration locally, and sends
only the recording to OpenAI for transcription. The OpenAI API key is used
server-side. Account identifiers, chat history, and passenger records are not
forwarded. To switch back, set `SPEECH_TO_TEXT_PROVIDER=faster_whisper`.

The chat is limited to travel selection and booking. Gold/currency/market queries,
context-free questions such as `بلیط چنده؟`, and unrelated/nonsense input receive
two Persian warnings. A third unrelated message within the warning window creates
an account-wide 10-minute restriction. During warnings and the restriction, Claude
is not called; during the restriction, text and attachment messages are blocked.
A valid trip message clears the warning count, and route/date-specific requests
continue to work normally.

## Docker deployment

The deployment uses two containers behind one public origin:

- `frontend`: Nginx serves the compiled React app and proxies `/api/*` to the backend.
- `backend`: FastAPI is available only on the internal Docker network. SQLite data is
  persisted in the named `flyagent_data` volume. The image also contains the local
  faster-whisper `small` model used for cross-browser Persian voice fallback.

The source `.env`, local SQLite files, virtual environments, `node_modules`, and
build artifacts are excluded from Docker images.

On the server, create the deployment environment file and edit its placeholders:

```bash
cp .env.deploy.example .env.deploy
nano .env.deploy
```

At minimum set `FRONTEND_ORIGIN` to the final HTTPS domain and optionally set the
server-side `ANTHROPIC_API_KEY`. Never put this key in a frontend variable. Then run:

```bash
./scripts/deploy.sh
```

The script validates Compose configuration, builds and starts both services, and
idempotently prepares 100 same-day paired demo flights plus 100 demo hotels. The
provided `.env.deploy.example` intentionally uses `APP_ENV=development` because
this target is a public test server: OTP `123456` is shown as a test code and the
`make data`, `list data`, and `remove data` chat commands remain enabled. Change it
to `APP_ENV=production` later if those test-only controls should be hidden.

By default the app listens on port `8080`. For a host-level Nginx, Caddy, or another
TLS reverse proxy, use these deployment values and proxy the public domain to
`http://127.0.0.1:8080`:

```dotenv
BIND_ADDRESS=127.0.0.1
APP_PORT=8080
FRONTEND_ORIGIN=https://travel.example.com
```

The checked-in FlyAgent host configuration is available at
`deploy/nginx/flyagent.ir.conf`. It terminates TLS for `flyagent.ir` and
`www.flyagent.ir`, preserves the HTTP-01 challenge path, redirects all other HTTP
traffic to HTTPS, and proxies the application to the loopback-only container port.
The Let's Encrypt webroot is `/var/www/certbot`; Certbot's deploy hook at
`deploy/letsencrypt/reload-nginx.sh` validates and reloads Nginx after renewal.
Always run `nginx -t` before the initial reload and keep the Certbot systemd timer
enabled. A publicly trusted origin certificate supports Cloudflare Full (Strict)
without changing the proxied DNS records.

For a temporary direct-IP test, use `BIND_ADDRESS=0.0.0.0`, set
`FRONTEND_ORIGIN=http://SERVER_IP:8080`, and allow TCP port `8080` in the firewall.

Useful server commands:

```bash
docker compose --env-file .env.deploy ps
docker compose --env-file .env.deploy logs -f --tail=200
docker compose --env-file .env.deploy restart
docker compose --env-file .env.deploy down
```

`down` preserves the database volume. Do not use `down -v` unless permanent removal
of all demo users, conversations, passengers, and bookings is intended.

## Verification

```bash
cd backend && pytest
cd frontend && npm run check && npm run build
```

## Important demo limits

Inventory is seeded locally. OTP and payment are simulations. Docker uses local
Tesseract OCR for field extraction, but it does not verify identity; the simulator
remains available through `OCR_PROVIDER=simulated`. Claude is optional; without
`ANTHROPIC_API_KEY`, the deterministic Persian agent handles the complete happy
path.

Providers are isolated behind ports in `backend/app/ports.py`. Replacing SQLite
inventory, local OCR, or simulated payment with approved FlyToday providers does
not require changing the UI or booking use cases.
