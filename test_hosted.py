import tempfile
import unittest
from pathlib import Path

from app import create_app, get_db, g

class HostedScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({"TESTING": True, "HOSTED": True,
           "DATABASE_URL": "", "DATABASE": str(Path(self.temp.name)/"test.db"),
           "SECRET_KEY": "fictional-test-secret", "SESSION_COOKIE_SECURE": False})
        self.a = self.app.test_client()
        self.b = self.app.test_client()
        for c in (self.a, self.b):
            self.assertEqual(c.get("/").status_code, 200)

    def tearDown(self):
        self.temp.cleanup()

    def token(self, c):
        with c.session_transaction() as session:
            return session["csrf_token"]

    def add(self, c):
        return c.post("/items/new", data={"csrf_token": self.token(c),
            "name":"Fictional oats", "quantity":"1", "minimum_quantity":"3",
            "unit":"pcs", "category":"Grains", "location":"Pantry"})

    def test_original_flask_session_cookie_preserves_inventory(self):
        # v1 used Flask's default cookie name; a browser upgrading must keep it.
        from flask import Flask
        original = Flask("pantry_v1")
        original.config.update(SECRET_KEY=self.app.secret_key)
        self.assertEqual(self.app.config["SESSION_COOKIE_NAME"], original.config["SESSION_COOKIE_NAME"])
        self.assertEqual(self.add(self.a).status_code, 302)
        with self.a.session_transaction() as old:
            original_session = dict(old)
        token = original.session_interface.get_signing_serializer(original).dumps(original_session)
        returning = self.app.test_client()
        returning.set_cookie("session", token)
        self.assertIn(b"Fictional oats", returning.get("/").data)
        self.assertNotIn(b"Fictional oats", self.b.get("/").data)

    def test_forms_render_and_csrf(self):
        self.assertEqual(self.a.get("/items/new").status_code, 200)
        self.assertIn(b'name="csrf_token"', self.a.get("/items/new").data)
        self.assertEqual(self.a.post("/items/new",data={"name":"Bad"}).status_code,403)
        self.assertEqual(self.add(self.a).status_code,302)

    def test_distinct_inventories_and_mutations(self):
        self.assertEqual(self.add(self.a).status_code,302)
        self.assertIn(b"Fictional oats", self.a.get("/").data)
        self.assertNotIn(b"Fictional oats", self.b.get("/").data)
        self.assertNotIn(b"Fictional oats", self.b.get("/export").data)
        with self.app.app_context():
            g.db_path=self.app.config["DATABASE"]
            id=get_db().execute("SELECT id FROM items").fetchone()["id"]
        self.assertEqual(self.b.get(f"/items/{id}/edit").status_code,404)
        for route in ("edit","adjust","restock","delete"):
            self.assertEqual(self.b.post(f"/items/{id}/{route}",
               data={"csrf_token":self.token(self.b),"change":"9"}).status_code,404)
        self.assertEqual(self.a.get(f"/items/{id}/edit").status_code,200)
        self.assertEqual(self.a.post(f"/items/{id}/edit", data={
            "csrf_token":self.token(self.a), "name":"Fictional oats",
            "category":"Grains", "quantity":"2", "unit":"pcs",
            "minimum_quantity":"3", "location":"Pantry"}).status_code,302)
        self.assertIn(b"Fictional oats",self.a.get("/shopping").data)
        self.assertEqual(self.a.post(f"/items/{id}/restock",data={"csrf_token":self.token(self.a)}).status_code,302)
        self.assertIn(b"Nothing is low in stock", self.a.get("/shopping").data)
        self.assertEqual(self.a.post(f"/items/{id}/delete",data={"csrf_token":self.token(self.a)}).status_code,302)
        self.assertNotIn(b"Fictional oats",self.a.get("/export").data)
        self.assertIn("no-store", self.b.get("/").headers["Cache-Control"])

class PostgresPoolTests(unittest.TestCase):
    def test_timeout_is_transaction_local_and_renewed_after_commit(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock, patch, call
        from app import PostgresConnection

        raw = Mock()
        connect = Mock(return_value=raw)
        rows = SimpleNamespace(dict_row=object())
        with patch.dict(sys.modules, {
            "psycopg": SimpleNamespace(connect=connect),
            "psycopg.rows": rows,
        }):
            db = PostgresConnection("postgresql://fictional.invalid/pantry")
        connect.assert_called_once_with(
            "postgresql://fictional.invalid/pantry", row_factory=rows.dict_row,
            connect_timeout=5, sslmode="require"
        )
        db.execute("SELECT * FROM items WHERE id = ?", (1,))
        db.execute("SELECT * FROM items WHERE owner_id = :owner_id", {"owner_id": "test"})
        db.commit()
        db.execute("SELECT 1")
        self.assertEqual(raw.execute.call_args_list, [
            call("SET LOCAL statement_timeout = '5s'"),
            call("SELECT * FROM items WHERE id = %s", (1,)),
            call("SELECT * FROM items WHERE owner_id = %(owner_id)s", {"owner_id": "test"}),
            call("SET LOCAL statement_timeout = '5s'"),
            call("SELECT 1", ()),
        ])
        raw.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
