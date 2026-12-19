# PawLife 2.0 implementation tracker

## Verified in this session
- [x] Audited the existing Flask app, templates, styles, scripts, AI integration, SQLite tables, documentation and dependencies. No AGENTS.md or initial working-tree changes. Original isolated suite passed 65 tests.
- [x] Retained Flask, SQLite, the existing user, pet, donation, appointment, points, shopping and AI paths. Added transactional network schema upgrades, public role allowlist, CLI-only administrator creation, manual review and suspension, password changes, session invalidation, form CSRF and archive handling. Replaced hardcoded appointment choices. Removed unsupported online payment choices.
- [x] Added owner profile and pet location inheritance, per-pet override, Haversine matching with a configurable 10 km default, automatic registry refresh and separate sharing controls. Staff can add records with consent. Pet ID pages and vaccination reminders use stored records.
- [x] Linked medical categories, donation board, donor callbacks and screening attestations, stock reports, single primary assignment, coordination, staff slots, appointment history and owner updates. Previous open donations can be routed from Care.
- [x] Added professional approval, editable listings, direct and broadcast requests, days off, proposals, conflict checks, confirmation, work history, estimated earnings and completed-work reviews.
- [x] Ran 71 tests with the optional local LLM disabled. Six integration tests cover multiple roles and authorization, registry refresh, medical and service workflows, availability and donation points. Compared all original columns for accounts, pets, orders, appointments, donation requests and responses, and all three AI tables after two migrations on a copy. SQLite integrity and foreign key checks passed. No live database migration or remote push performed.

## Remaining rollout and hardening
- [ ] Test responsive layout and geolocation permissions in real browsers, including denial and mobile upload paths. Flask test clients exercised routes and templates only.
- [ ] Back up and migrate the deployed database, set a persistent secret and HTTPS cookies, create a real administrator and verify providers. Verification is manual. There is no email challenge or external licence lookup. Owners can use the platform before manual identity review.
- [ ] Validate clinical and animal-welfare procedures with the operating hospitals. Prescription completion and transfusion review are hospital attestations, not independent clinician signatures. All medicine requests currently require an image. Breeding clearance is owner reported. Attachments support individual images, not PDFs or galleries.
- [ ] Validate scheduling under production concurrency. One local time zone is assumed. Hospital slots are point times. Professional availability uses working-hours text, blocked dates and duration-based confirmed bookings. Registry refresh currently rebuilds the derived table. Benchmark before large deployment.
- [ ] Review retention and access policies for stored images, consent, emergency contact data and clinical entries. Notifications are read in-app. An emergency submission cannot guarantee treatment. No payment gateway or external dispatch integration was added.

See README.md for setup and the administrator command. Tests use an isolated bootstrap database through tests/conftest.py.
