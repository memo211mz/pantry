from datetime import date, timedelta
from pathlib import Path
import tempfile
import io
import unittest

from app import create_app, get_db, g, decorate_item
from pantry_features import meal_matches, safe_import_rows, stock_step, expiry_caption

HEADER = b'Name,Category,Quantity,Unit,Minimum quantity,Expires on,Location,Notes\n'

class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.app=create_app({"TESTING":True,"HOSTED": True, "DATABASE_URL":"",
           "DATABASE":str(Path(self.tmp.name)/"qa.db"), "SECRET_KEY":"fixture-only","SESSION_COOKIE_SECURE":False})
        self.a=self.app.test_client();self.b=self.app.test_client()
        self.a.get("/");self.b.get("/")
    def tearDown(self):
        self.tmp.cleanup()
    def token(self,c):
        with c.session_transaction() as s:
            return s["csrf_token"]
    def add(self,name,quantity="2",minimum="1",unit="pcs",expires="",location="Pantry",c=None,category="Other"):
        c=c or self.a
        return c.post("/items/new",data={"csrf_token":self.token(c),"name":name,"category":category,
            "quantity":quantity,"minimum_quantity":minimum,"unit":unit,"location":location,"expires_on":expires,"notes":""},follow_redirects=True)
    def find(self,name,c=None):
        c=c or self.a
        with c.session_transaction() as session:
            owner=session["owner_id"]
        with self.app.app_context():
            g.db_path=self.app.config["DATABASE"]
            return dict(get_db().execute("SELECT * FROM items WHERE name=? AND owner_id=?",(name,owner)).fetchone())
    def upload(self,raw,c=None):
        c=c or self.a
        return c.post("/import",data={"csrf_token":self.token(c),"file":(io.BytesIO(raw),"pantry.csv")})
    def test_routes_and_headers(self):
        for page in ("/","/items/new","/use-first","/shopping","/meals","/import","/shopping.txt"):
            r=self.a.get(page);self.assertEqual(r.status_code,200,page)
            self.assertIn("no-store",r.headers["Cache-Control"]); self.assertIn("form-action 'self'",r.headers["Content-Security-Policy"])
    def test_low_flag_independent_of_expired(self):
        self.add("Past milk","1","2",expires=(date.today()-timedelta(days=1)).isoformat())
        self.assertIn(b"Past milk",self.a.get("/?status=low").data)
        self.assertIn(b"Past milk",self.a.get("/?status=expired").data)
    def test_use_first_order_and_zero_exclusion(self):
        self.add("Later item",expires=(date.today()+timedelta(days=12)).isoformat())
        self.add("Soon item",expires=(date.today()+timedelta(days=2)).isoformat())
        self.add("Empty item","0",expires=date.today().isoformat())
        body=self.a.get("/use-first").get_data(as_text=True)
        self.assertLess(body.index("Soon item"),body.index("Later item"))
        self.assertNotIn("Empty item",body)
        self.assertNotIn("Soon item",self.b.get("/use-first").get_data(as_text=True))
    def test_search_location_filter(self):
        self.add("Fixture apple",location="Fridge");self.add("Fixture rice",location="Pantry")
        b=self.a.get("/?q=fixture&location=Fridge").get_data(as_text=True)
        self.assertIn("Fixture apple",b);self.assertNotIn("Fixture rice",b)
    def test_custom_restock_and_cap(self):
        self.add("Rolled oats","100","300","g")
        item=self.find("Rolled oats")
        self.a.post(f"/items/{item['id']}/restock",data={"csrf_token":self.token(self.a),"purchased":"250.5"})
        self.assertEqual(self.find("Rolled oats")["quantity"],350.5)
        self.a.post(f"/items/{item['id']}/restock",data={"csrf_token":self.token(self.a),"purchased":"-5"})
        self.assertEqual(self.find("Rolled oats")["quantity"],350.5)
        self.a.post(f"/items/{item['id']}/restock",data={"csrf_token":self.token(self.a),"purchased":"1000000"})
        self.assertEqual(self.find("Rolled oats")["quantity"],1000000)
        self.a.post(f"/items/{item['id']}/restock",data={"csrf_token":self.token(self.a)})
        self.assertEqual(self.find("Rolled oats")["quantity"],1000000)
    def test_unit_specific_adjust_button(self):
        self.add("Milk","1","1","L")
        self.assertIn(b'value="-0.1"',self.a.get("/").data)
        i=self.find("Milk")["id"]
        self.a.post(f"/items/{i}/adjust",data={"csrf_token":self.token(self.a),"change":"-0.1"})
        self.assertAlmostEqual(self.find("Milk")["quantity"],.9)
        self.assertEqual(self.a.post(f"/items/{i}/adjust",data={"csrf_token":self.token(self.a),"change":"NaN"}).status_code,400)
    def test_meals_rank_exclude_expired_and_missing(self):
        self.add("Rolled oats","300","100","g")
        self.add("Honeycrisp apples","2","1")
        self.add("Whole milk","1","1","L",expires=(date.today()-timedelta(days=1)).isoformat())
        body=self.a.get("/meals").get_data(as_text=True)
        self.assertIn("2/3 names matched",body);self.assertIn("Rolled oats",body)
        self.assertNotIn("Whole milk",body)
        self.assertNotIn("Rolled oats",self.b.get("/meals").get_data(as_text=True))
        self.assertLess(body.index("Apple oat bowl"),body.index("Tomato pasta"))
    def test_csv_import_and_duplicate_atomic(self):
        good=HEADER+b'New oats,Grains,100,g,20,,Pantry,Test\nNew milk,Dairy,1,L,0,,Fridge,Test\n'
        self.assertEqual(self.upload(good).status_code,302)
        self.assertEqual(self.find("New oats")["quantity"],100)
        duplicate=HEADER+b'Another,Other,1,pcs,0,,Pantry,\nNew oats,Grains,500,g,20,,Pantry,\n'
        self.assertIn(b"Duplicate",self.upload(duplicate).data)
        self.assertNotIn(b"Another",self.a.get("/export").data)
        self.assertEqual(self.find("New oats")["quantity"],100)
        self.assertNotIn(b"New oats",self.b.get("/export").data)
    def test_invalid_import_no_partial(self):
        bad=HEADER+b'Good,Other,1,pcs,0,,Pantry,\nBad,Other,-1,pcs,0,,Pantry,\n'
        self.assertIn(b"Row 3",self.upload(bad).data)
        self.assertNotIn(b"Good",self.a.get("/export").data)
        self.assertIn(b"32 KB",self.upload(b"x"*32769).data)
    def test_import_requires_csrf(self):
        self.assertEqual(self.a.post("/import",data={"file":(io.BytesIO(HEADER),"fixture.csv")}).status_code,403)
    def test_shopping_text_owner_scope(self):
        self.add("Oats","100","300","g")
        self.assertIn(b"Oats: 500 g",self.a.get("/shopping.txt").data)
        self.assertNotIn(b"Oats",self.b.get("/shopping.txt").data)
    def test_invalid_edit_no_500(self):
        self.add("Fixture")
        i=self.find("Fixture")["id"]
        r=self.a.post(f"/items/{i}/edit",data={"csrf_token":self.token(self.a),"name":"","quantity":"1","minimum_quantity":"1"})
        self.assertEqual(r.status_code,200);self.assertIn(b"Give the item a name",r.data)
    def test_quantity_filter_preserved_without_open_redirect(self):
        self.add("Fixture")
        i=self.find("Fixture")["id"]
        r=self.a.post(f"/items/{i}/adjust",data={"csrf_token":self.token(self.a),"change":"1","filter_q":"Fixture","filter_location":"Pantry","next":"https://example.invalid/"})
        self.assertEqual(r.status_code,302)
        self.assertTrue(r.headers["Location"].startswith("/?"))
        self.assertIn("q=Fixture",r.headers["Location"])
        self.assertNotIn("example.invalid",r.headers["Location"])

    def test_import_limits_and_helpers(self):
        for data in (b"wrong",HEADER,HEADER+b'A,Other,1,pcs,0,,Pantry\n',HEADER+b'A,Other,1,pcs,0,,Pantry,\n'*51):
            with self.assertRaises(ValueError):safe_import_rows(data)
        self.assertEqual(stock_step("kg"),.1)
        self.assertEqual(expiry_caption(0),"Date is today")
    def test_formula_output_and_html_escape(self):
        self.add("=1+1")
        self.assertIn(b"'=1+1",self.a.get("/export").data)
        self.add("<script>alert(1)</script>")
        self.assertIn(b"&lt;script&gt;",self.a.get("/").data)
        self.assertNotIn(b"<script>alert(1)",self.a.get("/").data)

if __name__=="__main__":unittest.main()
