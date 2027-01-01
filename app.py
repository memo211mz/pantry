import csv
import io
import math
import os
import secrets
import hmac
import re
import sqlite3
import sys

from pantry_features import meal_matches, stock_step, expiry_caption, safe_import_rows
from datetime import date, timedelta
from pathlib import Path

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    current_app,
    url_for,
)


CATEGORIES = [
    "Produce",
    "Dairy",
    "Meat & Fish",
    "Grains",
    "Canned Goods",
    "Frozen",
    "Snacks",
    "Drinks",
    "Baking",
    "Condiments",
    "Other",
]

UNITS = ["pcs", "kg", "g", "lb", "oz", "L", "ml", "packs", "cans", "boxes"]
LOCATIONS = ["Pantry", "Fridge", "Freezer", "Cupboard", "Other"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id TEXT NOT NULL DEFAULT 'local',
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Other',
    quantity REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    unit TEXT NOT NULL DEFAULT 'pcs',
    minimum_quantity REAL NOT NULL DEFAULT 0 CHECK (minimum_quantity >= 0),
    expires_on TEXT,
    location TEXT NOT NULL DEFAULT 'Pantry',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def parse_date(value):
    if not value:
        return None

    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def format_quantity(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)

    if number.is_integer():
        return str(int(number))

    return f"{number:.6f}".rstrip("0").rstrip(".")


def format_date(value):
    parsed = parse_date(value)
    return parsed.strftime("%d %b %Y") if parsed else "No date"


class PostgresConnection:
    """Keep parameter binding in the database driver, never interpolate input."""
    def __init__(self, dsn):
        import psycopg
        from psycopg.rows import dict_row
        self.connection = psycopg.connect(
            dsn, row_factory=dict_row, connect_timeout=5, sslmode="require"
        )
        self._needs_timeout = True

    def execute(self, sql, params=()):
        # Neon transaction pooling rejects statement_timeout in startup options.
        # SET LOCAL applies the same limit to each transaction, not the pool.
        if self._needs_timeout:
            self.connection.execute("SET LOCAL statement_timeout = '5s'")
            self._needs_timeout = False
        if isinstance(params, dict):
            sql = re.sub(r":([A-Za-z_][A-Za-z_0-9]*)", r"%(\1)s", sql)
        else:
            sql = sql.replace("?", "%s")
        return self.connection.execute(sql, params)

    def commit(self):
        self.connection.commit()
        self._needs_timeout = True

    def close(self):
        self.connection.close()


def get_db():
    if "db" not in g:
        dsn = current_app.config["DATABASE_URL"]
        if dsn:
            g.db = PostgresConnection(dsn)
        else:
            g.db = sqlite3.connect(g.get("database_path") or g.db_path)
            g.db.row_factory = sqlite3.Row
    return g.db


def owner_id():
    return g.get("owner_id", "local")



def close_db(_error=None):
    database = g.pop("db", None)
    if database is not None:
        database.close()


def decorate_item(row):
    item = dict(row)
    today = date.today()
    expiry = parse_date(item["expires_on"])

    item["is_expired"] = bool(expiry and expiry < today)
    item["is_expiring"] = bool(
        expiry
        and not item["is_expired"]
        and expiry <= today + timedelta(days=14)
    )
    item["is_low"] = item["quantity"] <= item["minimum_quantity"] and item["quantity"] < 1000000
    item["expiry_days"] = (expiry - today).days if expiry else None
    item["expiry_caption"] = expiry_caption(item["expiry_days"])
    item["step"] = stock_step(item["unit"])

    if item["is_expired"]:
        item["status"] = "expired"
        item["status_label"] = "Expired"
    elif item["is_low"]:
        item["status"] = "low"
        item["status_label"] = "Low stock"
    elif item["is_expiring"]:
        item["status"] = "expiring"
        item["status_label"] = "Expiring soon"
    else:
        item["status"] = "ok"
        item["status_label"] = "In stock"

    item["restock_target"] = min(1000000, max(item["minimum_quantity"] * 2, item["step"]))
    item["buy_amount"] = max(0, item["restock_target"] - item["quantity"]) if item["is_low"] else 0
    return item


def all_items():
    rows = get_db().execute(
        "SELECT * FROM items WHERE owner_id = ? ORDER BY lower(name)", (owner_id(),)
    ).fetchall()
    return [decorate_item(row) for row in rows]


def shopping_items():
    items = [item for item in all_items() if item["is_low"]]
    return sorted(items, key=lambda item: (item["category"].casefold(), item["name"].casefold()))


def get_item_or_404(item_id):
    row = get_db().execute(
        "SELECT * FROM items WHERE id = ? AND owner_id = ?",
        (item_id, owner_id()),
    ).fetchone()

    if row is None:
        abort(404)

    return decorate_item(row)


def validate_item(form):
    errors = []

    name = form.get("name", "").strip()
    category = form.get("category", "Other").strip() or "Other"
    unit = form.get("unit", "pcs").strip()
    location = form.get("location", "Pantry").strip() or "Pantry"
    notes = form.get("notes", "").strip()
    expires_on = form.get("expires_on", "").strip() or None

    quantity = 0.0
    minimum_quantity = 0.0

    if not name:
        errors.append("Give the item a name.")
    elif len(name) > 80:
        errors.append("The name must be 80 characters or fewer.")

    if len(category) > 40:
        errors.append("The category must be 40 characters or fewer.")

    if unit not in UNITS:
        errors.append("Choose a valid unit.")

    if len(location) > 40:
        errors.append("The location must be 40 characters or fewer.")

    if len(notes) > 500:
        errors.append("Notes must be 500 characters or fewer.")

    try:
        quantity = float(form.get("quantity", "0"))
        if not math.isfinite(quantity) or not 0 <= quantity <= 1000000:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Quantity must be between 0 and 1,000,000.")

    try:
        minimum_quantity = float(form.get("minimum_quantity", "0"))
        if not math.isfinite(minimum_quantity) or not 0 <= minimum_quantity <= 1000000:
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Minimum quantity must be between 0 and 1,000,000.")

    if expires_on and parse_date(expires_on) is None:
        errors.append("Enter a valid expiration date.")

    values = {
        "name": name,
        "category": category,
        "quantity": quantity,
        "unit": unit,
        "minimum_quantity": minimum_quantity,
        "expires_on": expires_on,
        "location": location,
        "notes": notes,
    }

    return values, errors


def seed_demo_data():
    database = get_db()
    count = database.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    if count:
        print("Demo data skipped: the inventory already contains items.")
        return

    today = date.today()
    demo_items = [
        ("Honeycrisp apples", "Produce", 5, "pcs", 3, (today + timedelta(days=9)).isoformat(), "Fridge", "Keep in the crisper drawer."),
        ("Whole milk", "Dairy", 1, "L", 1, (today + timedelta(days=4)).isoformat(), "Fridge", ""),
        ("Basmati rice", "Grains", 2, "kg", 1, None, "Pantry", ""),
        ("Greek yogurt", "Dairy", 2, "pcs", 2, (today - timedelta(days=1)).isoformat(), "Fridge", "Check before using."),
        ("Rolled oats", "Grains", 700, "g", 300, (today + timedelta(days=120)).isoformat(), "Pantry", ""),
        ("Pasta", "Grains", 150, "g", 200, (today + timedelta(days=90)).isoformat(), "Pantry", ""),
        ("Canned tomatoes", "Canned Goods", 2, "cans", 1, (today + timedelta(days=180)).isoformat(), "Pantry", ""),
        ("Olive oil", "Condiments", .4, "L", .2, None, "Cupboard", ""),
        ("Eggs", "Dairy", 4, "pcs", 6, (today + timedelta(days=7)).isoformat(), "Fridge", ""),
        ("Spinach", "Produce", 200, "g", 100, (today + timedelta(days=2)).isoformat(), "Fridge", ""),
        ("Butter", "Dairy", 180, "g", 100, (today + timedelta(days=21)).isoformat(), "Fridge", ""),
        ("Chickpeas", "Canned Goods", 1, "cans", 1, None, "Pantry", ""),
        ("Lemons", "Produce", 3, "pcs", 2, (today + timedelta(days=6)).isoformat(), "Fridge", ""),
    ]

    database.executemany(
        """
        INSERT INTO items (
            name, category, quantity, unit, minimum_quantity,
            expires_on, location, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        demo_items,
    )
    database.commit()


def create_app(test_config=None):
    app = Flask(__name__)
    hosted = os.environ.get("VERCEL") == "1" or bool(os.environ.get("PANTRY_DATABASE_URL"))
    app.config.from_mapping(
        HOSTED=hosted,
        SECRET_KEY=os.environ.get("PANTRY_SECRET_KEY") or (None if hosted else secrets.token_hex(32)),
        DATABASE_URL=os.environ.get("PANTRY_DATABASE_URL", ""),
        DATABASE=str(Path(app.instance_path) / "pantry.sqlite3"),
        MAX_CONTENT_LENGTH=65536,
        SESSION_COOKIE_NAME="session",  # Preserve existing hosted inventories across upgrades.
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=hosted,
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    if test_config:
        app.config.update(test_config)
    hosted = app.config["HOSTED"]
    if hosted and not app.testing:
        dsn = app.config["DATABASE_URL"]
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise RuntimeError("Hosted Pantry requires PANTRY_DATABASE_URL.")
        if len(app.config["SECRET_KEY"] or "") < 32:
            raise RuntimeError("Hosted Pantry requires a private PANTRY_SECRET_KEY of at least 32 characters.")
    if not app.config["DATABASE_URL"]:
        Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    @app.before_request
    def prepare_database_connection():
        g.db_path = app.config["DATABASE"]
        if request.endpoint == "static":
            return
        if hosted:
            if not session.get("owner_id"):
                session["owner_id"] = secrets.token_urlsafe(32)
                session.permanent = True
            g.owner_id = session["owner_id"]
        else:
            g.owner_id = "local"
        if not session.get("csrf_token"):
            session["csrf_token"] = secrets.token_urlsafe(32)
        if request.method == "POST":
            supplied = request.form.get("csrf_token", "")
            if not hmac.compare_digest(supplied.encode("utf-8"), session["csrf_token"].encode("utf-8")):
                abort(403)

    @app.after_request
    def protect_private_responses(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "private, no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    app.teardown_appcontext(close_db)
    app.jinja_env.filters["quantity"] = format_quantity
    app.jinja_env.filters["short_date"] = format_date

    # A hosted function never creates or writes a local database at import.
    # Initialize hosted Postgres once using schema.sql before deployment.
    if not app.config["DATABASE_URL"]:
        with app.app_context():
            g.db_path = app.config["DATABASE"]
            db = get_db()
            db.executescript(SCHEMA)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(items)")}
            if "owner_id" not in columns:
                db.execute("ALTER TABLE items ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'local'")
            db.execute("CREATE INDEX IF NOT EXISTS items_owner_idx ON items(owner_id)")
            db.commit()

    @app.context_processor
    def shared_template_values():
        return {"low_count": len(shopping_items()), "hosted": hosted,
                "csrf_token": session.get("csrf_token", "")}

    @app.get("/")
    def index():
        items = all_items()
        categories = sorted({item["category"] for item in items})

        query = request.args.get("q", "").strip()
        selected_category = request.args.get("category", "").strip()
        selected_status = request.args.get("status", "").strip()
        selected_location = request.args.get("location", "").strip()
        selected_sort = request.args.get("sort", "name").strip()
        locations = sorted({item["location"] for item in items})

        visible_items = items
        if query:
            needle = query.casefold()
            visible_items = [
                item
                for item in visible_items
                if needle in item["name"].casefold()
                or needle in item["category"].casefold()
                or needle in item["location"].casefold()
            ]

        if selected_category:
            visible_items = [
                item
                for item in visible_items
                if item["category"].casefold() == selected_category.casefold()
            ]

        if selected_status in {"low", "expiring", "expired"}:
            key = "is_" + selected_status
            visible_items = [item for item in visible_items if item[key]]
        elif selected_status == "ok":
            visible_items = [item for item in visible_items if item["status"] == "ok"]
        if selected_location:
            visible_items = [item for item in visible_items if item["location"].casefold() == selected_location.casefold()]
        if selected_sort == "expiry":
            visible_items = sorted(visible_items, key=lambda i: (i["expiry_days"] is None, i["expiry_days"] or 0, i["name"].casefold()))
        elif selected_sort == "quantity":
            visible_items = sorted(visible_items, key=lambda i: (i["quantity"] > 0, not i["is_low"], i["name"].casefold()))
        attention = sorted(
            [item for item in items if (item["is_expiring"] or item["is_expired"]) and item["quantity"] > 0],
            key=lambda i: i["expiry_days"]
        )[:2]

        stats = {
            "total": len(items),
            "low": sum(item["is_low"] for item in items),
            "expiring": sum(item["is_expiring"] for item in items),
            "expired": sum(item["is_expired"] for item in items),
        }

        return render_template(
            "index.html",
            items=visible_items,
            attention=attention,
            stats=stats,
            categories=categories,
            query=query,
            selected_category=selected_category,
            selected_status=selected_status,
            locations=locations, selected_location=selected_location,
            selected_sort=selected_sort, today=date.today(),
        )

    @app.route("/items/new", methods=["GET", "POST"])
    def add_item():
        item = None
        errors = []

        if request.method == "POST":
            values, errors = validate_item(request.form)
            item = values
            if not errors and len(all_items()) >= 500:
                errors.append("This pantry has reached its 500-item limit.")
            if not errors:
                get_db().execute(
                    """
                    INSERT INTO items (
                        owner_id, name, category, quantity, unit, minimum_quantity,
                        expires_on, location, notes
                    )
                    VALUES (
                        :owner_id, :name, :category, :quantity, :unit, :minimum_quantity,
                        :expires_on, :location, :notes
                    )
                    """,
                    {**values, "owner_id": owner_id()},
                )
                get_db().commit()
                flash(f"{values['name']} added to your inventory.", "success")
                return redirect(url_for("index"))

        return render_template(
            "item_form.html",
            item=item,
            errors=errors,
            categories=CATEGORIES,
            units=UNITS,
            locations=LOCATIONS,
            editing=False,
        )

    @app.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
    def edit_item(item_id):
        item = get_item_or_404(item_id)
        errors = []

        if request.method == "POST":
            values, errors = validate_item(request.form)
            item = {**values, "id": item_id}
            if not errors:
                get_db().execute(
                    """
                    UPDATE items
                    SET name = :name,
                        category = :category,
                        quantity = :quantity,
                        unit = :unit,
                        minimum_quantity = :minimum_quantity,
                        expires_on = :expires_on,
                        location = :location,
                        notes = :notes,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = :id AND owner_id = :owner_id
                    """,
                    {**values, "id": item_id, "owner_id": owner_id()},
                )
                get_db().commit()
                flash(f"{values['name']} updated.", "success")
                return redirect(url_for("index"))

        return render_template(
            "item_form.html",
            item=item,
            errors=errors,
            categories=CATEGORIES,
            units=UNITS,
            locations=LOCATIONS,
            editing=True,
        )

    @app.post("/items/<int:item_id>/adjust")
    def adjust_quantity(item_id):
        item = get_item_or_404(item_id)

        try:
            change = float(request.form.get("change", "0"))
            if not math.isfinite(change) or abs(change) > 1000000:
                raise ValueError
        except (TypeError, ValueError):
            abort(400)

        get_db().execute(
            """
            UPDATE items
            SET quantity = CASE WHEN quantity + ? < 0 THEN 0 WHEN quantity + ? > 1000000 THEN 1000000 ELSE quantity + ? END,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND owner_id = ?
            """,
            (change, change, change, item_id, owner_id()),
        )
        get_db().commit()
        filters = {k: request.form.get("filter_" + k, "")[:160]
                   for k in ("q", "category", "location", "status", "sort")
                   if request.form.get("filter_" + k)}
        return redirect(url_for("index", **filters))

    @app.post("/items/<int:item_id>/restock")
    def restock_item(item_id):
        item = get_item_or_404(item_id)
        purchased = request.form.get("purchased")
        if purchased is not None:
            try:
                amount = float(purchased)
                if not math.isfinite(amount) or not 0 < amount <= 1000000:
                    raise ValueError
            except (TypeError, ValueError):
                flash("Enter a positive quantity bought.", "error")
                return redirect(url_for("shopping"))
            get_db().execute(
                """UPDATE items SET quantity = CASE WHEN quantity + ? > 1000000 THEN 1000000 ELSE quantity + ? END,
                   updated_at = CURRENT_TIMESTAMP WHERE id = ? AND owner_id = ?""",
                (amount, amount, item_id, owner_id()),
            )
        else:
            target = item["restock_target"]
            get_db().execute(
                """UPDATE items SET quantity = CASE WHEN quantity < ? THEN ? ELSE quantity END,
                   updated_at = CURRENT_TIMESTAMP WHERE id = ? AND owner_id = ?""",
                (target, target, item_id, owner_id()),
            )
        get_db().commit()

        flash(f"{item['name']} marked as restocked.", "success")
        return redirect(url_for("shopping"))

    @app.post("/items/<int:item_id>/delete")
    def delete_item(item_id):
        item = get_item_or_404(item_id)
        get_db().execute("DELETE FROM items WHERE id = ? AND owner_id = ?", (item_id, owner_id()))
        get_db().commit()
        flash(f"{item['name']} removed.", "success")
        return redirect(url_for("index"))

    @app.get("/shopping")
    def shopping():
        return render_template("shopping.html", items=shopping_items())

    @app.get("/meals")
    def meals():
        return render_template("meals.html", recipes=meal_matches(all_items()))

    @app.get("/use-first")
    def use_first():
        dated = sorted([i for i in all_items() if i["expiry_days"] is not None and i["quantity"] > 0],
                       key=lambda i: (i["expiry_days"], i["name"].casefold()))
        return render_template("use_first.html", past=[i for i in dated if i["is_expired"]],
                               upcoming=[i for i in dated if not i["is_expired"]])

    @app.get("/shopping.txt")
    def shopping_text():
        lines = ["Pantry shopping list"]
        for item in shopping_items():
            lines.append("- " + item["name"].replace("\n", " ").replace("\r", " ") + ": " +
                         format_quantity(item["buy_amount"]) + " " + item["unit"])
        return Response("\n".join(lines) + "\n", mimetype="text/plain",
                        headers={"Content-Disposition": "attachment; filename=pantry-shopping.txt"})

    @app.route("/import", methods=["GET", "POST"])
    def import_csv():
        errors = []
        if request.method == "POST":
            uploaded = request.files.get("file")
            if not uploaded:
                errors.append("Choose a Pantry CSV file.")
            else:
                try:
                    rows = safe_import_rows(uploaded.stream.read(32769))
                except ValueError as exc:
                    errors.append(str(exc))
                else:
                    existing = all_items()
                    seen = {(i["name"].casefold(), i["unit"], i["location"].casefold()) for i in existing}
                    valid = []
                    for index, row in enumerate(rows, 2):
                        values, row_errors = validate_item(row)
                        key = (values["name"].casefold(), values["unit"], values["location"].casefold())
                        if key in seen:
                            row_errors.append("Duplicate name, unit and location; edit the existing item instead.")
                        if row_errors:
                            errors.extend(f"Row {index}: {message}" for message in row_errors)
                        else:
                            seen.add(key)
                            valid.append(values)
                    if len(existing) + len(valid) > 500:
                        errors.append("Import would exceed the 500-item limit.")
                    if not errors:
                        db = get_db()
                        for values in valid:
                            db.execute("""INSERT INTO items (owner_id,name,category,quantity,unit,minimum_quantity,expires_on,location,notes)
                                VALUES (:owner_id,:name,:category,:quantity,:unit,:minimum_quantity,:expires_on,:location,:notes)""",
                                {**values,"owner_id":owner_id()})
                        db.commit()
                        flash(f"Imported {len(valid)} items. Existing entries were not changed.", "success")
                        return redirect(url_for("index"))
        return render_template("import.html", errors=errors)

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def friendly_error(error):
        return render_template("error.html", code=error.code), error.code

    @app.get("/export")
    def export_csv():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "Name",
                "Category",
                "Quantity",
                "Unit",
                "Minimum quantity",
                "Expires on",
                "Location",
                "Notes",
            ]
        )

        def safe_cell(value):
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                return "'" + value
            return value

        for item in all_items():
            writer.writerow(
                [
                    safe_cell(item["name"]),
                    safe_cell(item["category"]),
                    item["quantity"],
                    item["unit"],
                    item["minimum_quantity"],
                    item["expires_on"] or "",
                    safe_cell(item["location"]),
                    safe_cell(item["notes"]),
                ]
            )

        filename = f"pantry-{date.today().isoformat()}.csv"
        return Response(
            output.getvalue().encode("utf-8-sig"),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    return app


app = create_app()


if __name__ == "__main__":
    if "--demo" in sys.argv and not app.config["HOSTED"]:
        with app.app_context():
            g.db_path = app.config["DATABASE"]
            seed_demo_data()

    app.run(host="127.0.0.1", port=int(os.environ.get("PANTRY_LOCAL_PORT", "5000")), debug=False)
