import tempfile
import unittest
from pathlib import Path

from app import create_app, get_db, g


class PantryTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        database = Path(self.temporary_directory.name) / "test.db"
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": str(database),
                "SECRET_KEY": "test",
            }
        )
        self.client = self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as session:
            self.csrf = session["csrf_token"]

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_empty_dashboard(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your kitchen, at a glance.", response.data)
        self.assertIn(b"No items found", response.data)

    def test_add_item_and_generate_shopping_list(self):
        response = self.client.post(
            "/items/new",
            data={"csrf_token":self.csrf,
                "name": "Rolled oats",
                "category": "Grains",
                "quantity": "100",
                "unit": "g",
                "minimum_quantity": "300",
                "expires_on": "",
                "location": "Pantry",
                "notes": "Breakfast supply",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Rolled oats", response.data)
        self.assertIn(b"Low stock", response.data)

        shopping = self.client.get("/shopping")
        self.assertIn(b"Rolled oats", shopping.data)
        self.assertIn(b"500", shopping.data)

    def test_quantity_cannot_drop_below_zero(self):
        self.client.post(
            "/items/new",
            data={"csrf_token":self.csrf,
                "name": "Apples",
                "category": "Produce",
                "quantity": "1",
                "unit": "pcs",
                "minimum_quantity": "0",
                "expires_on": "",
                "location": "Fridge",
                "notes": "",
            },
        )

        with self.app.app_context():
            g.db_path = self.app.config["DATABASE"]
            item_id = get_db().execute(
                "SELECT id FROM items WHERE name = 'Apples'"
            ).fetchone()["id"]

        self.client.post(f"/items/{item_id}/adjust", data={"csrf_token":self.csrf, "change": "-5"})
        self.client.post(f"/items/{item_id}/adjust", data={"csrf_token":self.csrf, "change": "-1"})

        with self.app.app_context():
            g.db_path = self.app.config["DATABASE"]
            quantity = get_db().execute(
                "SELECT quantity FROM items WHERE id = ?",
                (item_id,),
            ).fetchone()["quantity"]

        self.assertEqual(quantity, 0)

    def test_local_csrf_required(self):
        self.assertEqual(self.client.post("/items/new",data={"name":"No token"}).status_code,403)

    def test_csv_export(self):
        response = self.client.get("/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "text/csv")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("Name,Category,Quantity", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
