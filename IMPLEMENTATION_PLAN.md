# PawLife 2.0 implementation tracker

## Previous implementation
- [x] Audited the existing Flask app, templates, styles, scripts, AI integration, SQLite tables, documentation and dependencies. No AGENTS.md or initial working-tree changes. Original isolated suite passed 65 tests.
- [x] Retained Flask, SQLite, the existing user, pet, donation, appointment, points, shopping and AI paths. Added transactional network schema upgrades, public role allowlist, CLI-only administrator creation, manual review and suspension, password changes, session invalidation, form CSRF and archive handling. Replaced hardcoded appointment choices. Removed unsupported online payment choices.
- [x] Added owner profile and pet location inheritance, per-pet override, Haversine matching with a configurable 10 km default, automatic registry refresh and separate sharing controls. Staff can add records with consent. Pet ID pages and vaccination reminders use stored records.
- [x] Linked medical categories, donation board, donor callbacks and screening attestations, stock reports, single primary assignment, coordination, staff slots, appointment history and owner updates. Previous open donations can be routed from Care.
- [x] Added professional approval, editable listings, direct and broadcast requests, days off, proposals, conflict checks, confirmation, work history, estimated earnings and completed-work reviews.
- [x] Ran 71 tests with the optional local LLM disabled. Six integration tests cover multiple roles and authorization, registry refresh, medical and service workflows, availability and donation points. Compared all original columns for accounts, pets, orders, appointments, donation requests and responses, and all three AI tables after two migrations on a copy. SQLite integrity and foreign key checks passed. No live database migration or remote push performed.

## Remaining rollout and hardening
- [ ] Test responsive layout and geolocation permissions in real browsers, including denial and mobile upload paths. Desktop Chrome coverage is recorded below.
- [ ] Back up and migrate the deployed database, set a persistent secret and HTTPS cookies, create a real administrator and verify providers. Verification is manual. There is no email challenge or external licence lookup. Owners can use the platform before manual identity review.
- [ ] Validate clinical and animal-welfare procedures with the operating hospitals. Prescription completion and transfusion review are hospital attestations, not independent clinician signatures. All medicine requests currently require an image. Breeding clearance is owner reported. Attachments support individual images, not PDFs or galleries.
- [ ] Validate scheduling under production concurrency. One local time zone is assumed. Hospital slots are point times. Professional availability uses working-hours text, blocked dates and duration-based confirmed bookings. Registry refresh scans all eligible pairs and applies differences. Benchmark before large deployment.
- [ ] Review retention and access policies for stored images, consent, emergency contact data and clinical entries. Notifications are read in-app. An emergency submission cannot guarantee treatment. No payment gateway or external dispatch integration was added.

See README.md for setup and the administrator command. Tests use an isolated bootstrap database through tests/conftest.py.
## Integration audit at 601ed5b

The clean master checkout matched origin HEAD. Baseline with LOCAL_LLM_ENABLED=0 passed 71 tests. The installed database already contains registry, cases, inbox, notices, staff, slots and AI tables. Both modules use app.db and writes already acquire BEGIN IMMEDIATE. Relative database overrides depend on process directory.

Confirmed gaps before edits

- network.js only handles location. Rendered queues and counts stay stale until navigation.
- Registry rebuild discards and reinserts every link without notices. Notices have no read state. Provider queries check approval alone.
- Coordination messages stay on the child case. Assignment closes competing hospital rows silently. History lacks structured transitions.
- Scheduling writes an unlinked appointment. Cancellation excludes scheduled cases. The service overlap loop can parse a medical inbox row with no start. Hospital completion closes the donation board before reward confirmation.
- New request retries create new cases. Professional ratings and review text can appear on losing bidders' queues.

## Integration report

### Shared storage and permissions

- app.py resolves PAWLIFE_DB from the app directory, snapshots populated older databases and enables WAL, foreign keys and a busy timeout. Private authenticated HTML uses no-store. No production records were edited. On a temporary SQLite backup of the installed database, two initializations preserved the compared original columns and rows outside the derived registry and category catalog. Integrity check returned ok and foreign_key_check returned no rows.
- network.py extends notices with kind, pet, read_at and dedupe, events with previous_status and new_status, cases with submission and proposal, and appointments with ticket and cancelled. It adds feed and history indexes, unique account/reminder and author/submission indexes, backfills identifiable slot links and adds Daycare. No tables were dropped. Historical events keep null transition fields where unknown.
- Approved verified providers are matched by role, category, location, species and availability. Registry changes generate individual notices. Hospital access to clinical records remains consent-based. Losing bidders cannot see selected reviews. Verification changes still invalidate sessions.

### Routes and UI

- /dogs, /profile and /verify/<uid> refresh registry associations using pet coordinates or the owner's coordinates. The hospital radius overrides the configured default. Missing coordinates and empty matches produce guidance.
- /new handles submission retries, emergency coverage, medical requests, linked hospital resources and services. /case/<key> records transitions and distinct recipient decisions. Linked replies add a generic parent update. Assignment and scheduling remain serialized by BEGIN IMMEDIATE. Targeted medical time requests check open slots. Booking changes release prior slots and retain cancelled appointment rows. Professionals propose changes and owners confirm them.
- /requests, /invite/<response>, /screen/<response> and /responses/<id>/confirm share the case donation link. Screened offers can await owner confirmation after hospital finish. Candidate offers display registry distance where known. The reward and completion commit together. Veterinary testing remains mandatory.
- /dashboard and /care use stored counts, timelines, appointments and notices. New POST /notices/read uses session identity, a notice cutoff and CSRF. The reminders CLI handles upcoming bookings. templates/base.html, alerts.html, consult.html, case.html and static/network.js retain the existing layout and add live refresh, actions and read state. .gitignore excludes backups and SQLite sidecars. README.md covers setup, scheduling, rollback and manual verification. No new runtime dependencies.

### Checks

- Python 3.12, LOCAL_LLM_ENABLED=0. Baseline 71 passed. Final python -m pytest tests -q passed 78 in 25.33 seconds. New tests/test_sync.py covers races, conflict rollback, retries, read isolation, coordination, eligibility, booking changes, donation reward redemption and a fresh Python process reading a prior case and notice.
- New tests/browser_live.py passed separately in 17.25 seconds. Three authenticated Chrome contexts shared an isolated loopback Flask server. The owner context submitted a second pet via its authenticated request client. Dashboard interaction used browser controls. Times below measure action to visible change in one run.

| Observed change | Seconds |
| --- | ---: |
| Hospital registry count | 1.406 |
| Hospital blood inbox | 1.484 |
| Owner assignment after reconnect | 0.047 |
| Professional walking inbox | 1.734 |
| Owner offer controls | 1.015 |
| Professional start controls after assignment | 1.500 |

These are local observations. Browser throttling, server load and network delay will affect delivery. Other workflows used Flask test clients. Mobile devices, real GPS permissions, production traffic, multiple worker load, hosted AI and clinical suitability were outside these checks. No deployment, reminder job installation or migration of the installed database was performed.
