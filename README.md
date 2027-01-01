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

The database is created automatically at `instance/pantry.db`.

## Tests

    .\.venv\Scripts\python.exe -m unittest -v

## Notes

Pantry is intended for one person running the application locally. It does
not include authentication, so it should not be exposed directly to the
public internet without adding appropriate security controls.
