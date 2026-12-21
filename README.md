# PawLife

PawLife connects owners, veterinary hospitals and independent professionals in one Flask and SQLite application.

## Merchant checkout and local QR demo

Run Python 3.12 with the updated requirements installed. Stop workers and back up the SQLite database before the first upgrade. The migration adds payment environment, instrument, currency, verification, QR reference, expiry-related display data, included tax, shipping and audit fields on orders. A unique QR index prevents sharing the same QR reference across purchases. Historical orders keep the legacy environment and are excluded from live metrics. Reconcile outstanding legacy payments separately before switching deployments. The automatic database snapshot now checks orders.qr_id.

### Try without credentials

1. Use an isolated development database, install with `python -m pip install -r requirements.txt`, then run `python app.py` at http://127.0.0.1:5000. Sign in as an owner, add an item and open Cart. Enter a delivery address, Indian mobile number, state and PIN. Select **Demo QR simulator** and click Simulate.
2. The PNG encodes plain text with a demo order number, INR amount and demo transaction ID. A camera can read this text. It cannot transfer funds or open a payment app. Choose success, failure, pending or cancellation inside the dialog. Failed, cancelled and expired attempts can generate a new demo transaction. Demo codes expire after five minutes. Demo results stay in demo_payments and demo_history. They never issue invoices, consume inventory, redeem points, clear carts or count as payments.
3. Simulation requires the local app.py entry point, loopback host and peer, PAWLIFE_ENV=development, PAWLIFE_SIMULATOR=1, PAWLIFE_DEMO=1 and RAZORPAY_MODE=test. The local development defaults enable this without a .env. WSGI imports leave it disabled. In every deployment set PAWLIFE_ENV=production and PAWLIFE_SIMULATOR=0. Never proxy the development server. A configured merchant QR replaces the local demo option for eligible baskets.

### Configure a merchant

Follow the Razorpay operator runbook below with a test account, tracked inventory and a separate HTTPS webhook secret. RAZORPAY_METHODS is a comma-separated list drawn from upi,card,netbanking,wallet. Only list methods enabled on your account. An empty setting delegates available instruments to Standard Checkout. The provider controls mobile UPI intent, app availability, supported issuers and card networks. No card numbers, CVVs or UPI PINs enter PawLife.

Enable RAZORPAY_QR_ENABLED=1 only after Razorpay enables the QR API on the specific account and environment. Also subscribe to qr_code.credited. Use a reservation lifetime between 3 and 120 minutes. A single-use upi_qr has a fixed amount in paise, merchant notes and a provider close_by deadline. Its provider QR ID is the reference for the internal order. Standard Checkout uses a Razorpay order ID instead. Never generate personal UPI links. Signed QR credit notifications and server-side payment queries scoped to that QR must match the amount, currency, UPI instrument and captured state. The page polls the internal status every three seconds and checks the provider approximately every twelve seconds while pending. Closing the dialog alone leaves the order pending. Cancellation attempts provider QR closure first. Failed, cancelled or expired payments return to checkout for a new reservation and QR after review. Check late captures marked Review required before retrying fulfilment.

PAWLIFE_DELIVERY_INR is a fixed non-negative whole-rupee delivery charge, default zero. PAWLIFE_INCLUDED_GST_BPS is optional. Only set it after confirming one inclusive tax rate is valid for every line and delivery. The displayed tax is the included component of the discounted gross total, rounded to paise. Empty means unconfigured. Mixed rates, tax classification, carrier pricing and statutory GST invoices are outside this implementation. Document downloads use the seller settings below.

### Merchant endpoints

- GET /cart displays enabled payment cards. POST /cart checks the owner, CSRF, order token, basket, coupon, price, fees, availability and address. The server converts whole INR totals to paise. No posted grand total establishes payment.
- GET /orders and /orders/<id> provide owner history and details. GET /orders/<id>/status returns private payment state. POST /orders/<id>/verify, /check, /cancel and /retry handle signature validation, reconciliation, cancellation and retry. GET /orders/<id>/document returns the order document to its owner or a platform administrator.
- POST /payments/webhook requires a valid raw-body signature. POST /manage/orders/<id> includes admin-approved full refunds. GET /manage/payments filters by order or payment reference, UTC creation dates, environment, instrument and payment state. Summary counts follow filters. Daily and monthly revenue uses only live captures or recorded live COD collections, excluding refunded orders. Matching details are limited to the latest 200. Test orders are labelled. Local demo transactions appear separately.
- GET and POST /demo-pay/<ref> and GET /demo-pay/<ref>/image and /status are local, owner-scoped simulator routes. Never set LOCAL_SIMULATOR on deployed Flask instances.

The local app icons are sourced from the Razorpay CDN for [Google Pay](https://cdn.razorpay.com/app/googlepay.svg), [PhonePe](https://cdn.razorpay.com/app/phonepe.svg), [Paytm](https://cdn.razorpay.com/app/paytm.svg) and [BHIM](https://cdn.razorpay.com/app/bhim.svg). They identify apps and do not establish account eligibility. See [QR creation](https://razorpay.com/docs/api/qr-codes/create/), [QR payment lookup](https://razorpay.com/docs/api/qr-codes/fetch-payments/), [QR events](https://razorpay.com/docs/webhooks/qr-codes/) and [checkout display configuration](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/configure-payment-methods/sample-code/).

## Platform upgrade

This development branch adds multi-species registration, clinical logs, a storefront, order history and optional Razorpay checkout. See [the implementation checklist](UPGRADE.md) for file changes, API contracts, tests and incomplete areas. Treat this as a development build. Do not accept real orders until the operator has verified inventory, credentials, pricing, taxes, fulfilment, security and applicable rules.

## Install and run
1. Use Python 3.12 (tested on 3.12.10).
2. In this folder:
   ```
   python -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   python app.py
   ```
3. Open http://127.0.0.1:5000

The database is created at first import. Copy .env.example to .env locally and replace the secret before starting. The default demo setting keeps the original sample products with untracked inventory. Set PAWLIFE_DEMO=0 before first import for a store without those seeds. Existing untracked seed listings are deactivated in that mode. For a clean production catalogue use a separately verified database.

## First launch and migration

Stop any older server and back up the database before deploying. The first import of app.py applies additive changes and refreshes the derived hospital registry. Existing roles are retained. Accounts predating role support default to owner. Existing pets retain their IDs. Old open donations appear in Care with an option to check for hospitals. Older registration dates stay unknown. Tests use disposable databases.

Set SECRET_KEY to a private random value shared by all workers. The development fallback changes on restart. Set HTTPS_ONLY=1 behind HTTPS. PAWLIFE_DB optionally selects another SQLite file. HOSPITAL_RADIUS_KM defaults to 10. All booking times use server local time. Event times are UTC.

Create a platform administrator from the project directory using an unused email. The command prompts for a password.

    python -m flask --app app create-admin admin@example.org

1. Register as a hospital or professional. Complete My profile with contact details, coordinates, qualifications and a verification image. Use JPEG, PNG or WebP for all uploads. Hospital emergency coverage requires opting in.
2. Sign in as administrator in a different browser profile. Review each applicant's evidence independently before approving. Approval invalidates old sessions. Sign in again as the provider. Register clinicians and slots, or create professional listings with comma-separated species and set unavailable days.
3. Register as an owner, enter coordinates manually or grant browser location access, and add a pet. A pet with no coordinates follows the owner. Locality alone does not determine distance. The dashboard lists verified nearby hospitals. Owners opt in separately to medical records, contact sharing and donor availability. Registry links alone do not establish patient status.
4. Open Care & services. Choose a category and submit details. Medical and professional requests use the current request location, then pet, then owner. Independent resource requests go to other approved hospitals. Recipients see request details and attachments, so include only details intended for them. Check the timeline for responses. For emergencies contact veterinary emergency services directly.
5. For blood requests the donation board also shows species, blood type, urgency, locality and clinic. Potential donors need availability and owner-reported clearance. A primary hospital records veterinary eligibility and compatibility review before the requester confirms donation. Confirmation awards 50 Paw Points once. A species and blood label match cannot establish compatibility.
6. For professional work, choose a provider or broadcast. Confirm an offer after reviewing its time and quote. After the professional finishes, confirm completion and optionally review. Estimates do not represent collected payments.
7. Checkout records cash-on-delivery orders and supports redeeming points. Prescription requests go through the hospital workflow. Configured stores can also take Razorpay payments. Dispatch is a manual administrator workflow.

See IMPLEMENTATION_PLAN.md for scope and outstanding rollout work.

## AI features

### PawLife AI Assistant

Sign in as an owner and visit /ai/assistant. Select a pet, ask in English or Kannada, and review an optional attachment before sending. Use the camera picker on supported devices, drop a photo, paste a screenshot or capture one frame of a screen or tab. Capture needs HTTPS or localhost and browser permission. Sharing ends after capture. Use a legible image of reports, not a PDF. For a fresh visual review in a follow-up, attach the image again.

Auto Detect chooses a response language per message using Kannada script, common Romanized Kannada words and explicit requests such as "Explain in Kannada". Ambiguous spellings can be misclassified. The English and Kannada choices override detection and are saved per owner in this browser. Reopening a thread preserves each reply's original language. Kannada generation requires Gemini. If a narrative field uses the wrong script, PawLife retries once before returning an error. OCR retains the source language. Script checks cannot verify medical accuracy or fluency. The [Noto Sans Kannada font](https://github.com/google/fonts/tree/main/ofl/notosanskannada) is served locally under the included OFL license.

#### Windows setup

From the repository root, run the following in PowerShell with Python 3.12 installed.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
~~~

Set GEMINI_API_KEY in the private .env file using a [Google AI Studio key](https://aistudio.google.com/apikey). Keep keys out of Git and browser code. Set GEMINI_MODEL=gemini-helium and GEMINI_TIMEOUT=35 (seconds). Check [model support](https://ai.google.dev/gemini-api/docs/latest-model) and [the official SDK](https://ai.google.dev/gemini-api/docs/libraries) if availability changes. Preserve the existing database path and application secret. Back up the database before upgrading. The application creates the additive ai_turns table on startup.

~~~powershell
.\.venv\Scripts\python.exe app.py
~~~

Open http://127.0.0.1:5000/ai/assistant after signing in. Restart after settings change. Without a Gemini key the existing English text engine and separate screening page remain available. Provider failures are surfaced to users. A quota or service error is never interpreted as a medical result.

#### API and data handling

Use an owner session and send the page's csrf-token meta value as X-CSRF-Token on mutations. Paths below use /api/ai as the prefix.

| Method and path | Request or result |
| --- | --- |
| POST /chat | JSON or form message, optional language (auto, en or kn), pet_id and conversation_id. Omit conversation_id for a new chat. |
| POST /analyze-image or /analyze-screen | Multipart image plus the same optional fields. JPEG, PNG or WebP. Defaults are 8 MB, 25 megapixels, at least 224 pixels per side. |
| GET /history | Recent conversation and legacy screening summaries |
| GET /history/chat-{id} | Owner's messages for the conversation |
| DELETE /history/chat-{id} | Delete this thread and linked messages. DELETE /history alone applies to legacy screening history. |

JSON results include reply, source, urgency and conversation_id. Gemini also returns structured analysis. Accept application/x-ndjson for progress, validated sections and a complete event or an error. PawLife buffers clinical text for safety checks. Stop cancels the browser request. In-flight provider work may still finish and incur charges.

Gemini receives the question, up to six recent messages for the selected pet by default, selected medical profile fields and any re-encoded attachment. Redact sensitive information before sending. Google handles submitted data under the account's provider terms. PawLife retains text including extracted details in SQLite until deletion. Gemini images are not saved to the project. The tab holds the last attachment for regeneration. Review provider terms, consent, retention, backup deletion, shared rate limits across workers and veterinary safety before deployment. Automated filters cannot guarantee accuracy.

#### Verification

Run python -m pytest -q tests. For the optional browser test install Playwright with python -m pip install playwright and use installed Google Chrome. Run python -m pytest -q tests/browser_ai.py. Tests simulate Gemini output, screen streams and camera file selection. For live acceptance, use a test account and synthetic data, verify both languages and a legible report, check consent and cancellation on target devices, then delete the conversation.

### Existing English chat without Gemini
- 88-entry reviewed FAQ covering dogs and cats: feeding, symptoms, vaccines, grooming, parasite control, dental care, toxic foods, behaviour, senior care, PawLife navigation, and more.
- BM25 retrieval with synonym expansion and typo tolerance — no model download needed.
- Intent handling for greetings, navigation, PawLife features (book a consultation, paw points, photo check, shop, donation).
- Symptom triage: automatically flags queries that have been going on for days as "see a vet soon".
- Per-pet context: select a pet in the chat to get personalised answers (e.g. "For Max (dog): …").
- Safety rules always run first: emergency wording returns a "go to a vet now" response; medication/dose requests are blocked; model output is filtered before display.
- Optional hosted LLM: set `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` in `.env`. The offline engine is the automatic fallback if the LLM is unreachable.

### Photo health check (`/ai/image-screening`)
- Validates photo quality (brightness, blur) before passing it to the model.
- **Local ONNX model** (`models/pet_health.onnx`): in-process CPU inference, no second service, no network. A random-weight smoke-test model is included so the full pipeline is immediately testable.
- Falls back to a remote inference service (`IMAGE_INFERENCE_URL`) if the local model file is absent.
- Abstention threshold (default 0.60): uncertain results are reported honestly rather than guessed at.
- Emergency-sign checkboxes trigger a fixed "go to a vet now" response regardless of the model score.
- History stored per user; users can delete their own records.

**To use a real trained model:** see `training/README.md`. Summary:
1. Download a labelled dog/cat image dataset (e.g. Kaggle Dog Skin Disease, Oxford-IIIT Pet).
2. Build a manifest CSV, run `prepare_dataset.py`, then `train.py`.
3. Export: `python training/export_onnx.py` → `models/pet_health.onnx`.
4. Restart the app — the new model is loaded automatically.

### Dashboard integration
The dashboard shows an "AI tools for your pet" card with direct links for each saved pet ("Ask AI" / "Check photo"). Pet and species are pre-selected automatically.

### Run tests
```
python -m pytest tests -q
```
Tests cover safety rules, BM25 retrieval, offline chat, ONNX inference, image quality gates, auth/CSRF, rate limiting, ownership isolation, and UI integration.

## Files
- `app.py` handles accounts, pets and donations. storefront.py handles shopping and payments. platform_data.py extends SQLite and loads catalogue.json. recovery.py handles email recovery. `network.py` contains migrations, hospital association, care requests and booking workflows.
- `templates/`: pages (Jinja2) — `static/style.css`: styles, `static/css/ai.css`: AI page styles
- `ai_routes.py`: AI pages, APIs, per-user history — `config.py`: settings from environment
- `ai/`: safety rules, BM25 knowledge retrieval, prompts, knowledge base (88 entries)
- `services/chat_service.py`: offline chat engine — `services/image_service.py`: image pipeline
- `services/local_model.py`: lazy-loading ONNX inference — `services/storage_service.py`: optional image retention
- `models/`: ONNX model + metadata (smoke-test included; replace with trained model)
- `training/`: dataset prep, MobileNetV2 training, ONNX export, README
- `inference_service/`: optional separate TensorFlow microservice (not needed when using local ONNX)
- `tests/test_ai.py`: AI regression tests

## Safety design
- Emergency wording and medication/dose requests are handled by deterministic rules before any model is called.
- Model output is filtered (regex) before being shown — dosing instructions in model replies are blocked.
- Every AI API requires login plus a CSRF token.
- Users can only read or delete their own history.
- Image EXIF/GPS metadata is stripped on upload; images are discarded after the result unless `STORE_IMAGES=1`.
- Results always include a disclaimer and a link to book a vet consultation.

## Before going live
- Have a vet review `ai/knowledge_base.json` and fill in `source`, `reviewed_on` and `reviewer` fields.
- Replace the smoke-test ONNX model with a trained one (see `training/README.md`) and tune `IMAGE_MIN_SCORE` on the validation set.
- Arrange independent provider verification, review local telemedicine and prescription requirements, configure backups and retention, and test HTTPS deployment before admitting real users.

## Shared dashboard deployment

1. Stop the old workers. Make an offline backup and set PAWLIFE_DB **before** starting Flask. Relative paths now resolve beside app.py. If an older launch used a different working directory, use the absolute path to that existing file. Keep backups outside any served directory.
2. Set the same private SECRET_KEY, HOSPITAL_RADIUS_KM, server timezone and HTTPS_ONLY on all workers. Use HTTPS_ONLY=1 with HTTPS and leave it disabled for local HTTP. Install the existing requirements. Run `python -m flask --app app routes` once to initialize before starting workers. The first upgrade of a populated pre-read-status database also creates a SQLite snapshot beside it with a random .bak suffix. Secure that copy like the database.
3. Run `python app.py` locally. For multiple workers use one host and the same local SQLite file with writable WAL and SHM files. The app enables foreign keys, WAL and a 15-second lock timeout. Avoid network filesystems. Monitor lock waits and request volume before scaling.
4. Schedule `python -m flask --app app reminders` every 15 minutes with the same environment for reminders as appointments enter the next 24 hours. Bookings made inside that window trigger reminders immediately. The recipient, case and time identify duplicate reminders.
5. To restore, stop all processes and restore the snapshot to a fresh file path. Point PAWLIFE_DB to it before starting the corresponding application version. Never mix a restored file with another database's WAL files.

### Live updates and retries

Authenticated dashboard, care, pet ID, donation board and case pages fetch their own server-rendered view about every two seconds. Each GET checks the session and role again. Polling is the live transport and recovery path. There is no socket broker or public event feed. Only one fetch runs per page at once. Reconnection requests a new snapshot. The browser replaces changed main content and keeps edited forms whose markup still matches. An expired session or revoked access redirects away. Background tabs can be throttled. Full HTML reads cost more than a dedicated event stream.

Browser request forms generate a submission key. Clients posting to /new should reuse one Idempotency-Key header per logical submission and send the session CSRF field. A reused key returns the original case for that author. Unkeyed, attachment-free requests have a limited ten-second retry check before any reply. Use distinct keys for intentional repeats.

### Verify with separate browser profiles

- Sign in as an owner, an approved hospital with emergency coverage, and an approved professional in the same area. Use the registration and administrator steps above. Publish an enabled Walking listing for the pet species. Add an active veterinarian and two future slots.
- Leave both providers on /care. Register the pet and check the hospital count, owner links and notices. Submit Blood. Accept at the hospital while the owner is offline, reconnect and check assignment. Use a second consenting owner for a donor offer. Only record verification after actual veterinary testing. Confirm the donation once and check the donor balance.
- Use two additional hospitals for a linked equipment request. Verify their replies reach the initiating hospital and only a progress message reaches the owner. Test Emergency and Medicine separately with appropriate coverage and a test prescription image.
- Select a hospital and an open time for General. Accept, book, change slots and cancel. Verify both calendars and released slots. A requested time is a preference until the provider books it. Veterinary slots are point times and professional appointments use listing duration. Working-hours text is informational.
- Request Walking, offer a quote, choose a professional and confirm a proposed change. Start, finish, confirm and review. Check both calendars, notices and read counts. Quotes are estimates. Try a different account on the case URL to check denial.

Run `python -m pytest tests -q` for the isolated suite. For the optional browser check, install Playwright in the test environment with `python -m pip install playwright` and use installed Chrome. Run `python -m pytest tests/browser_live.py -q -s`. Set LOCAL_LLM_ENABLED=0 for the lightweight test configuration. Browser tests use disposable users on a loopback server.


## Store and recovery configuration

- Install the updated requirements including the official Razorpay Python SDK. Flask renders Jinja templates and serves static CSS and JavaScript directly. There is no frontend package manager or production build command. Run `python -m compileall -q app.py network.py platform_data.py storefront.py recovery.py` and `node --check static/network.js` as syntax checks.
- Set PAWLIFE_DEMO=0 for strict address, checkout token, subtotal and tracked stock checks. For local demos, the original address-and-city COD API remains compatible. The web form always asks for a ten-digit mobile number, state and six-digit PIN. Address lookup sends coordinates to OpenStreetMap only after the user selects it. Delivery eligibility is not checked against carrier coverage.
- Sign in as a platform administrator and open /manage to add species, breeds, coupons, suppliers and retail stock. One SKU represents a variant and batch. The reference catalogue does not create inventory. Configure PAWLIFE_SUPPORT_EMAIL for the footer. Set PAWLIFE_SELLER and PAWLIFE_SELLER_ADDRESS to identify the seller on downloadable commercial documents. No GST invoice engine is included.
- For email recovery configure PAWLIFE_URL with the canonical HTTPS origin, SMTP_HOST, SMTP_PORT (implicit TLS, default 465), SMTP_USER, SMTP_PASSWORD and SMTP_FROM. Reset links expire after 15 minutes. Changing a password invalidates other sessions. Never commit .env. Configure rate limiting at the reverse proxy before public use.
- Use `python -m flask --app app store expire` at least once a minute on the same database to release stale reservations. RESERVATION_MINUTES defaults to 20. Use a positive integer. The existing reminders command also issues vaccination reminders from the pet due date. Job installation is external.

### Razorpay operator runbook

1. Use an isolated database and Razorpay test account. Keep RAZORPAY_MODE=test and PAWLIFE_ALLOW_LIVE=0. Set RAZORPAY_KEY_ID to the test key ID, RAZORPAY_KEY_SECRET to the corresponding secret and RAZORPAY_WEBHOOK_SECRET to a separate secret configured in the dashboard. Do not paste secrets into chat. Restart the app. Use an administrator-created product with explicit stock.
2. Enable automatic capture in the merchant dashboard. Configure the HTTPS endpoint /payments/webhook with payment.captured, payment.failed, refund.processed and refund.failed. Preserve the raw body and X-Razorpay-Signature. Return a retryable failure if the app is offline. Never exempt other routes from CSRF for this integration.
3. Log in as an owner, add a tracked product, supply delivery details, choose an enabled online method and proceed. The app saves the cart snapshot and reservation before creating a gateway order. Compare the amount in the Razorpay dashboard (INR paise) to the internal order total in rupees. Open Checkout and use only provider-approved test instruments. Check a capture, decline, cancellation, delayed webhook, signature mismatch and duplicate delivery. A dismissed popup keeps the order pending until cancellation, expiry or verification.
4. The server verifies the signature using its stored order ID, fetches the payment and checks payment ID, currency, amount and capture. Authenticated webhook events reconcile independently. The order page can query the gateway for a captured payment. Only a confirmed COD order or verified capture removes the ordered quantities. COD remains due until collection is recorded. Late captures require manual reconciliation. Never resubmit a refund after a timeout without checking the provider.
5. Request a refund from a confirmed paid order and approve from /manage only after checking return eligibility. Verify the gateway refund and internal status. Only full refunds are supported. Refund submission is distinct from processing. Reconcile stock separately after inspecting returned goods.
6. **No external transaction is verified here.** Before live enablement, complete the merchant test matrix and obtain release approval. Separate live and test databases, use live-specific credentials and webhook secret, set RAZORPAY_MODE=live, PAWLIFE_ALLOW_LIVE=1, PAWLIFE_DEMO=0, a persistent SECRET_KEY and HTTPS_ONLY=1. Restart all workers and verify the account, environment and webhook URL. Disable the live flag to stop new live gateway operations and arrange manual reconciliation of outstanding transactions before rotating credentials. Do not switch modes with pending payments.

Official integration references include [Standard Checkout](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/), [webhook validation](https://razorpay.com/docs/webhooks/validate-test/) and [normal refunds](https://razorpay.com/docs/api/refunds/create-normal/).

### Validation commands

Use an isolated environment with LOCAL_LLM_ENABLED=0 and no real merchant or SMTP credentials. Keep default demo settings for the historical fixtures. Run `python -m pytest tests -q` then `python -m pytest tests/browser_store.py tests/browser_live.py -q` with Playwright and Chrome installed. The browser suite disables external requests. The gateway tests use local signatures with SDK network calls replaced by deterministic fixtures. They do not establish live payment readiness.

### Pet store range

The store uses Dog, Cat, Cow (Cattle), Buffalo, Donkey, Horse, Pig and Other domestic animals. Clinical registration continues to support the full species list. Items linked exclusively to other species remain in storage and historical orders but are hidden from retail. The 24 additional products in shop_catalogue.py are demo listings with example INR prices. They load on startup in demo mode only. Use /manage to publish verified products and stock.
