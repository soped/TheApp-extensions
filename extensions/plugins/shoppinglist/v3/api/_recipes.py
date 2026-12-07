"""Recipe and ingredient model shared by the Danish catalogue and personal recipes.

Recipe     {id, title, description, servings, prep_minutes, tags[], ingredients[], steps[],
            source, url, owner (None = shared catalogue, else the username)}
Ingredient {name (normalised Danish name), amount (number or None), unit, category, pantry_staple}

Units: g, kg, ml, dl, l, stk, spsk, tsk, pakke, dåse (or "" when no amount is given).
Ingredient names are normalised (lower case, synonyms folded, descriptors after a comma
dropped) so they match shopping list items and store offers with the Sales Sniffer
matching engine (_matching).

Collections (organization-scoped database):
  shoppinglist_recipes    - catalogue recipes (id "cat-<slug>", owner None) and personal recipes (uuid id)
  shoppinglist_meta       - {kind: "catalogue", version}: the seeded catalogue version
  shoppinglist_favourites - {username, recipe_id, created_at}

The shared API's organization-bound database assigns _id itself (a caller's _id is dropped) and its
find() returns a cursor that can only be iterated, so documents are addressed by their own fields
(id, kind, username + recipe_id) and cursors are turned into lists before use.
"""

from fractions import Fraction
import math
import re
import unicodedata
import uuid

from extensions.plugins.shoppinglist.api.v3 import _catalogue, _matching, _offers

RECIPES = "shoppinglist_recipes"
META = "shoppinglist_meta"
FAVOURITES = "shoppinglist_favourites"

UNITS = ("g", "kg", "ml", "dl", "l", "stk", "spsk", "tsk", "pakke", "dåse")
UNIT_ALIASES = {
    "g": "g", "gr": "g", "gram": "g", "kg": "kg", "kilo": "kg",
    "ml": "ml", "dl": "dl", "l": "l", "liter": "l", "cl": "cl",
    "stk": "stk", "styk": "stk", "styks": "stk", "fed": "stk", "skiver": "stk", "skive": "stk",
    "spsk": "spsk", "spiseske": "spsk", "spiseskefuld": "spsk", "spiseskefulde": "spsk",
    "tsk": "tsk", "teske": "tsk", "teskefuld": "tsk", "teskefulde": "tsk",
    "pakke": "pakke", "pakker": "pakke", "pk": "pakke", "bakke": "pakke", "bakker": "pakke",
    "dåse": "dåse", "dåser": "dåse", "ds": "dåse",
}
# Unit -> (family, factor to the family's base unit). Count units never merge with each other.
FAMILY = {"g": ("mass", 1), "kg": ("mass", 1000), "ml": ("volume", 1), "cl": ("volume", 10),
          "dl": ("volume", 100), "l": ("volume", 1000), "spsk": ("volume", 15), "tsk": ("volume", 5),
          "stk": ("stk", 1), "pakke": ("pakke", 1), "dåse": ("dåse", 1), "": ("none", 1)}
COUNT_UNITS = {"stk", "pakke", "dåse"}

CATEGORIES = ("kød", "fisk", "mejeri", "grønt", "frugt", "brød", "kolonial", "frost", "krydderi", "andet")
# Estimated shelf life after purchase in days, per category (drives "use soon" hints).
SHELF_LIFE_DAYS = {"kød": 3, "fisk": 2, "mejeri": 7, "grønt": 7, "frugt": 7, "brød": 4, "kolonial": 180,
                   "frost": 90, "krydderi": 365, "andet": 30}
FRESH_DAYS = 4  # categories with a shelf life up to this are bought as late as possible

TAGS = ("hverdag", "vegetar", "børnevenlig", "hurtig", "fisk", "gæster", "billig", "klassiker")

MAX_TITLE = 120
MAX_DESCRIPTION = 1000
MAX_INGREDIENTS = 60
MAX_STEPS = 40
MAX_STEP = 1000
MAX_NAME = 100
MAX_PERSONAL = 500
MAX_PASTE = 20000


class InvalidRecipe(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# ----- names, categories and staples -----

def _plain(text):
    return " ".join(unicodedata.normalize("NFKC", text).lower().split())


SYNONYMS = {
    "hakket grisekød": "hakket svinekød", "grisekød": "svinekød", "hakket kalv og flæsk": "hakket grise- og kalvekød",
    "hakket kalv- og flæsk": "hakket grise- og kalvekød", "fed hvidløg": "hvidløg", "hvidløgsfed": "hvidløg",
    "kartoffel": "kartofler", "gulerod": "gulerødder", "løget": "løg", "æggene": "æg", "ægget": "æg",
    "tomat": "tomater", "citronen": "citron", "peberfrugter": "peberfrugt", "rød peberfrugt": "peberfrugt",
    "squashen": "squash", "porre": "porrer", "olivenolie": "olie", "rapsolie": "olie", "madolie": "olie",
    "sort peber": "peber", "friskkværnet peber": "peber", "groft salt": "salt", "flagesalt": "salt",
    "mel": "hvedemel", "vand": "vand", "kogt vand": "vand", "piskefløde 38%": "piskefløde",
    "fløde 38%": "piskefløde", "madlavningsfløde": "madlavningsfløde", "sødmælk": "mælk",
    "letmælk": "mælk", "minimælk": "mælk", "skummetmælk": "mælk",
}

# Normalised ingredient name -> (category, pantry_staple). Unknown names fall back to keywords.
INGREDIENTS = {}


def _register(category, staple, names):
    for name in names.split("|"):
        INGREDIENTS[name] = (category, staple)


_register("krydderi", True, "salt|peber|karry|paprika|oregano|timian|laurbærblad|spidskommen|kanel|"
          "muskatnød|chiliflager|stødt koriander|gurkemeje|allehånde|basilikum tørret|rosmarin tørret|"
          "hvidløgspulver|cayennepeber|sennepsfrø|nelliker|enebær|tørret persille|garam masala")
_register("kolonial", True, "olie|sukker|hvedemel|vand|eddike|bouillon|hønsebouillon|grøntsagsbouillon|"
          "oksebouillon|fiskebouillon|sojasauce|maizena|sovsekulør|bagepulver|ketchup|sennep|"
          "worcestershiresauce|tomatpuré|honning|brun farin|rasp|majsstivelse|groft sennep|dijonsennep")
_register("kød", False, "hakket svinekød|hakket oksekød|hakket grise- og kalvekød|hakket kalvekød|"
          "hakket kyllingekød|svinekød|oksekød|kyllingebryst|kyllingelår|hel kylling|høne|bacon|"
          "stegeflæsk|flæskesteg|medisterpølse|pølser|wienerpølser|hamburgerryg|skinke|kalkunbryst|"
          "svinemørbrad|svinekoteletter|oksekødstern|culottesteg|kalvekød|røget flæsk|svinenakke|"
          "spegepølse|leverpostej|hakket lammekød|svinekam|pålægsskinke|chorizo|"
          "kyllingeinderfilet|oksefilet|tykstegsbøffer|kogt skinke|kødpølse")
_register("fisk", False, "torskefilet|laksefilet|rødspættefilet|fiskefars|rejer|tun i vand|makrel i tomat|"
          "røget laks|sej|kuller|fiskefilet|pangasius|røget makrel")
_register("mejeri", False, "mælk|piskefløde|madlavningsfløde|creme fraiche|smør|æg|revet ost|parmesan|"
          "mozzarella|feta|skyr|yoghurt naturel|flødeost|cheddar|smøreost|mascarpone|hytteost|"
          "kærnemælk|margarine|ricotta|halloumi|revet mozzarella|piskefløde eller mælk")
_register("grønt", False, "løg|rødløg|hvidløg|kartofler|gulerødder|porrer|selleri|bladselleri|persille|"
          "purløg|dild|basilikum|tomater|cherrytomater|agurk|peberfrugt|squash|aubergine|broccoli|"
          "blomkål|hvidkål|rødkål|spidskål|grønkål|spinat|salat|icebergsalat|champignon|svampe|"
          "forårsløg|ingefær|chili|majs|bønnespirer|pastinak|knoldselleri|rødbeder|søde kartofler|"
          "babyspinat|rucola|græskar|koriander|bønner grønne|asparges|avocado|kartofler faste|"
          "skalotteløg|frisk timian|frisk rosmarin|hokkaido|ærter friske")
_register("frugt", False, "citron|lime|æbler|appelsin|bananer|rosiner|svesker|tranebær|ananas")
_register("brød", False, "rugbrød|franskbrød|burgerboller|pitabrød|tortillas|flutes|tarteletter|"
          "pizzadej|butterdej|wrap|naanbrød|hotdogbrød|tærtedej|boller")
_register("frost", False, "ærter|frosne ærter|ærter og gulerødder|frossen spinat|majs frost|wokgrønt|"
          "frosne grøntsager|frosne bønner|grøntsagsblanding|pommes frites|kartoffelbåde")
_register("kolonial", False, "spaghetti|pasta|penne|lasagneplader|makaroni|ris|basmatiris|risottoris|"
          "jasminris|nudler|ægnudler|hakkede tomater|flåede tomater|kokosmælk|kidneybønner|"
          "kikærter|røde linser|grønne linser|gule ærter|bulgur|couscous|tacoskaller|tacokrydderi|"
          "pesto|tomatsauce|passata|syltede rødbeder|rødkål på glas|asier|agurkesalat|remoulade|"
          "mayonnaise|sorte bønner|hvide bønner|bønner i tomat|havregryn|mango chutney|"
          "tomatketchup|karrypasta|rød karrypasta|peanuts|cashewnødder|hvidvin|rødvin|kapers|"
          "oliven|soltørrede tomater|majs på dåse|asparges på dåse|ristede løg|kartoffelmos pulver|"
          "risengrød ris|grødris|tomatsuppe|tortillachips|salsa|bønnemix|fuldkornspasta|ribsgelé")

KEYWORDS = (  # (suffix or word, category) for names outside INGREDIENTS
    ("pølse", "kød"), ("pølser", "kød"), ("kød", "kød"), ("flæsk", "kød"), ("bøf", "kød"), ("steg", "kød"), ("kylling", "kød"),
    ("filet", "kød"), ("fars", "kød"), ("laks", "fisk"), ("torsk", "fisk"), ("fisk", "fisk"), ("rejer", "fisk"),
    ("sild", "fisk"), ("mælk", "mejeri"), ("ost", "mejeri"), ("fløde", "mejeri"), ("yoghurt", "mejeri"),
    ("smør", "mejeri"), ("brød", "brød"), ("boller", "brød"), ("kål", "grønt"), ("løg", "grønt"),
    ("salat", "grønt"), ("svampe", "grønt"), ("bær", "frugt"), ("æble", "frugt"), ("frost", "frost"),
    ("frosne", "frost"), ("frossen", "frost"), ("dåse", "kolonial"), ("pasta", "kolonial"), ("ris", "kolonial"),
    ("mel", "kolonial"), ("krydderi", "krydderi"), ("sauce", "kolonial"), ("tomater", "grønt"),
)


def normalise_name(text):
    """Normalised ingredient/item name: 'Løg, finthakket' -> 'løg', 'Hakket grisekød' -> 'hakket svinekød'."""
    if not isinstance(text, str):
        return ""
    name = _plain(text)
    name = re.sub(r"\([^)]*\)", " ", name)
    name = name.split(",")[0]
    name = re.sub(r"[^\w\s%\-]", " ", name)
    name = " ".join(name.split()).strip("- ")
    name = re.sub(r"^(ca|evt|cirka)\s+", "", name)
    return SYNONYMS.get(name, name)[:MAX_NAME]


def classify(name):
    """(category, pantry_staple) of a normalised name."""
    if name in INGREDIENTS:
        return INGREDIENTS[name]
    words = [word for word in name.split() if word not in _matching.STOPWORDS]
    known = [INGREDIENTS[word] for word in words if word in INGREDIENTS]
    if known and len(known) == len(words) and all(staple for _, staple in known):
        return known[-1][0], True  # e.g. "salt og peber"
    for word in reversed(words):
        if word in INGREDIENTS:
            return INGREDIENTS[word][0], False
    for key, category in KEYWORDS:
        if any(word.endswith(key) or word.startswith(key) for word in words):
            return category, False
    return "andet", False


def shelf_life_days(category):
    return SHELF_LIFE_DAYS.get(category, SHELF_LIFE_DAYS["andet"])


def is_fresh(category):
    return shelf_life_days(category) <= FRESH_DAYS


def _word_hit(word, candidates):
    """Sales Sniffer word score, but words under 4 letters must match exactly ('løg' is not 'hvidløg')."""
    if len(word) < 4:
        return 3 if word in candidates else 0
    return _matching._word_score(word, candidates)


def names_match(first, second):
    """Do an ingredient and a list/pantry item name mean the same thing? Every word of the shorter
    name must match a word of the longer one (exactly, or as a Danish compound part)."""
    a, b = _matching.item_tokens(normalise_name(first)), _matching.item_tokens(normalise_name(second))
    if not a or not b:
        return False
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return all(_word_hit(word, long_) >= 2 for word in short)


# ----- amounts and units -----

_FRACTIONS = {"½": Fraction(1, 2), "¼": Fraction(1, 4), "¾": Fraction(3, 4), "⅓": Fraction(1, 3), "⅔": Fraction(2, 3)}
_NUMBER = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+\s*[½¼¾⅓⅔]|\d+(?:[.,]\d+)?|[½¼¾⅓⅔])"
_AMOUNT = re.compile(rf"^\s*(?:ca\.?\s+)?({_NUMBER})(?:\s*-\s*({_NUMBER}))?\s*")


def _number(text):
    text = text.strip().replace(",", ".")
    total = Fraction(0)
    for part in text.split():
        for symbol, value in _FRACTIONS.items():
            if part.endswith(symbol):
                total += value
                part = part[: -len(symbol)]
        if part:
            total += Fraction(part)
    return float(total)


def parse_line(line):
    """'500 g hakket svinekød' -> {name, amount, unit}; None for an empty line."""
    if not isinstance(line, str):
        return None
    text = " ".join(line.replace("\t", " ").split()).lstrip("-•*· ").strip()
    if not text:
        return None
    amount, unit = None, ""
    match = _AMOUNT.match(text)
    if match:
        low = _number(match.group(1))
        high = _number(match.group(2)) if match.group(2) else None
        amount = max(low, high or 0)
        text = text[match.end():]
    head = text.split(" ", 1)
    word = head[0].lower().rstrip(".")
    if word in UNIT_ALIASES and len(head) > 1:
        unit = UNIT_ALIASES[word]
        text = head[1]
        if unit == "cl":
            unit, amount = "ml", (amount * 10 if amount is not None else None)
    elif amount is not None:
        unit = "stk"
    if amount is not None and amount <= 0:
        amount = None
    return {"name": normalise_name(text), "amount": round(amount, 3) if amount is not None else None,
            "unit": unit if amount is not None else ""}


def ingredient(name, amount=None, unit="", category=None, pantry_staple=None):
    """A complete, validated ingredient; category and staple default from the name."""
    clean = normalise_name(name)
    if not clean:
        raise InvalidRecipe("Every ingredient needs a name")
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float))
                               or not math.isfinite(amount) or amount <= 0 or amount > 100000):
        raise InvalidRecipe(f"Amount of {clean} must be a positive number")
    unit = unit or ""
    if unit not in UNITS and unit != "":
        raise InvalidRecipe(f"Unit of {clean} must be one of {', '.join(UNITS)}")
    if amount is None:
        unit = ""
    elif not unit:
        unit = "stk"
    guessed_category, guessed_staple = classify(clean)
    if category is not None and category not in CATEGORIES:
        raise InvalidRecipe(f"Category of {clean} must be one of {', '.join(CATEGORIES)}")
    if pantry_staple is not None and not isinstance(pantry_staple, bool):
        raise InvalidRecipe("pantry_staple must be true or false")
    return {"name": clean, "amount": round(float(amount), 3) if amount is not None else None, "unit": unit,
            "category": category or guessed_category,
            "pantry_staple": guessed_staple if pantry_staple is None else pantry_staple}


def scale_amount(amount, unit, factor):
    if amount is None:
        return None
    value = amount * factor
    if unit in ("g", "ml"):
        return float(max(1, round(value)))
    return round(value, 2)


def scale(recipe, servings):
    """A copy of the recipe with every amount scaled to `servings` portions."""
    servings = parse_servings(servings, recipe["servings"])
    factor = servings / recipe["servings"]
    copy = dict(recipe)
    copy["ingredients"] = [{**item, "amount": scale_amount(item["amount"], item["unit"], factor)}
                           for item in recipe["ingredients"]]
    copy["servings"] = servings
    copy["base_servings"] = recipe["servings"]
    return copy


def parse_servings(value, default=4):
    if value in (None, ""):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise InvalidRecipe("servings must be a whole number from 1 to 40") from None
    if isinstance(value, bool) or isinstance(value, float) and value != number or not 1 <= number <= 40:
        raise InvalidRecipe("servings must be a whole number from 1 to 40")
    return number


def _decimal(value):
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def format_amount(amount, unit):
    """'1 kg', '1,5 dl', '2 stk', '' (no amount)."""
    if amount is None:
        return ""
    if unit == "g" and amount >= 1000:
        return f"{_decimal(amount / 1000)} kg"
    if unit == "ml" and amount >= 1000:
        return f"{_decimal(amount / 1000)} l"
    if unit == "ml" and amount >= 100:
        return f"{_decimal(amount / 100)} dl"
    return f"{_decimal(amount)} {unit}"


def merge(entries):
    """Merge scaled ingredients of several recipes.

    entries: [(ingredient, recipe_ref)] with recipe_ref {id, title, date?}. Returns one line per
    normalised name: {name, category, pantry_staple, parts: [{amount, unit}], quantity, recipes, need_date}.
    Amounts of the same unit add up; units of one family (g/kg, ml/dl/l/spsk/tsk) are converted to the
    base unit; count units (stk, pakke, dåse) are rounded up to whole numbers for shopping.
    """
    lines = {}
    order = []
    for item, ref in entries:
        key = item["name"]
        if key not in lines:
            lines[key] = {"name": key, "category": item["category"], "pantry_staple": item["pantry_staple"],
                          "groups": {}, "recipes": [], "need_date": None}
            order.append(key)
        line = lines[key]
        line["pantry_staple"] = line["pantry_staple"] and item["pantry_staple"]
        family, factor = FAMILY.get(item["unit"], ("none", 1))
        group = line["groups"].setdefault(family, {"units": set(), "base": 0.0, "amount": 0.0, "known": False})
        if item["amount"] is not None:
            group["units"].add(item["unit"])
            group["base"] += item["amount"] * factor
            group["amount"] += item["amount"]
            group["known"] = True
        if ref and all(existing["id"] != ref["id"] for existing in line["recipes"]):
            line["recipes"].append({"id": ref["id"], "title": ref["title"]})
        date = (ref or {}).get("date")
        if date and (line["need_date"] is None or date < line["need_date"]):
            line["need_date"] = date
    result = []
    for key in order:
        line = lines.pop(key)
        parts = []
        for family, group in line.pop("groups").items():
            if not group["known"]:
                continue
            if len(group["units"]) == 1:
                unit = next(iter(group["units"]))
                amount = group["amount"]
            else:
                unit = "g" if family == "mass" else "ml"
                amount = group["base"]
            if unit in COUNT_UNITS:
                amount = float(math.ceil(amount - 1e-9))
            elif unit in ("g", "ml"):
                amount = float(round(amount))
            else:
                amount = round(amount, 2)
            if unit == "kg":
                unit, amount = "g", float(round(amount * 1000))
            if unit in ("l", "dl"):
                amount, unit = float(round(amount * FAMILY[unit][1])), "ml"
            parts.append({"amount": amount, "unit": unit})
        line["parts"] = parts
        line["quantity"] = " + ".join(format_amount(part["amount"], part["unit"]) for part in parts)
        result.append(line)
    return result


# ----- recipe documents -----

def public_recipe(document, favourites=()):
    return {
        "id": document["id"], "title": document["title"], "description": document.get("description", ""),
        "servings": document["servings"], "prep_minutes": document.get("prep_minutes"),
        "tags": list(document.get("tags") or []), "ingredients": [dict(item) for item in document["ingredients"]],
        "steps": list(document.get("steps") or []), "source": document.get("source", ""),
        "url": document.get("url", ""), "owner": document.get("owner"),
        "personal": document.get("owner") is not None, "favourite": document["id"] in favourites,
        "created_at": document.get("created_at"), "updated_at": document.get("updated_at"),
    }


def summary(recipe):
    return {"id": recipe["id"], "title": recipe["title"], "servings": recipe["servings"],
            "prep_minutes": recipe.get("prep_minutes"), "tags": list(recipe.get("tags") or []),
            "personal": recipe.get("owner") is not None}


def catalogue_documents():
    documents = []
    for entry in _catalogue.RECIPES:
        ingredients = [ingredient(**parse_line(line)) for line in entry["ingredients"]]
        documents.append({
            "id": "cat-" + entry["slug"], "title": entry["title"],
            "description": entry["description"], "servings": entry["servings"], "prep_minutes": entry["prep"],
            "tags": list(entry["tags"]), "ingredients": ingredients, "steps": list(entry["steps"]),
            "source": _catalogue.SOURCE, "url": "", "owner": None, "created_at": None, "updated_at": None})
    return documents


def ensure_catalogue(db):
    """Seed (or upgrade) the shared catalogue once per catalogue version; personal recipes are untouched."""
    meta = db.get_collection(META)
    current = meta.find_one({"kind": "catalogue"})
    if current and current.get("version") == _catalogue.VERSION:
        return False
    recipes = db.get_collection(RECIPES)
    for document in catalogue_documents():
        recipes.replace_one({"id": document["id"]}, document, upsert=True)
    meta.replace_one({"kind": "catalogue"}, {"kind": "catalogue", "version": _catalogue.VERSION}, upsert=True)
    return True


def favourite_ids(db, username):
    return {doc["recipe_id"] for doc in db.get_collection(FAVOURITES).find({"username": username})}


def visible_recipes(db, username):
    """Catalogue plus the user's personal recipes (raw documents), catalogue first, by title."""
    ensure_catalogue(db)
    collection = db.get_collection(RECIPES)
    documents, seen = [], set()
    for document in list(collection.find({"owner": None})) + list(collection.find({"owner": username})):
        if document["id"] not in seen:  # two racing first seeds may upsert a catalogue recipe twice
            seen.add(document["id"])
            documents.append(document)
    documents.sort(key=lambda doc: (doc.get("owner") is not None, doc["title"].lower(), doc["id"]))
    return documents


def get_recipe(db, recipe_id, username=None, any_owner=False):
    """A recipe the user may see (catalogue or own); any_owner allows household members' recipes."""
    if not isinstance(recipe_id, str) or not recipe_id or len(recipe_id) > 80:
        raise InvalidRecipe("recipe id is required")
    ensure_catalogue(db)
    document = db.get_collection(RECIPES).find_one({"id": recipe_id})
    if document is None or not (any_owner or document.get("owner") in (None, username)):
        raise InvalidRecipe("Recipe not found", 404)
    return document


def _text(body, field, limit, required=False):
    value = body.get(field, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidRecipe(f"{field} must be text")
    value = value.strip()
    if required and not value:
        raise InvalidRecipe(f"{field} is required")
    if len(value) > limit:
        raise InvalidRecipe(f"{field} must be at most {limit} characters")
    return value


def validate(body):
    """Personal recipe fields from a request body (raises InvalidRecipe)."""
    title = " ".join(_text(body, "title", MAX_TITLE, True).split())
    description = _text(body, "description", MAX_DESCRIPTION)
    url = _text(body, "url", 500)
    if url and not re.match(r"^https?://", url):
        raise InvalidRecipe("url must start with http:// or https://")
    servings = parse_servings(body.get("servings"), 4)
    prep = body.get("prep_minutes")
    if prep in (None, ""):
        prep = None
    elif isinstance(prep, bool) or not isinstance(prep, int) or not 0 < prep <= 1440:
        raise InvalidRecipe("prep_minutes must be a whole number of minutes from 1 to 1440")
    tags = body.get("tags") or []
    if not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags) or len(tags) > 12:
        raise InvalidRecipe("tags must be a list of at most 12 words")
    tags = sorted({" ".join(tag.lower().split())[:30] for tag in tags if tag.strip()})
    raw_ingredients = body.get("ingredients")
    if not isinstance(raw_ingredients, list) or not raw_ingredients or len(raw_ingredients) > MAX_INGREDIENTS:
        raise InvalidRecipe(f"ingredients must be a list of 1 to {MAX_INGREDIENTS} ingredients")
    ingredients = []
    for raw in raw_ingredients:
        if isinstance(raw, str):
            parsed = parse_line(raw)
            if parsed is None:
                continue
            ingredients.append(ingredient(**parsed))
        elif isinstance(raw, dict):
            ingredients.append(ingredient(raw.get("name"), raw.get("amount"), raw.get("unit") or "",
                                          raw.get("category"), raw.get("pantry_staple")))
        else:
            raise InvalidRecipe("Each ingredient must be an object or a line of text")
    if not ingredients:
        raise InvalidRecipe("ingredients must not be empty")
    steps = body.get("steps") or []
    if not isinstance(steps, list) or len(steps) > MAX_STEPS or any(not isinstance(s, str) for s in steps):
        raise InvalidRecipe(f"steps must be a list of at most {MAX_STEPS} texts")
    steps = [step.strip() for step in steps if step.strip()]
    if any(len(step) > MAX_STEP for step in steps):
        raise InvalidRecipe(f"Each step must be at most {MAX_STEP} characters")
    return {"title": title, "description": description, "servings": servings, "prep_minutes": prep,
            "tags": tags, "ingredients": ingredients, "steps": steps, "url": url}


def create(db, body, username, now):
    fields = validate(body)
    collection = db.get_collection(RECIPES)
    if collection.count_documents({"owner": username}) >= MAX_PERSONAL:
        raise InvalidRecipe(f"You can keep at most {MAX_PERSONAL} personal recipes", 409)
    identifier = uuid.uuid4().hex
    stamp = _offers.iso(now)
    document = {"id": identifier, **fields, "source": "personal", "owner": username,
                "created_at": stamp, "updated_at": stamp}
    collection.insert_one(document)
    return document


def _own(db, body, username):
    document = get_recipe(db, body.get("id"), username)
    if document.get("owner") != username:
        raise InvalidRecipe("Catalogue recipes cannot be changed; favourite or copy them instead", 403)
    return document


def update(db, body, username, now):
    document = _own(db, body, username)
    fields = validate(body)
    updated = {key: value for key, value in document.items() if key not in ("_id", "organization_id")}
    updated.update(fields, updated_at=_offers.iso(now))
    db.get_collection(RECIPES).replace_one({"id": document["id"]}, updated)
    return updated


def delete(db, body, username):
    document = _own(db, body, username)
    db.get_collection(RECIPES).delete_one({"id": document["id"]})
    db.get_collection(FAVOURITES).delete_many({"recipe_id": document["id"]})
    return document["id"]


def set_favourite(db, body, username, now):
    document = get_recipe(db, body.get("id"), username)
    favourite = body.get("favourite")
    if not isinstance(favourite, bool):
        raise InvalidRecipe("favourite must be true or false")
    key = {"username": username, "recipe_id": document["id"]}
    collection = db.get_collection(FAVOURITES)
    if favourite:
        collection.replace_one(key, {**key, "created_at": _offers.iso(now)}, upsert=True)
    else:
        collection.delete_many(key)
    return favourite


# ----- plain-text recipe parsing -----

_INGREDIENT_HEADERS = re.compile(r"^(ingredienser|ingredients|du skal bruge|indkøb)\b", re.I)
_STEP_HEADERS = re.compile(r"^(fremgangsmåde|sådan gør du|tilberedning|metode|method|instructions|"
                           r"vejledning|opskrift)\b", re.I)
_SERVINGS = re.compile(r"(?:til\s+|antal:?\s*)?(\d{1,2})\s*(?:personer|pers\.?|portioner|port\.?)\b", re.I)
_PREP = re.compile(r"(\d{1,4})\s*(?:min\.?|minutter)\b", re.I)
_HOURS = re.compile(r"(\d{1,2})\s*(?:timer|time|t\.)\b", re.I)


def _looks_like_ingredient(line):
    if _AMOUNT.match(line):
        return True
    first = line.split(" ", 1)[0].lower().rstrip(".")
    return first in UNIT_ALIASES or normalise_name(line) in INGREDIENTS


def parse_text(text):
    """Best-effort structure from a pasted plain-text recipe; the user corrects it before saving."""
    if not isinstance(text, str) or not text.strip():
        raise InvalidRecipe("text is required")
    if len(text) > MAX_PASTE:
        raise InvalidRecipe(f"text must be at most {MAX_PASTE} characters")
    lines = [" ".join(line.split()) for line in text.replace("\r", "").split("\n")]
    lines = [line for line in lines if line]
    title, servings, prep = "", None, None
    section = None
    ingredients, steps, unparsed = [], [], []
    for index, line in enumerate(lines):
        bare = line.rstrip(":").strip()
        if _INGREDIENT_HEADERS.match(bare) and len(bare) < 40:
            section = "ingredients"
            continue
        if _STEP_HEADERS.match(bare) and len(bare) < 40:
            section = "steps"
            continue
        meta = False
        if servings is None and (found := _SERVINGS.search(line)) and len(line) < 60:
            servings, meta = int(found.group(1)), True
        if prep is None and len(line) < 60 and ((found := _PREP.search(line)) or _HOURS.search(line)):
            hours = _HOURS.search(line)
            minutes = int(found.group(1)) if found else 0
            prep, meta = minutes + (int(hours.group(1)) * 60 if hours else 0), True
        if meta:
            continue
        if index == 0 and not title and not _looks_like_ingredient(line):
            title = line[:MAX_TITLE]
            continue
        if section == "ingredients" or (section is None and _looks_like_ingredient(line)):
            parsed = parse_line(line)
            if parsed and parsed["name"]:
                ingredients.append(ingredient(**parsed))
            else:
                unparsed.append(line)
        else:
            step = re.sub(r"^(\d{1,2}[.)]|-|•)\s*", "", line)
            if step:
                steps.append(step[:MAX_STEP])
    if not 1 <= (servings or 4) <= 40:
        servings = None
    if prep is not None and not 0 < prep <= 1440:
        prep = None
    return {"title": title, "description": "", "servings": servings or 4, "prep_minutes": prep, "tags": [],
            "ingredients": ingredients[:MAX_INGREDIENTS], "steps": steps[:MAX_STEPS], "unparsed": unparsed}
