# PawLife platform upgrade checkpoint

For the subsequent merchant checkout changes and current configuration, see README.md. The following is the earlier platform checkpoint.

Base commit 47bd1f4 on master matched origin HEAD at audit. Work is on development/platform-upgrade. Use git log -1 and git diff --stat 47bd1f4..HEAD for the checkpoint ID and scope. No deployment or remote publication is part of this checkpoint.

## Audit and migration

Flask, SQLite, Jinja and vanilla JavaScript remain the application stack. The existing role, care network, medical cases, AI, shop and donation tables are reused. The old root redirected guests to login and the landing page displayed unsupported statistics. The earlier checkout accepted only Cash on Delivery and explicitly rejected other methods. There was no gateway order, signature handler, payment webhook, payment log or captured-payment check. No particular bank rejection or merchant credential fault could be diagnosed. The original cart lived only in a session and orders lacked item snapshots. Store categories were a fixed list and non-canine/feline registration required a known blood group.

Stop workers, back up SQLite, configure PAWLIFE_DB, install requirements and run python -m flask --app app routes before starting workers. See README for migration, environment, rollback and gateway steps. The automatic snapshot condition checks the new orders.qr_id column. Never rely on it as the only backup. SQLite changes run at import. Test first on a copy. Commercial operation requires disabling demo mode and reviewing existing seed listings.

platform_data.py adds product availability, stock, brand, variant, batch and expiration fields, address, checkout, coupon, reservation, payment and refund fields on orders, optional pet attributes and staff species. New tables include species, breeds, suitability, baskets, favorites, addresses, recovery, order_items, order_history, coupons, product_reviews, payment_events, suppliers, supply_orders, movements, vaccinations, lab_tests, equipment, blood_units, blood_activity, placements and applications. Unique constraints cover checkout retries, gateway identifiers, events, hospital units, reviews and active placements. The movements trigger records stock quantity changes. No original tables, source files or user records were removed. Legacy orders retain unknown payment status and may have no item lines.

## Interfaces and permissions

HTML endpoints accept standard form fields and session CSRF on writes. The signed gateway webhook alone accepts external payment JSON. Existing care and verification endpoints retain their previous role checks.

| Routes | Access and function |
| --- | --- |
| GET / and /landing | Public homepage, services, open request count and available catalogue links |
| GET /shop, /products/<id> | Guest or owner, query q, cat, species, brand, max, available, sort and page. saved=1 requires an owner |
| POST /cart/add/<id> | Guest or owner, action add, buy, plus, minus, remove. Owners can save or favorite |
| GET and POST /cart | Display basket and submit checkout. Authenticated owner submits address, city, region, phone, pin, token, subtotal, payment_method, optional use_points, coupon and saving |
| GET and POST /addresses | Owner-scoped delivery address list, preferred address, creation and editing |
| GET /orders, /orders/<id>, /orders/<id>/document | Owner history, tracking and downloadable HTML summary or commercial invoice |
| POST /orders/<id>/verify, /check, /cancel | Owner-scoped signature verification, provider reconciliation or cancellation and return request. Suffixes append to the order URL |
| POST /payments/webhook | Raw JSON verified with separate signature secret. Handles captured and failed payments and processed and failed refunds |
| POST /products/<id>/review | One rating and public review per owner after delivery |
| GET and POST /manage | Platform admin stock, product, species, breed, supplier, purchase, receive and coupon actions. GET export=orders downloads CSV |
| POST /manage/orders/<id> | Platform admin advances fulfilment, confirms COD collection or requests a full gateway refund |
| GET and POST /forgot and /reset | SMTP recovery with signed short-lived token, epoch invalidation and single-use check |
| GET and POST /adoption | Owner submission, application, selection and withdrawal. Admin moderation in /care. No legal transfer |
| POST /pet/<id> | Associated hospital with sharing consent adds visit or vaccination with batch, dates and notes |
| POST /case/<id> | Assigned hospital can log a specimen and release a diagnostic report on an active Diagnostics case |
| POST /equipment and /blood-units | Hospital-scoped assets, quarantine, screening, issue against an assigned matching request, or discard |

Professional accounts retain listings, availability, quoting and work calendars. Provider accounts have no retail administrator access. The administrator account remains CLI-created. A hospital account records staff decisions. There is no independent licensed clinician identity check.

## Progress checklist

- [x] Phase 1. Audit and baseline of 78 tests before changes.
- [x] Phase 2 checkpoint. Shared responsive theme, guest homepage, original generated family image, navigation, error states and optional contact. Existing pages inherit theme overrides.
- [x] Phases 3-5 checkpoint. Multi-species profile support and group-specific prompts, admin species and breed lists, retail taxonomy, multi-species product links, search, product details, SKU variants, wishlist, ratings, persistent carts, saved addresses, coupons, Paw Points, COD and reservation logic.
- [x] Phase 6 local integration. SDK order creation, checkout, signature checks, reconciliation, replay protection, full refund requests and gateway event handling. No external transaction verified.
- [x] Phases 7-11 checkpoint. Tracked stock, supplier purchasing, hospital equipment, vaccination and laboratory entries, blood unit log, adoption moderation, fulfilment, order documents and CSV.
- [x] Phases 12-15 checkpoint. Session and role checks, optional recovery, order and vaccination notices, tests and operator documentation.
- [ ] External configuration. Razorpay sandbox checkout, capture, signed delivery and refund on a merchant account, SMTP delivery, real logistics, scheduled reminder and expiry jobs. No secrets were provided. No live payment, refund, external email or rollout was executed.
- [ ] Store expansion. Full multi-image catalogue and licensed product assets, more animal photography, comparison, recent views, advanced variants, breed and age filters, autocomplete, saved-cart conflict handling across devices, carrier serviceability, shipping quotes, partial refunds and automated returns. Untracked legacy seeds are demonstration listings. Traffic and stock reconciliation require monitoring.
- [ ] Healthcare and operations. Full pharmacy dispensing, supplements governance, prescription validation by credentialed individuals, vaccine manufacturer and combination configuration, clinical dosing and schedules, cold chain, adverse events, blood storage controls, external lab integration, separate employee roles, branch isolation, barcode hardware, lot allocation, full supplier accounting and comprehensive report exports. The reference catalogue is drawn from the supplied brief. Entries are not medical recommendations or proof of local availability.
- [ ] Production approval. Verify veterinary protocols, permitted animal ownership and adoption processes, medicine licensing, business identity, terms, returns, privacy, retention, tax and GST requirements with qualified reviewers. No GST calculations, compliance certification or security audit. Review logs, backups, abuse prevention, potential recovery timing leakage, callback retries, refunds with unknown results, browser accessibility, load and disaster recovery. SQLite remains single-host. No paid integrations are enabled by default.
- [ ] Remaining UI. Individual redesign of every older screen, full navigation and site search, newsletter, policy pages, configurable social links and complete accessibility audit. Business policies, endorsements and statistics were not invented.

## Verification

- Final automated run with local LLM disabled passed 92 tests. Tests cover all seeded species plus an admin-created species, cart merge, stock and reservation handling, COD, signatures, wrong currency and amount, duplicate webhooks, late capture, full refund, reset token reuse, address scope, vaccine consent, blood issue, clinician qualification, adoption, laboratory privacy, supplier receipt, coupons and reviews.
- Separate Chrome run passed two scenarios. Store pages were checked for document overflow at widths 390, 820 and 1440. A guest added a product, signed in and placed a COD order. Three account contexts also exercised live care updates and offline recovery. External asset and gateway requests were blocked. No real devices or cross-browser matrix.
- Two initializations on a temporary copy preserved the compared original values in 20 tables, excluding derived registry and category tables. SQLite integrity returned ok and foreign_key_check returned no rows. The installed database was opened read-only for copying.
- Ruff E9/F on changed Python entry points and new tests, mypy with check-untyped-defs, follow-imports=skip and ignore-missing-imports on five application modules, Python compilation and node --check static/network.js passed. No standalone production bundle exists.
- Razorpay SDK 2.0.2 was tested using local fixtures. Real payment status remains unverified. The bundled AI smoke-test model has no demonstrated diagnostic validity.

## File inventory

Modified .env.example, README.md, app.py, network.py, requirements.txt and templates/admin.html, alerts.html, auth.html, base.html, cart.html, case.html, consult.html, dogs.html, extra.html, home.html, identity.html and shop.html.

Added UPGRADE.md, catalogue.json, platform_data.py, recovery.py, storefront.py, static/family.png, static/platform.css, templates/addresses.html, adoption.html, buy.html, document.html, manage.html, orders.html, problem.html, product.html, products.html, recovery.html, tests/browser_store.py and tests/test_store.py. No files removed. The old local ZIP predates this upgrade.

## Merchant and UPI checkpoint

The checkout originally displayed just COD when no credentials were present or demo stock was untracked. Standard Checkout now has selectable cards for configured gateway methods. Single-use merchant UPI codes use a separate QR provider reference. Local simulations use non-payment images and a separate ledger. See the README for setup, method flags, transaction safety and operator steps.

With LOCAL_LLM_ENABLED=0, 106 automated tests passed, including local SDK fixture tests for signature, amount, replay, QR cancellation, expiry, retries, refunds, environment separation, delivery and included tax. Both opt-in Chrome scenarios passed after waiting for the QR PNG to decode. The store test covered simulation failure, retry, simulated success and COD. The temporary migration comparison covered 42 original tables excluding derived registry and categories. Integrity and foreign key checks passed. No merchant credentials or externally approved QR capability were available. No real payment, merchant test capture, gateway delivery, live refund or settlement was performed.
