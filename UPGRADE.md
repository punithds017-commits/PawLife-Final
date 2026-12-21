# PawLife checkout and emergency upgrade

See the [README](README.md) for installation, migrations, account recovery and operation. The checkout uses an internal simulation. Browser tests use temporary databases.

[Live guest cart](screenshots/live-cart.png) · [Cart](screenshots/cart-1440.png) · [Address](screenshots/address-1440.png) · [Mobile payment](screenshots/checkout-390.png) · [Processing](screenshots/processing.png) · [Emergency popup](screenshots/emergency.png)

Payment names use neutral wallet icons because official logo permissions were not established. The screens make no claim of affiliation. No real emergency contact was supplied. Admin verification, disabling, filtering, saved-address isolation and all five QR methods have automated coverage. An actual call, external map navigation, browser GPS and physical QR reader were not tested. No delivery ETA is invented.

## Visual review

| Platform | Previous UI | Desktop | Mobile | Dark |
|---|---|---|---|---|
| Owner | [Before](screenshots/v1-owner.png) | [After](screenshots/owner-1440.png) | [Mobile](screenshots/owner-390.png) | [Dark](screenshots/owner-dark.png) |
| Professional | [Before](screenshots/v1-professional.png) | [After](screenshots/professional-1440.png) | [Mobile](screenshots/professional-390.png) | [Dark](screenshots/professional-dark.png) |
| Hospital | [Before](screenshots/v1-hospital.png) | [After](screenshots/hospital-1440.png) | [Mobile](screenshots/hospital-390.png) | [Dark](screenshots/hospital-dark.png) |
| Admin | [Before](screenshots/v1-admin.png) | [After](screenshots/admin-1440.png) | [Mobile](screenshots/admin-390.png) | [Dark](screenshots/admin-dark.png) |

[Checkout](screenshots/checkout-1440.png) · [Mobile checkout](screenshots/checkout-390.png) · [QR](screenshots/qr-1440.png) · [Mobile QR](screenshots/qr-390.png) · [Confirmation](screenshots/confirmation.png) · [Assistant](screenshots/chat-1440.png) · [Shop](screenshots/shop-1440.png) · [Login](screenshots/login-1440.png)

Dashboard screenshots use test accounts with empty queues.

## Authentication and migration

The original database already persisted credentials, profiles and approval. The random fallback session signing key changed every restart and browsers received session-only cookies. Approval also bumped the session epoch. A generated fallback now persists in app_settings, while a configured SECRET_KEY still takes priority. Keep the key and database path stable. Remember me gives a 30-day cookie, and the server reloads role and verification on every request. Logout, suspension and password changes revoke sessions. Routine approvals no longer sign users out.

Startup applies additive changes on first use. Back up an existing database before launching. New registrations get timestamps. Missing historical dates are labelled as legacy. The new tables store text profile drafts, temporary recovery requests, persistent application settings and separate QR simulations. The catalogue seed has a version marker. Existing orders and historical columns are retained. The checkout migration also adds basket, reviews, immutable order lines and product metadata for installations upgrading from the original schema.

## Verification

- 91 pytest cases and two opt-in browser tests passed. Coverage includes session persistence, provider verification, QR access controls, failure, expiry, cancellation, regeneration, repeated submissions, COD discounts, stock, admin upload, reset, draft and existing care and AI workflows. An earlier test cleanup failure was fixed.
- Playwright with installed Chrome tested 16 main routes plus QR checkout at widths of 360, 390, 768, 1024, 1440 and 1920 pixels. Checks include page errors, overflow, navigation drawer, theme toggle, an owner records query and reload, admin dialogs, product search and COD checkout. The QR flow exercises a failed attempt, regeneration, confirmation and retry protection through complementary backend tests.
- A separate Chrome test registered an owner, saved a profile, signed out, used Remember me, added a product, opened a new tab and relaunched both the browser and the Flask process. The login, phone and cart persisted. Provider sessions and approval were checked through database reinitialization and fresh clients.
- Python compileall, JavaScript syntax checks and git diff whitespace checks passed. This Flask and Jinja application has no separate frontend production build or configured type checker.

## File inventory

The checkout revision adds static/checkout.css, static/checkout.js, templates/emergency.html, templates/emergency_admin.html and templates/emergency_dialog.html. It updates start.bat and start.sh to resolve their own working directory. The latest changes also cover commerce.py, app.py, network.py, the base, cart, orders, icons, admin, dashboard, consult and assistant templates, tests and documentation.

- Backend and setup changes include app.py, commerce.py, network.py, ai_routes.py, services/gemini.py, requirements.txt, catalogue.txt, .gitignore, README.md and this report.
- Templates include base, icons, photos, home, auth, profile, dashboard, dogs, consult, alerts, requests, admin, shop, item, product, cart, orders, ai_assistant, _ai_language, ai_image_screening and summary. Other pages inherit the shared shell and controls.
- Static files include premium.css, shell.js, admin.js, network.js, js/ai-chat.js, js/ai-language.js, mark.svg, companion.jpg, cat.jpg, inter.woff2 and inter-license.txt. The dog and cat editorial images reuse previous project URLs. The [cat source](https://images.unsplash.com/photo-1533738363-b7f9aef128ce) and [dog source](https://images.unsplash.com/photo-1517849845537-4d257902454a) are separate from product imagery.
- Tests include tests/test_commerce.py, tests/browser_persistence.py, tests/browser_upgrade.py and screenshots/. The QR dependency is qrcode with Pillow. Playwright is used for testing.

## Limits

- The simulation cannot transfer funds. It uses an internal owner-only scan link. No real payment receipt or bank verification is issued. A completed simulation consumes inventory once and is excluded from sales and dispatch. Use separate training data when live inventory must remain untouched. A physical camera on a second networked device was not tested.
- No authorised matching product photos were supplied or verified. All 85 sample listings are flagged in the [photo manifest](screenshots/manifest.csv). Admins can upload licensed photographs. Some brands, prices, quantities and descriptions are illustrative. Galleries and verified supply feeds remain outstanding.
- Account roles are still single-valued. No role switcher, automatic identity merging or email delivery is implemented. Recovery uses an operator. Drafts store text, not unsaved documents. Service listings remain a separate step after verification.
- Some detailed forms retain the original structure under the shared shell. Full interactive clinical analytics, exhaustive keyboard and accessibility testing, all populated case permutations, every navigation action and production hardening remain open. Gemini integration tests use intercepted SDK responses. Live generation and third-party geocoding were not verified.
