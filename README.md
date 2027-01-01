# Pantry 🥫

**Know what you have, use it before it expires, and shop for what you actually need.**

[Open the live Pantry demo](https://pantry-murex-rho.vercel.app/)

Pantry is a lightweight kitchen inventory web app built with Python and Flask. It brings inventory, expiration reminders, and a shopping list together in a responsive interface.

## Features

| Feature | What it does |
| --- | --- |
| Inventory | Add, edit, search, filter, and delete food items. |
| Stock levels | Track quantities, units, storage locations, and minimum stock. |
| Expiration tracking | Highlight expired and soon-to-expire items. |
| Shopping list | Automatically identify low-stock items and suggested restock quantities. |
| Quick restock | Update inventory directly from the shopping list. |
| CSV export | Download inventory for use in a spreadsheet. |

## Run locally

Requires Python 3 and pip. Clone the repository, then run:

```powershell
git clone https://github.com/memo211mz/pantry.git
cd pantry
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). To start with sample inventory on first run, use `app.py --demo` instead.

Local data is stored in `instance/pantry.sqlite3` and is not committed to Git. The local app is intended for a single user on a trusted computer.

## Deploy with Vercel

The source supports an optional hosted PostgreSQL mode. The live Pantry demo is deployed with Neon PostgreSQL and was tested using fictional items. Follow these steps for your own deployment.

1. Create a dedicated PostgreSQL database and execute [schema.sql](schema.sql) against it.
2. Import this repository into Vercel using its Flask framework support. The application entry point is `app.py`.
3. Set the following private environment variables in the Vercel project:

   | Variable | Value |
   | --- | --- |
   | `PANTRY_DATABASE_URL` | Your PostgreSQL connection URL (TLS required). |
   | `PANTRY_SECRET_KEY` | A fresh random signing secret, at least 32 characters. |

4. Deploy a preview and verify adding, editing, restocking, exporting, and deleting a fictional item. Check that a second browser cannot access the first browser's inventory.
5. Publish only after those database and deployment checks pass.

Hosted mode refuses to use local SQLite as a fallback. The hosted demo separates inventories with signed browser cookies and protects form submissions against cross-site request forgery. It does not yet include account-based cross-device sync, abuse controls, or production backups. Clearing cookies or switching browsers starts a new inventory; do not enter sensitive information into the demo.

## Project structure

```text
app.py            Flask routes, inventory logic, and database access
templates/        HTML pages rendered with Jinja
static/style.css  Responsive interface styling
schema.sql        PostgreSQL schema for hosted mode
requirements.txt  Python dependencies
test_app.py       Local application tests
test_hosted.py    Hosted session-isolation tests
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

Seven local tests passed, including the Neon pooled-connection regression test. Live Vercel and Neon acceptance checks passed for adding, editing, restocking, exporting, deleting, CSRF protection, and cross-session isolation. The fictional QA item was removed after testing.

## Development

The original Pantry application is the project's foundation. Repository setup, hosting preparation, and this README update were completed with AI assistance. No local inventory data, credentials, or tracking records are included in the repository.
