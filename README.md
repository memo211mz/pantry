# Pantry 2 — The Kitchen Edit

An independent, AI-assisted release candidate built from Karam Mzayek's original Pantry application and the verified Vercel-ready revision. It keeps the familiar Flask and SQLite/PostgreSQL architecture and adds a polished, practical daily workflow.

## What changed

- **Inventory:** accessible responsive sidebar/dashboard, date and stock cards, location/category/status filters, sorting, and unit-aware plus/minus controls.
- **Use first:** prioritize positive-stock items by their entered date; review past-date items separately. Dates aren't guarantees of food safety.
- **Shopping:** category groups, suggested quantities, actual purchased quantity entry, printable shopping list and downloadable text.
- **Meal ideas:** eight original, editable local recipe suggestions ranked by matching ingredient names and upcoming dates. No AI calls, web lookups, inferred food safety, or portion guarantees. Names are exact normalized aliases; verify quantities, allergies and preparation.
- **Data portability:** formula-safe CSV export and validated, all-or-nothing CSV import (up to 50 rows, 32 KB per batch, no duplicate name/unit/location within a pantry). Existing entries are never overwritten by import.
- **Hardening:** CSRF in local and hosted modes, owner-scoped data, no-store private responses, strict content-security policy, quantity limits, friendly error pages and explicit removal confirmation.

## Run locally

Requires Python 3.12+ and the dependencies in requirements.txt.

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe app.py

Visit http://127.0.0.1:5000/. For a fictional first-run inventory of 13 items use app.py --demo. Normal startup does not seed data. PANTRY_LOCAL_PORT can select another local port. The separate instance/pantry.sqlite3 is ignored by Git. Do not place your original inventory inside this clone without a backup. Local mode is for a trusted single-user computer, bound to loopback; Flask's development server is not a production server.

## Hosted release

This copy deliberately has no Git remote or live Vercel deployment. If publishing a new preview, create a **separate dedicated PostgreSQL database** and run schema.sql once. Never point a preview at the production Pantry database. Import into Vercel as Flask, set PANTRY_DATABASE_URL (TLS-required PostgreSQL DSN) and PANTRY_SECRET_KEY (fresh private secret of at least 32 characters). Configure the new preview independently.

The schema is compatible with the original release. The cookie name is intentionally distinct from the existing live demo, so existing browser inventories do not carry over automatically. CSV export/import can transfer a selected inventory. CSV is spreadsheet-safe, not a full account backup. The hosted preview preserves browser-session isolation, not account-based authentication or cross-device sync. The 500-item check is application-level, not a global abuse/rate limit. Accounts, rate limiting, independent backups, public load testing and real hosted PostgreSQL/Vercel acceptance remain prerequisites for an unrestricted production rollout.

## Tests

    .\.venv\Scripts\python.exe -m unittest -v

Optional genuine Chromium acceptance, with Node 22+ and installed Chrome:

    node test_browser.mjs .\.venv\Scripts\python.exe .\qa-output

The browser test creates a new fixture database and browser profile under the supplied QA directory, binds to port 41981 on loopback, runs real page and form interactions, captures screenshots, checks 360/390/768/1024/1440 widths across six pages and stops its own workers. Use a fresh QA directory; do not supply private data. The third optional argument is a Chromium executable path. Browser emulation is not a physical-device or full accessibility audit. Source-only QA results and release review are separate from any production activation.

## Project structure

- app.py — Flask routes, storage and access control
- pantry_features.py — deterministic meal matching, date and stock helpers, CSV validation
- templates/ and static/ — responsive server-rendered interface
- schema.sql — PostgreSQL database schema
- test_app.py, test_hosted.py, test_features.py — application and regression tests
- test_browser.mjs — real Chromium acceptance

## Attribution

Original Pantry application: Karam Mzayek. Pantry 2 improvements: AI-assisted by Minos, intentionally kept in a separate local repository for review. No AI-generated coding time is attributed to Karam, and no tracking or hackathon submission activity is part of this release. No credentials, real inventory, original deployment changes, or hosted publication are included.
