"""Pure, local pantry helpers. Recipe matches are suggestions, never safety checks."""
import csv
import io
import re

CSV_FIELDS = ("Name", "Category", "Quantity", "Unit", "Minimum quantity", "Expires on", "Location", "Notes")
FORM_FIELDS = ("name", "category", "quantity", "unit", "minimum_quantity", "expires_on", "location", "notes")

def stock_step(unit):
    return {"g": 100, "ml": 100, "kg": .1, "L": .1, "lb": .25, "oz": 1}.get(unit, 1)

def expiry_caption(days):
    if days is None:
        return "No date"
    if days < 0:
        return f"{-days} day{'s' if days != -1 else ''} past date"
    if days == 0:
        return "Date is today"
    return f"{days} day{'s' if days != 1 else ''} left"

def normalize(name):
    return re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()

# Intentional simple matches by whole normalized names; avoids substring false positives.
RECIPES = [
    {"name":"Apple oat bowl","time":10,"icon":"oat","summary":"A warm, simple breakfast.",
     "ingredients":[("Oats",["oats","rolled oats","quick oats"]),("Apple",["apple","apples","honeycrisp apples"]),("Milk",["milk","whole milk","oat milk","almond milk"])],
     "method":"Cook the oats with milk according to the packet, then top with chopped apple. Add cinnamon if you have it."},
    {"name":"Tomato pasta","time":20,"icon":"pasta","summary":"A pantry staple with a quick sauce.",
     "ingredients":[("Pasta",["pasta","spaghetti","penne","fusilli"]),("Tomatoes",["tomatoes","tomato","canned tomatoes","crushed tomatoes","tomato sauce"]),("Olive oil",["olive oil","extra virgin olive oil"])],
     "method":"Cook pasta by the packet instructions. Simmer tomatoes with a little oil and season to taste, then toss with the drained pasta."},
    {"name":"Rice & chickpea bowl","time":25,"icon":"rice","summary":"One bowl, flexible toppings.",
     "ingredients":[("Rice",["rice","basmati rice","brown rice","white rice","jasmine rice"]),("Chickpeas",["chickpeas","canned chickpeas","garbanzo beans"]),("Lemon",["lemon","lemons","lemon juice"])],
     "method":"Cook rice and prepare the chickpeas according to their package. Combine and season with lemon. Add any suitable vegetables you have."},
    {"name":"Egg & spinach scramble","time":10,"icon":"egg","summary":"A quick savory breakfast.",
     "ingredients":[("Eggs",["eggs","egg","large eggs"]),("Spinach",["spinach","baby spinach","frozen spinach"]),("Butter",["butter","unsalted butter","salted butter"])],
     "method":"Wilt the spinach in a skillet with butter, then add beaten eggs and stir until fully cooked."},
    {"name":"Yogurt fruit parfait","time":5,"icon":"fruit","summary":"A no-cook snack.",
     "ingredients":[("Yogurt",["yogurt","greek yogurt","plain yogurt"]),("Fruit",["apple","apples","honeycrisp apples","banana","bananas","berries","blueberries","strawberries"]),("Granola",["granola","muesli"])],
     "method":"Layer yogurt, washed or peeled fruit and granola in a bowl."},
    {"name":"Bean quesadilla","time":15,"icon":"taco","summary":"A crisp, filling lunch.",
     "ingredients":[("Tortillas",["tortilla","tortillas","flour tortillas","corn tortillas"]),("Beans",["beans","black beans","canned black beans","pinto beans"]),("Cheese",["cheese","cheddar","cheddar cheese","mozzarella"])],
     "method":"Use prepared beans and grated cheese to fill a tortilla. Fold and toast both sides until hot and the cheese melts."},
    {"name":"Peanut butter banana toast","time":5,"icon":"toast","summary":"An easy snack using familiar staples.",
     "ingredients":[("Bread",["bread","whole wheat bread","sourdough","white bread"]),("Peanut butter",["peanut butter"]),("Banana",["banana","bananas"])],
     "method":"Toast bread, spread with peanut butter and top with sliced banana. Check allergies before serving."},
    {"name":"Tuna & cucumber salad","time":10,"icon":"salad","summary":"A simple lunch without cooking.",
     "ingredients":[("Canned tuna",["canned tuna","tuna can","tuna"]),("Cucumber",["cucumber","cucumbers"]),("Lemon",["lemon","lemons","lemon juice"])],
     "method":"Drain ready-to-eat canned tuna, wash and slice cucumber, and combine with lemon and seasoning."}
]

def meal_matches(items):
    eligible = [i for i in items if i["quantity"] > 0 and not i["is_expired"]]
    result=[]
    for recipe in RECIPES:
        matched,missing=[],[]
        for label, aliases in recipe["ingredients"]:
            candidates=[i for i in eligible if normalize(i["name"]) in aliases]
            if candidates:
                candidates.sort(key=lambda i:(i["expiry_days"] is None, i["expiry_days"] or 0, i["name"].casefold()))
                matched.append({"ingredient":label,"item":candidates[0]})
            else:
                missing.append(label)
        urgent=sum(i["item"]["is_expiring"] for i in matched)
        result.append({**recipe, "matched":matched, "missing":missing, "present":len(matched),
                       "total":len(recipe["ingredients"]), "urgent":urgent})
    return sorted(result,key=lambda r:(-r["present"],-r["urgent"],r["name"]))

def safe_import_rows(raw):
    if len(raw)>32768:
        raise ValueError("CSV is larger than 32 KB. Import smaller batches.")
    try:
        data=raw.decode("utf-8-sig")
        reader=csv.reader(io.StringIO(data,newline=""),strict=True)
        header=next(reader,None)
        if header != list(CSV_FIELDS):
            raise ValueError("Use Pantry's CSV export format with all eight columns.")
        rows=[]
        for fields in reader:
            if not fields or all(not f.strip() for f in fields):
                continue
            if len(fields)!=len(FORM_FIELDS):
                raise ValueError("Each CSV row must contain eight columns.")
            if len(rows)>=50:
                raise ValueError("Import no more than 50 rows at once.")
            if any("\x00" in f for f in fields):
                raise ValueError("CSV contains invalid characters.")
            rows.append(dict(zip(FORM_FIELDS,fields)))
        if not rows:
            raise ValueError("The CSV has no item rows.")
        return rows
    except UnicodeDecodeError as exc:
        raise ValueError("Use a UTF-8 CSV file.") from exc
    except csv.Error as exc:
        raise ValueError("Invalid CSV formatting.") from exc
