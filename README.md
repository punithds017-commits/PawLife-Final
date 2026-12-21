# PawLife

PawLife connects pet owners, veterinary hospitals, service professionals and administrators in one Flask application. It uses SQLite, server-rendered Jinja templates and local CSS and JavaScript. No separate frontend build is required.

- Manage pet profiles, health records, visits, vaccination reminders and blood requests.
- Find emergency help through verified hospital contacts and location-aware listings.
- Shop with a persistent cart, wishlist, addresses, discounts and order history. Cash on delivery and five **simulated** QR options are available. No bank transfers are made.
- Ask PawLife AI about care, appointments, orders and products using offline FAQs or optional Gemini.
- Review provider applications, manage inventory and control emergency contacts through the admin dashboard.

[Dashboard and checkout screenshots](UPGRADE.md) · [Product image review list](screenshots/manifest.csv)

## Quick start

From the repository root, use Python 3.12. Keep your existing .env and SQLite database if upgrading. Before starting a new version, stop other writers and back up the database. Startup applies migrations automatically.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe app.py
```

### macOS and Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
test -e .env || cp .env.example .env
.venv/bin/python app.py
```

Open [PawLife](http://127.0.0.1:5000/login). Owners use /dashboard, and approved providers and admins use /care. Use /register for a new owner or provider. Set PAWLIFE_DB to the same absolute file on every launch if your data lives outside the repository. With no override, the server uses pawlife.db beside app.py. To restart, stop the foreground server with Ctrl+C and repeat the last command for your platform.

The commands below assume an activated environment. In PowerShell use `.\.venv\Scripts\Activate.ps1` and on macOS or Linux use `source .venv/bin/activate`.

### Checkout and emergency support

Sign in as an owner and open /cart after adding a product. Adjust quantities and apply PAW10, then use Proceed to Checkout. Choose a saved address or enter name, ten-digit phone, house, street, optional landmark, city, state and six-digit PIN. Addresses are saved only when Save Address is checked on order submission. Existing order address text is prefilled when there are no structured addresses. Delivery is free. The six payment cards use the same order summary. Selecting COD enables paw points where available. The optional delivery locator sends coordinates to OpenStreetMap Nominatim after browser permission. Manual entry works without it.

The admin dashboard at /care#emergencyContacts manages contacts. Select an approved hospital, set city and phone, add hours if known and verify independently before enabling. The hospital must opt in to emergencies. No phone numbers are seeded. Owners see verified entries matched by locality, then distance when coordinates are known. The /emergency page can sort distances locally with geolocation permission. Directions open Google Maps. Hours are supplied by administrators and do not indicate real-time availability. Emergency numbers and hospital changes should be reviewed periodically.

## Catalogue and migrations

Open http://127.0.0.1:5000/login and sign in. New users can register. Flask startup runs migrations automatically, including when invoking CLI commands. Stop writes and back up the database with SQLite backup before upgrading an existing installation. Check the migration on a copy first. Restore that backup with the previous version to roll back. The additive migration extends products and orders, adds basket, lines and reviews, and indexes transaction and checkout identifiers. Existing orders retain their data and start with unverified payment history. Use `python -m flask --app app seed-shop` to re-run the catalogue seed explicitly. The 64 illustrative variants in catalogue.txt seed by SKU and name without refreshing existing stock. Check demo prices, brands, stock and variants before selling.

Generate a photo review list with `python -m flask --app app photo-manifest > photos.csv`. Existing unverified image URLs remain in storage and are hidden from shoppers. After verifying matching packaging and permission, an operator can run `python -m flask --app app product-photo 22 pack.jpg --source "Supplier catalogue URL" --licence "Permission reference"` using the actual product ID. This creates a local WebP. Operator files under static/products must be retained across deployments. The landing and login photograph comes from the existing [dog image](https://images.unsplash.com/photo-1517849845537-4d257902454a) and is separate from product photography.

### Checkout and operations

PAW10 deducts 10 percent. Points apply to COD up to 20 percent. The last delivery address is editable on checkout. Customers can reopen pending simulations from My orders. Record dispatch with `python -m flask --app app dispatch 1 shipped` and then `python -m flask --app app dispatch 1 delivered`. Use actual order IDs. These are manual updates with no courier integration. COD collection must be reconciled separately.

### Internal QR simulation

No payment credentials, bank account, UPI ID or payment app are used. Select UPI QR Code, Google Pay, PhonePe, Paytm or BHIM UPI in the cart. All five choices use the same internal simulation. Place the order, review the amount, then choose **Simulate scan**. Complete the simulation or test failure. A camera can open the QR URL if the server is reachable and the browser is signed in as the order owner. A phone cannot access your PC through 127.0.0.1. Use the internal button for localhost.

The QR library creates a PNG in memory. The link only opens a confirmation screen. A CSRF-protected POST checks ownership, the active token, five-minute expiry, stored item totals and inventory. Regeneration rotates the token. Failed and expired attempts can be retried. Cancelled and completed orders are terminal. My orders shows the current state and a downloadable text receipt. No real payment will be collected.

The simulations table records one current attempt per order, a unique reference, token, expiry and completion time. A pending row past its expiry reads as expired. The orders payment field remains simulation and the financial transaction ID stays empty. These orders never enter fulfilment, sales rankings or verified buyer reviews. Simulation completion consumes inventory once in the configured database. Use an isolated database for training. No money or payment app interaction is involved.

### Account persistence

Use the same absolute PAWLIFE_DB path across restarts. Leave it unset to use pawlife.db beside app.py. The application stores a generated fallback signing secret in app_settings for local use if SECRET_KEY is unset or the example placeholder. For production set a distinct stable SECRET_KEY shared by workers and protect database backups. Changing secrets invalidates existing cookies. Remember me sets a 30-day HttpOnly SameSite=Lax cookie. Without it the browser uses a session cookie. Use HTTPS_ONLY=1 with HTTPS. Logout signs out all sessions for the account. Password changes and suspension revoke old sessions. Role and approval state are checked against SQLite on every request. There is one role per account.

For recovery, submit /forgot, independently verify identity with an operator and use `python -m flask --app app reset-password person@example.org` within 30 minutes. The operator enters the replacement password at a hidden prompt. The user should change it in Profile immediately. There is no automatic email service. Provider drafts retain text only. Submitted images remain stored until replaced.

Set GEMINI_API_KEY and GEMINI_MODEL on the server for language support. Try "shop cat food", "my appointments", "my pet vaccinations" and "my orders" for local read-only lookups. Those commands reply in English. AI advice cannot book appointments. Keep personal information out of hosted chat.

### Verification and hosting

```powershell
python -m pytest tests -q
python -m pip install playwright
python tests/browser_upgrade.py
python tests/browser_persistence.py
python -m pytest tests/browser_live.py tests/browser_gemini.py -q
```

The browser script uses installed Chrome and an isolated database. It regenerates screenshots and a sample image manifest. For staging install Waitress, set HTTPS_ONLY=1 behind an HTTPS reverse proxy, use persistent private SQLite storage, and run `waitress-serve --listen=127.0.0.1:8080 app:app`. Apply proxy rate limits and request size limits. Review access controls, privacy, backups, catalogue licensing and simulation inventory isolation before launch.

## First launch and migration

Stop any older server and back up the database before deploying. The first import of app.py applies additive changes and refreshes the derived hospital registry. Existing roles are retained. Accounts predating role support default to owner. Existing pets retain their IDs. Old open donations appear in Care with an option to check for hospitals. Older registration dates stay unknown. Tests use disposable databases.

Set SECRET_KEY to a private random value shared by all workers. The development fallback is stored in the database and persists across restarts. Set HTTPS_ONLY=1 behind HTTPS. PAWLIFE_DB optionally selects another SQLite file. HOSPITAL_RADIUS_KM defaults to 10. All booking times use server local time. Event times are UTC.

Create a platform administrator from the project directory using an unused email. The command prompts for a password.

    python -m flask --app app create-admin admin@example.org

1. Register as a hospital or professional. Complete My profile with contact details, coordinates, qualifications and a verification image. Use JPEG, PNG or WebP for all uploads. Hospital emergency coverage requires opting in.
2. Sign in as administrator in a different browser profile. Review each applicant's evidence independently before approving. Refresh the provider dashboard after approval. Register clinicians and slots, or create professional listings with comma-separated species and set unavailable days.
3. Register as an owner, enter coordinates manually or grant browser location access, and add a pet. A pet with no coordinates follows the owner. Locality alone does not determine distance. The dashboard lists verified nearby hospitals. Owners opt in separately to medical records, contact sharing and donor availability. Registry links alone do not establish patient status.
4. Open Care & services. Choose a category and submit details. Medical and professional requests use the current request location, then pet, then owner. Independent resource requests go to other approved hospitals. Recipients see request details and attachments, so include only details intended for them. Check the timeline for responses. For emergencies contact veterinary emergency services directly.
5. For blood requests the donation board also shows species, blood type, urgency, locality and clinic. Potential donors need availability and owner-reported clearance. A primary hospital records veterinary eligibility and compatibility review before the requester confirms donation. Confirmation awards 50 Paw Points once. A species and blood label match cannot establish compatibility.
6. For professional work, choose a provider or broadcast. Confirm an offer after reviewing its time and quote. After the professional finishes, confirm completion and optionally review. Estimates do not represent collected payments.
7. Checkout records cash-on-delivery orders and supports redeeming points. Prescription requests go through the hospital workflow. Internal QR simulation and operator-managed shipping are described above.

See IMPLEMENTATION_PLAN.md for scope and outstanding rollout work.

## AI features

### Gemini setup

Use a **free-tier project with billing disabled** in [Google AI Studio](https://aistudio.google.com/apikey).
Install requirements in Python 3.12. On Windows from the project directory run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Edit the ignored `.env` beside `app.py`. Preserve any other keys. Set
`GEMINI_API_KEY` to your key and `GEMINI_MODEL=gemini-3.1-flash-lite`.
Existing process variables take precedence. Restart with
`.\.venv\Scripts\python app.py` and open http://127.0.0.1:5000.
Flask serves the Jinja templates and static assets directly. There is no frontend build step.

The [model](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite)
accepts text and images. The other allowed model is gemini-3.5-flash-lite.
Check [free availability](https://ai.google.dev/gemini-api/docs/pricing) for your project.
PawLife cannot determine the billing status of an arbitrary key. It never enables billing,
tries another provider on errors or retries a 429. Wait for quota reset. Each process
limits chat and images per user per minute. Transient failures get up to two retries
with backoff and 25-second SDK timeouts. Output is capped at 2048 tokens.

Choose Auto Detect, English or ಕನ್ನಡ on either AI page. The browser remembers your choice.
Auto asks Gemini to use Kannada script for Kannada, mixed or Kanglish questions.
Chat sends up to six recent messages, the question and selected species. Chat history is
saved in your account. On Photo health check, upload a JPEG, PNG or WebP, paste an image,
take a photo or explicitly share a screen for one frame on HTTPS or localhost where supported.
For reports or prescriptions upload a readable screenshot. Check the preview, add a question,
give consent and submit. Only screening metadata is saved by default. Google may use free-tier
inputs and outputs for product improvement. Remove personal and sensitive information.
Confirm extracted text with the original and consult a vet for medical decisions.

### Original English tools

Without a key, select the original tools checkbox to use the existing configuration.
Leave other hosted provider variables unset for local operation. The included demo
classifier is unsuitable for medical decisions. The following details describe this mode.

### AI assistant (`/ai/assistant`)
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
- `app.py` handles accounts, pets, donations and initializes commerce.py for shopping. `network.py` contains migrations, hospital association, care requests and booking workflows.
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
- Gemini is instructed to include a veterinary disclaimer.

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

Run `python -m pytest tests -q` for the isolated suite. Gemini SDK requests are intercepted locally in tests. Run `python -m pytest tests/browser_gemini.py -q` with Playwright and Chrome for mobile checks. For the optional browser check, install Playwright in the test environment with `python -m pip install playwright` and use installed Chrome. Run `python -m pytest tests/browser_live.py -q -s`. Set LOCAL_LLM_ENABLED=0 for the lightweight test configuration. Browser tests use disposable users on a loopback server.
