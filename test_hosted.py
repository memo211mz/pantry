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

if __name__ == "__main__":
    unittest.main()
