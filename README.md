# Pantry

A small, local-first kitchen inventory application built with Flask and
SQLite. It tracks quantities and expiration dates, highlights food that
needs attention, and turns low-stock items into a shopping list.

## Features

- Inventory dashboard with search and filtering
- Adjustable quantities and configurable low-stock thresholds
- Expired and expiring-soon indicators
- Automatic shopping list with suggested purchase amounts
- One-click restocking
- CSV export for spreadsheets
- Responsive interface
- Local SQLite storage with no account required

## Setup

Create and install into a virtual environment:

    py -3 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Start with an empty inventory:

    .\.venv\Scripts\python.exe app.py

Or add demonstration items on the first run:

    .\.venv\Scripts\python.exe app.py --demo

Open http://127.0.0.1:5000 in a browser.

The database is created automatically at `instance/pantry.sqlite3`.

## Tests

    .\.venv\Scripts\python.exe -m unittest -v

## Notes

Pantry is intended for one person running the application locally. It does
not include authentication, so it should not be exposed directly to the
public internet without adding appropriate security controls.

## Hosted mode (AI-assisted deployment preparation)

This update was prepared with AI assistance. The original local app and its
database are not part of the hosted deployment. The hosted version uses
an anonymous signed browser session, not an identity account; separate browsers
have separate inventories, and clearing cookies loses access to that inventory.
Do not expose the old local app or use real personal data in a public demo.

1. Create a new dedicated PostgreSQL database using an eligible owner-managed
   account. Run the supplied schema.sql against that empty database.
2. Import this reviewed source into a Vercel project. Set
   PANTRY_DATABASE_URL to the provider's TLS-required connection URL and
   PANTRY_SECRET_KEY to a fresh random secret (at least 32 characters). Store
   both as private environment variables, never in Git. The Flask entrypoint
   is app.py. Hosted mode refuses to fall back to local SQLite.
3. Verify a preview first: create a fictional item, reload, edit, restock,
   export, and delete it. Verify a second browser cannot access the first
   browser's records. Confirm the deployment has no local database.
4. Only after provider configuration and deployment verification, decide whether
   to make the demo publicly accessible. An anonymous demo is not a substitute
   for authenticated multi-device accounts, abuse controls, or backups.

Local use remains supported. Tests run without contacting any hosted service.
The SQL schema and hosted database integration still require a real Postgres
acceptance test before declaring production readiness.
