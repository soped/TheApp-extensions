"""Dinner planning: pantry, ingredient coverage, roulette, weekly plan, shopping trips and store plans.

Collections (organization-scoped database; one household per organization, like the list):
  shoppinglist_pantry   - {id, name, category, added_at, checked_at, expires_at, source_item}
  shoppinglist_plans    - one document per week: {week: "<monday>", days: {"<date>": {recipe_id, title,
                          servings, cooked}}}
  shoppinglist_settings - {kind: "settings", trips_per_week, store_threshold, default_servings}
  shoppinglist_history  - {id, recipe_id, title, date, action, user}: dishes kept, planned or cooked
  shoppinglist_trip_state - per week: {week, token, items, previous, cleared_at, cleared_by}: list
                          items whose trips were cleared (they stay on the list)
Documents are addressed by their own fields (id, week, kind): the shared API's organization-bound
database assigns _id itself and drops a caller-supplied one.

Dates are Danish calendar dates (YYYY-MM-DD). The app treats Danish local time as UTC+1;
offers are valid on a date when the date falls within their valid_from..valid_to (local).
"""

from datetime import date, datetime, time, timedelta, timezone
from itertools import combinations
import random
import uuid

from extensions.plugins.shoppinglist.api.v3 import _matching, _offers, _recipes, _store

PANTRY = "shoppinglist_pantry"
PLANS = "shoppinglist_plans"
SETTINGS = "shoppinglist_settings"
HISTORY = "shoppinglist_history"
TRIP_STATE = "shoppinglist_trip_state"

LOCAL_OFFSET = timedelta(hours=1)
RECENT_DAYS = 14
USE_SOON_DAYS = 2
QUICK_CHECK_MAX = 8
MAX_PANTRY = 400
MAX_STORES_PER_TRIP = 3
DEFAULT_SETTINGS = {"trips_per_week": 2, "store_threshold": 30.0, "default_servings": 4}
WEEKDAYS = ("Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag")
MODES = ("random", "have", "sale")

RANDOM = random.Random()  # tests replace it with a seeded instance


class InvalidRequest(_recipes.InvalidRecipe):
    pass


# ----- dates -----

def local_today(now):
    return (now + LOCAL_OFFSET).date()


def parse_date(value, field="date"):
    if not isinstance(value, str):
        raise InvalidRequest(f"{field} must be a date YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise InvalidRequest(f"{field} must be a date YYYY-MM-DD") from None


def week_start(value, now):
    """Monday of the week containing `value` (a YYYY-MM-DD) or of today."""
    day = parse_date(value, "week") if value not in (None, "") else local_today(now)
    return day - timedelta(days=day.weekday())


def moment(day):
    """Noon on a Danish date, as UTC (used for offer validity on that date)."""
    return datetime.combine(day, time(12), tzinfo=timezone.utc) - LOCAL_OFFSET


def offer_valid_on(offer, day):
    start, end = _offers.parse_time(offer.get("valid_from")), _offers.parse_time(offer.get("valid_to"))
    return ((start is None or (start + LOCAL_OFFSET).date() <= day)
            and (end is None or day <= (end + LOCAL_OFFSET).date()))


# ----- settings -----

def get_settings(db):
    stored = db.get_collection(SETTINGS).find_one({"kind": "settings"}) or {}
    return {key: stored.get(key, default) for key, default in DEFAULT_SETTINGS.items()}


def save_settings(db, body):
    settings = get_settings(db)
    if "trips_per_week" in body:
        value = body["trips_per_week"]
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4:
            raise InvalidRequest("trips_per_week must be 1, 2, 3 or 4")
        settings["trips_per_week"] = value
    if "store_threshold" in body:
        value = body["store_threshold"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000:
            raise InvalidRequest("store_threshold must be a number of kroner from 0 to 1000")
        settings["store_threshold"] = float(value)
    if "default_servings" in body:
        settings["default_servings"] = _recipes.parse_servings(body["default_servings"])
    db.get_collection(SETTINGS).replace_one({"kind": "settings"}, {"kind": "settings", **settings}, upsert=True)
    return settings


# ----- offers index (Sales Sniffer matching, pre-filtered for speed) -----

class OfferIndex:
    """Find matching offers for many names without scoring every offer for every name.

    A word only scores above 0 when it is a substring of an offer word, so offers are first
    narrowed by substring lookups in the vocabulary, then scored with _matching.score.
    """

    def __init__(self, offers):
        self.offers = list(offers)
        self.vocabulary = {}
        for index, offer in enumerate(self.offers):
            for word in set(_matching.tokens(offer.get("product")) + _matching.tokens(offer.get("description"))):
                self.vocabulary.setdefault(word, set()).add(index)
        self._scored = {}
        self._best = {}

    def scored(self, name):
        """[(score, offer)] of every offer that matches the name (any validity)."""
        if name not in self._scored:
            words = _matching.item_tokens(name)
            candidates = None
            for word in words:
                hits = set()
                for token, indexes in self.vocabulary.items():
                    if word in token:
                        hits |= indexes
                candidates = hits if candidates is None else candidates & hits
                if not candidates:
                    break
            result = []
            for index in sorted(candidates or ()):
                value = _matching.score(name, self.offers[index])
                if value > 0:
                    result.append((value, self.offers[index]))
            self._scored[name] = result
        return self._scored[name]

    def best(self, name, now):
        """Same result as _matching.best_deal(name, offers, now)[0], memoised."""
        key = (name, _offers.iso(now))
        if key not in self._best:
            self._best[key] = _matching.best_deal(name, [offer for _, offer in self.scored(name)], now)[0]
        return self._best[key]

    def by_store(self, name, day):
        """({store: cheapest well-matching offer valid on day}, reference price or None)."""
        scored = [(value, offer) for value, offer in self.scored(name) if offer_valid_on(offer, day)]
        if not scored:
            return {}, None
        top = max(value for value, _ in scored)
        tier = [offer for value, offer in scored if value >= top * _matching.TIER]
        stores = {}
        for offer in sorted(tier, key=lambda o: (o["price"], o["store"], o["id"])):
            stores.setdefault(offer["store"], offer)
        reference = max([offer["price"] for offer in tier]
                        + [offer["pre_price"] for offer in tier if isinstance(offer.get("pre_price"), (int, float))])
        return stores, reference


def current_index(db, now, refresh=True):
    if refresh:
        _store.refresh(db, now)
    return OfferIndex(_store.offers_and_status(db, now)[0])


def offer_tag(offer):
    """The sale badge shown next to an ingredient or list item."""
    if not offer:
        return None
    saving = None
    if isinstance(offer.get("pre_price"), (int, float)) and offer["pre_price"] > offer["price"]:
        saving = round(offer["pre_price"] - offer["price"], 2)
    return {"store": offer["store"], "store_name": offer["store_name"], "product": offer["product"],
            "price": offer["price"], "pre_price": offer.get("pre_price"), "currency": offer.get("currency", "DKK"),
            "quantity": offer.get("quantity", ""), "valid_to": offer.get("valid_to"), "saving": saving}


# ----- pantry -----

def _pantry_view(document, today):
    shelf = _recipes.shelf_life_days(document.get("category"))
    expires = date.fromisoformat(document["expires_at"])
    left = (expires - today).days
    status = "uncertain" if left < 0 else "use_soon" if left <= USE_SOON_DAYS and shelf <= 30 else "ok"
    return {"id": document["id"], "name": document["name"], "category": document.get("category", "andet"),
            "added_at": document.get("added_at"), "checked_at": document.get("checked_at"),
            "expires_at": document["expires_at"], "shelf_life_days": shelf, "days_left": left, "status": status,
            "source_item": document.get("source_item")}


def pantry(db, now):
    """Pantry entries, use-soon first. Staples are never stored: they are always assumed at home."""
    today = local_today(now)
    entries = [_pantry_view(doc, today) for doc in db.get_collection(PANTRY).find({})]
    order = {"use_soon": 0, "ok": 1, "uncertain": 2}
    entries.sort(key=lambda e: (order[e["status"]], e["days_left"], e["name"]))
    return entries


def quick_check(entries):
    """The few uncertain items worth asking about (most overdue first)."""
    uncertain = [entry for entry in entries if entry["status"] == "uncertain"]
    uncertain.sort(key=lambda entry: (entry["days_left"], entry["name"]))
    return uncertain[:QUICK_CHECK_MAX]


def add_to_pantry(db, name, now, category=None, source_item=None):
    """Add (or refresh) an item at home; staples are ignored. Returns the entry or None."""
    clean = _recipes.normalise_name(name)
    if not clean:
        raise InvalidRequest("name is required")
    guessed, staple = _recipes.classify(clean)
    if staple:
        return None
    category = category if category in _recipes.CATEGORIES else guessed
    if category == "andet" and guessed != "andet":
        category = guessed
    today = local_today(now)
    stamp = _offers.iso(now)
    expires = (today + timedelta(days=_recipes.shelf_life_days(category))).isoformat()
    collection = db.get_collection(PANTRY)
    for document in collection.find({}):
        if _recipes.normalise_name(document["name"]) == clean:
            collection.update_one({"id": document["id"]}, {"$set": {
                "category": category, "added_at": stamp, "checked_at": stamp, "expires_at": expires,
                "source_item": source_item or document.get("source_item")}})
            return _pantry_view(collection.find_one({"id": document["id"]}), today)
    if collection.count_documents({}) >= MAX_PANTRY:
        raise InvalidRequest(f"The pantry can hold at most {MAX_PANTRY} items", 409)
    identifier = uuid.uuid4().hex
    document = {"id": identifier, "name": clean, "category": category, "added_at": stamp,
                "checked_at": stamp, "expires_at": expires, "source_item": source_item}
    collection.insert_one(document)
    return _pantry_view(document, today)


def remove_source_item(db, item_id):
    """Un-checking a list item takes back the pantry entry that checking it created."""
    return db.get_collection(PANTRY).delete_many({"source_item": item_id}).deleted_count


def use_up(db, names):
    """Remove pantry entries matching the given ingredient names (a recipe was cooked)."""
    collection = db.get_collection(PANTRY)
    removed = []
    for document in collection.find({}):
        if any(_recipes.names_match(name, document["name"]) for name in names):
            collection.delete_one({"id": document["id"]})
            removed.append(document["name"])
    return sorted(removed)


def _pantry_id(body):
    value = body.get("id")
    if not isinstance(value, str) or not value or len(value) > 64:
        raise InvalidRequest("id is required")
    return value


def still_have(db, body, now):
    identifier = _pantry_id(body)
    collection = db.get_collection(PANTRY)
    document = collection.find_one({"id": identifier})
    if document is None:
        raise InvalidRequest("Pantry item not found", 404)
    today = local_today(now)
    extra = max(2, _recipes.shelf_life_days(document.get("category")) // 2)
    collection.update_one({"id": identifier}, {"$set": {
        "checked_at": _offers.iso(now), "expires_at": (today + timedelta(days=extra)).isoformat()}})
    return _pantry_view(collection.find_one({"id": identifier}), today)


def gone(db, body):
    identifier = _pantry_id(body)
    if db.get_collection(PANTRY).delete_one({"id": identifier}).deleted_count == 0:
        raise InvalidRequest("Pantry item not found", 404)
    return identifier


# ----- coverage: what is on the list or at home -----

class Household:
    """What is already on the shopping list (unchecked) or at home (pantry, not uncertain)."""

    def __init__(self, db, now):
        self.list_items = [item for item in _store.list_items(db) if not item["checked"]]
        self.pantry = [entry for entry in pantry(db, now) if entry["status"] != "uncertain"]
        self._memo = {}

    def where(self, ingredient):
        """'staple', 'list', 'home' or None (missing)."""
        if ingredient.get("pantry_staple"):
            return "staple"
        name = ingredient["name"]
        if name not in self._memo:
            found = None
            if any(_recipes.names_match(name, item["name"]) for item in self.list_items):
                found = "list"
            elif any(_recipes.names_match(name, entry["name"]) for entry in self.pantry):
                found = "home"
            self._memo[name] = found
        return self._memo[name]


def coverage(recipe, household, index, now):
    """Covered vs missing ingredients of a (scaled) recipe, with offers for the missing ones."""
    covered, missing, on_sale = [], [], []
    staples = []
    saving = 0.0
    for item in recipe["ingredients"]:
        where = household.where(item)
        label = {"name": item["name"], "amount": item["amount"], "unit": item["unit"],
                 "quantity": _recipes.format_amount(item["amount"], item["unit"])}
        if where == "staple":
            staples.append(item["name"])
            continue
        if where:
            covered.append({**label, "where": where})
            continue
        tag = offer_tag(index.best(item["name"], now)) if index else None
        missing.append({**label, "category": item["category"], "offer": tag})
        if tag:
            on_sale.append({"name": item["name"], **tag})
            saving += tag["saving"] or 0
    needed = len(covered) + len(missing)
    return {"covered": covered, "missing": missing, "on_sale": on_sale, "staples": staples,
            "covered_count": len(covered), "needed_count": needed,
            "covered_share": round(len(covered) / needed, 3) if needed else 1.0,
            "saving": round(saving, 2)}


# ----- history and recent dishes -----

def record(db, recipe, day, action, username, now):
    identifier = uuid.uuid4().hex
    db.get_collection(HISTORY).insert_one({
        "id": identifier, "recipe_id": recipe["id"], "title": recipe["title"],
        "date": day.isoformat(), "action": action, "user": username, "created_at": _offers.iso(now)})


def recent_ids(db, now):
    """Recipes kept or cooked within RECENT_DAYS before today, or in the plan from then to a week ahead.

    A planned day that is cleared again stops counting; its "planned" history entry is ignored.
    """
    today = local_today(now)
    earliest, latest = today - timedelta(days=RECENT_DAYS), today + timedelta(days=7)
    recent = set()
    for document in db.get_collection(HISTORY).find({}):
        if document.get("action") in ("kept", "cooked") and \
                earliest.isoformat() <= document.get("date", "") <= latest.isoformat():
            recent.add(document["recipe_id"])
    for document in db.get_collection(PLANS).find({}):
        for day, entry in (document.get("days") or {}).items():
            if earliest.isoformat() <= day <= latest.isoformat() and entry.get("recipe_id"):
                recent.add(entry["recipe_id"])
    return recent


# ----- roulette -----

def _filters(args):
    tags = args.get("tags") or ""
    if not isinstance(tags, str) or len(tags) > 200:
        raise InvalidRequest("tags must be a comma separated text")
    tags = {tag.strip().lower() for tag in tags.split(",") if tag.strip()}
    max_prep = args.get("max_prep")
    if max_prep in (None, ""):
        max_prep = None
    else:
        try:
            max_prep = int(max_prep)
        except (TypeError, ValueError):
            raise InvalidRequest("max_prep must be a number of minutes") from None
        if not 1 <= max_prep <= 1440:
            raise InvalidRequest("max_prep must be a number of minutes")
    exclude = args.get("exclude") or ""
    if not isinstance(exclude, str) or len(exclude) > 4000:
        raise InvalidRequest("exclude must be a comma separated list of recipe ids")
    favourites = str(args.get("favourites") or "").lower() in ("1", "true", "yes")
    return tags, max_prep, {value for value in exclude.split(",") if value}, favourites


def eligible(recipes, tags, max_prep, favourites=None):
    result = []
    for recipe in recipes:
        if tags and not tags <= set(recipe.get("tags") or []):
            continue
        if max_prep and (recipe.get("prep_minutes") or 0) > max_prep:
            continue
        if favourites is not None and recipe["id"] not in favourites:
            continue
        result.append(recipe)
    return result


def _rank(mode, entries):
    if mode == "have":
        entries.sort(key=lambda e: (-e["coverage"]["covered_share"], -e["coverage"]["covered_count"],
                                    len(e["coverage"]["missing"]), e["recipe"]["title"]))
    elif mode == "sale":
        entries.sort(key=lambda e: (-len(e["coverage"]["on_sale"]), -e["coverage"]["saving"],
                                    -e["coverage"]["covered_share"], e["recipe"]["title"]))
    return entries


def roulette(db, username, args, now, index=None):
    mode = args.get("mode") or "random"
    if mode not in MODES:
        raise InvalidRequest("mode must be random, have or sale")
    tags, max_prep, exclude, only_favourites = _filters(args)
    settings = get_settings(db)
    servings = _recipes.parse_servings(args.get("servings"), settings["default_servings"])
    favourites = _recipes.favourite_ids(db, username)
    recipes = [_recipes.public_recipe(doc, favourites) for doc in _recipes.visible_recipes(db, username)]
    matching = eligible(recipes, tags, max_prep, favourites if only_favourites else None)
    recent = recent_ids(db, now)
    fresh = [recipe for recipe in matching if recipe["id"] not in exclude and recipe["id"] not in recent]
    used_recent = False
    if not fresh:
        fresh = [recipe for recipe in matching if recipe["id"] not in exclude]
        used_recent = bool(fresh)
    base = {"mode": mode, "servings": servings, "candidates": len(matching),
            "recent_avoided": len([r for r in matching if r["id"] in recent]), "used_recent": used_recent}
    if not fresh:
        return {**base, "result": None, "ranked": [],
                "message": "No recipe matches these filters" if not matching else "Every matching recipe was shown"}
    index = index if index is not None else current_index(db, now)
    household = Household(db, now)
    if mode == "random":
        recipe = RANDOM.choice(fresh)
        entries = [{"recipe": _recipes.scale(recipe, servings)}]
        entries[0]["coverage"] = coverage(entries[0]["recipe"], household, index, now)
        ranked = []
    else:
        entries = []
        for recipe in fresh:
            scaled = _recipes.scale(recipe, servings)
            entries.append({"recipe": scaled, "coverage": coverage(scaled, household, index, now)})
        _rank(mode, entries)
        # A little luck among equally good dishes keeps the wheel fun.
        top = entries[0]["coverage"]
        ties = [e for e in entries[:5] if (e["coverage"]["covered_share"], len(e["coverage"]["on_sale"])) ==
                (top["covered_share"], len(top["on_sale"]))]
        entries.insert(0, entries.pop(entries.index(RANDOM.choice(ties))))
        ranked = [{"id": e["recipe"]["id"], "title": e["recipe"]["title"],
                   "covered": e["coverage"]["covered_count"], "needed": e["coverage"]["needed_count"],
                   "on_sale": len(e["coverage"]["on_sale"]), "saving": e["coverage"]["saving"]}
                  for e in entries[:10]]
    chosen = entries[0]
    return {**base, "result": {"recipe": chosen["recipe"], **chosen["coverage"]}, "ranked": ranked}


# ----- adding recipes' ingredients to the shopping list -----

def recipe_requests(raw):
    if not isinstance(raw, list) or not raw or len(raw) > 30:
        raise InvalidRequest("recipes must be a list of 1 to 30 {id, servings}")
    result = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise InvalidRequest("Each recipe must be an object {id, servings}")
        result.append({"id": entry.get("id"), "servings": entry.get("servings"), "date": entry.get("date")})
    return result


def add_recipes(db, username, requests, now, include_staples=False, any_owner=False, index=None):
    """Collect, scale and merge ingredients, skip staples/list/home, add the rest to the list."""
    settings = get_settings(db)
    entries = []
    for request in requests:
        document = _recipes.get_recipe(db, request["id"], username, any_owner=any_owner)
        recipe = _recipes.scale(_recipes.public_recipe(document),
                                request.get("servings") or settings["default_servings"])
        day = parse_date(request["date"]).isoformat() if request.get("date") else None
        ref = {"id": recipe["id"], "title": recipe["title"], "date": day}
        entries += [(item, ref) for item in recipe["ingredients"]]
    lines = _recipes.merge(entries)
    household = Household(db, now)
    collection = db.get_collection(_store.ITEMS)
    added, already, at_home, staples, to_add = [], [], [], [], []
    for line in lines:
        if line["pantry_staple"] and not include_staples:
            staples.append(line["name"])
            continue
        existing = next((item for item in household.list_items
                         if _recipes.names_match(line["name"], item["name"])), None)
        if existing:
            refs = list(existing["recipes"])
            refs += [ref for ref in line["recipes"] if all(ref["id"] != old["id"] for old in refs)]
            need = min([d for d in (existing["need_date"], line["need_date"]) if d], default=None)
            collection.update_one({"id": existing["id"]}, {"$set": {"recipes": refs, "need_date": need,
                                                                     "updated_at": _offers.iso(now)}})
            existing.update(recipes=refs, need_date=need)
            already.append(existing)
            continue
        if household.where({"name": line["name"], "pantry_staple": False}) == "home":
            at_home.append(line["name"])
            continue
        to_add.append(line)
    if collection.count_documents({}) + len(to_add) > _store.MAX_ITEMS:
        raise InvalidRequest(f"The list can hold at most {_store.MAX_ITEMS} items", 409)
    for line in to_add:
        added.append(_store.add_item(db, {"name": line["name"], "quantity": line["quantity"][:_store.MAX_QUANTITY]},
                                     username, now, category=line["category"], recipes=line["recipes"],
                                     need_date=line["need_date"], source="recipe"))
    index = index if index is not None else current_index(db, now)
    for item in added + already:
        item["offer"] = offer_tag(index.best(item["name"], now))
    return {"added": added, "already_on_list": already, "at_home": at_home, "staples": staples}


# ----- weekly dinner plan -----

def _plan_document(db, monday):
    return db.get_collection(PLANS).find_one({"week": monday.isoformat()}) or {
        "week": monday.isoformat(), "days": {}}


def _save_plan(db, document):
    db.get_collection(PLANS).replace_one(
        {"week": document["week"]},
        {key: value for key, value in document.items() if key not in ("_id", "organization_id")}, upsert=True)


def trip_dates(monday, count, today):
    """Shopping days of the week: evenly spread from Monday; past trips move to today."""
    offsets = sorted({(index * 7) // count for index in range(count)})
    dates = []
    for offset in offsets:
        day = monday + timedelta(days=offset)
        if day < today <= monday + timedelta(days=6):
            day = today
        if day not in dates:
            dates.append(day)
    return dates


def week_view(db, monday, now):
    document = _plan_document(db, monday)
    settings = get_settings(db)
    today = local_today(now)
    days = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        entry = (document.get("days") or {}).get(day.isoformat()) or {}
        days.append({"date": day.isoformat(), "weekday": WEEKDAYS[offset], "past": day < today,
                     "recipe": {"id": entry["recipe_id"], "title": entry.get("title", "")} if entry.get("recipe_id") else None,
                     "servings": entry.get("servings") or settings["default_servings"],
                     "cooked": bool(entry.get("cooked"))})
    return {"week": monday.isoformat(), "days": days, "settings": settings,
            "trips": [d.isoformat() for d in trip_dates(monday, settings["trips_per_week"], today)]}


def _day_in_week(body, field="date"):
    day = parse_date(body.get(field), field)
    return day, day - timedelta(days=day.weekday())


def set_day(db, body, username, now):
    day, monday = _day_in_week(body)
    document = _recipes.get_recipe(db, body.get("recipe_id"), username)
    servings = _recipes.parse_servings(body.get("servings"), get_settings(db)["default_servings"])
    plan = _plan_document(db, monday)
    plan.setdefault("days", {})[day.isoformat()] = {"recipe_id": document["id"], "title": document["title"],
                                                     "servings": servings, "cooked": False}
    _save_plan(db, plan)
    record(db, document, day, "planned", username, now)
    return week_view(db, monday, now)


def set_servings(db, body, now):
    day, monday = _day_in_week(body)
    servings = _recipes.parse_servings(body.get("servings"))
    plan = _plan_document(db, monday)
    entry = (plan.get("days") or {}).get(day.isoformat())
    if not entry:
        raise InvalidRequest("No dinner is planned that day", 404)
    entry["servings"] = servings
    _save_plan(db, plan)
    return week_view(db, monday, now)


def clear_day(db, body, now):
    day, monday = _day_in_week(body)
    plan = _plan_document(db, monday)
    if (plan.get("days") or {}).pop(day.isoformat(), None) is None:
        raise InvalidRequest("No dinner is planned that day", 404)
    _save_plan(db, plan)
    return week_view(db, monday, now)


def add_to_plan(db, body, username, now):
    """Roulette 'add to weekly plan': the first free day from today (or from Monday of a future week)."""
    monday = week_start(body.get("week"), now)
    today = local_today(now)
    plan = _plan_document(db, monday)
    for offset in range(7):
        day = monday + timedelta(days=offset)
        if day >= today and not (plan.get("days") or {}).get(day.isoformat()):
            return set_day(db, {**body, "date": day.isoformat()}, username, now), day.isoformat()
    raise InvalidRequest("Every remaining day of that week already has a dinner", 409)


def _main_ingredient(recipe):
    for item in recipe["ingredients"]:
        if item["category"] in ("kød", "fisk"):
            return item["name"].split()[-1]
    return "vegetar"


def autofill(db, body, username, now, index=None):
    """Fill the empty days (from today) with varied recipes favouring offers and what is at home."""
    monday = week_start(body.get("week"), now)
    today = local_today(now)
    settings = get_settings(db)
    servings = _recipes.parse_servings(body.get("servings"), settings["default_servings"])
    tags, max_prep, _, only_favourites = _filters(body)
    favourites = _recipes.favourite_ids(db, username)
    recipes = [_recipes.public_recipe(doc, favourites) for doc in _recipes.visible_recipes(db, username)]
    recipes = eligible(recipes, tags, max_prep, favourites if only_favourites else None)
    plan = _plan_document(db, monday)
    days = plan.setdefault("days", {})
    empty = [monday + timedelta(days=o) for o in range(7)
             if monday + timedelta(days=o) >= today and not days.get((monday + timedelta(days=o)).isoformat())]
    if not empty:
        return week_view(db, monday, now), []
    if not recipes:
        raise InvalidRequest("No recipe matches these filters", 404)
    index = index if index is not None else current_index(db, now)
    household = Household(db, now)
    recent = recent_ids(db, now)
    used = {entry["recipe_id"] for entry in days.values() if entry.get("recipe_id")}
    mains = [_main_ingredient(r) for r in recipes if r["id"] in used]
    scored = []
    for recipe in recipes:
        report = coverage(_recipes.scale(recipe, servings), household, index, now)
        value = len(report["on_sale"]) * 2 + report["covered_share"] * 3 + min(report["saving"], 50) / 25
        value += 1 if recipe["favourite"] else 0
        scored.append((value, recipe))
    filled = []
    for day in empty:
        options = []
        for value, recipe in scored:
            if recipe["id"] in used:
                continue
            penalty = (4 if recipe["id"] in recent else 0) + 3 * mains.count(_main_ingredient(recipe))
            options.append((value - penalty + RANDOM.random() * 1.5, recipe))
        if not options:
            break
        options.sort(key=lambda entry: (-entry[0], entry[1]["title"]))
        recipe = options[0][1]
        used.add(recipe["id"])
        mains.append(_main_ingredient(recipe))
        days[day.isoformat()] = {"recipe_id": recipe["id"], "title": recipe["title"], "servings": servings,
                                 "cooked": False}
        filled.append(day.isoformat())
    _save_plan(db, plan)
    for day in filled:
        entry = days[day]
        record(db, {"id": entry["recipe_id"], "title": entry["title"]}, date.fromisoformat(day), "planned",
               username, now)
    return week_view(db, monday, now), filled


def cooked(db, body, username, now):
    """Mark a planned dinner as cooked and take its ingredients out of the pantry."""
    day, monday = _day_in_week(body)
    plan = _plan_document(db, monday)
    entry = (plan.get("days") or {}).get(day.isoformat())
    if not entry:
        raise InvalidRequest("No dinner is planned that day", 404)
    document = _recipes.get_recipe(db, entry["recipe_id"], username, any_owner=True)
    names = [item["name"] for item in document["ingredients"] if not item["pantry_staple"]]
    removed = use_up(db, names)
    entry["cooked"] = True
    _save_plan(db, plan)
    record(db, document, day, "cooked", username, now)
    return week_view(db, monday, now), removed


def generate(db, body, username, now, index=None):
    """One step: the shopping list for every remaining, uncooked dinner of the week."""
    monday = week_start(body.get("week"), now)
    today = local_today(now)
    plan = _plan_document(db, monday)
    requests = []
    for day, entry in sorted((plan.get("days") or {}).items()):
        if entry.get("recipe_id") and not entry.get("cooked") and day >= today.isoformat():
            if db.get_collection(_recipes.RECIPES).find_one({"id": entry["recipe_id"]}) is None:
                continue  # the personal recipe was deleted after planning
            requests.append({"id": entry["recipe_id"], "servings": entry.get("servings"), "date": day})
    if not requests:
        raise InvalidRequest("No upcoming dinners are planned that week", 404)
    result = add_recipes(db, username, requests, now, include_staples=bool(body.get("include_staples")),
                         any_owner=True, index=index)
    return {**result, "week": monday.isoformat(), "dinners": len(requests)}


# ----- shopping trips and store plans -----

def assign_trips(items, dates, index):
    """{trip date: [items]}: each item goes to a trip on or before the day it is needed.

    Fresh items (short shelf life) take the latest such trip; others take the trip where a
    valid offer is cheapest (ties: the latest). Items without a date go on the first trip.
    """
    trips = {day: [] for day in dates}
    for item in items:
        need = date.fromisoformat(item["need_date"]) if item.get("need_date") else None
        candidates = [day for day in dates if need is None or day <= need] or dates[:1]
        if need is None:
            choice = dates[0]
        elif _recipes.is_fresh(item.get("category") or _recipes.classify(_recipes.normalise_name(item["name"]))[0]):
            choice = candidates[-1]
        else:
            best = None
            for day in candidates:
                stores, _ = index.by_store(item["name"], day)
                price = min((offer["price"] for offer in stores.values()), default=None)
                if price is not None and (best is None or price <= best[0]):
                    best = (price, day)
            choice = best[1] if best else candidates[-1]
        trips[choice].append(item)
    return trips


def _line(item, offer=None):
    return {"id": item["id"], "name": item["name"], "quantity": item.get("quantity", ""),
            "recipes": item.get("recipes") or [], "need_date": item.get("need_date"),
            "offer": offer_tag(offer) if offer else None}


def store_plans(items, day, index, threshold):
    """Plans visiting 1..3 stores (the cheapest store set of each size) and the recommended plan.

    Each item with an offer goes to the cheapest visited store that has it on offer; items on
    offer elsewhere count at their regular (reference) price, and items without any offer go to
    the store that is visited for the most items. The recommended plan adds a store only when
    that store saves at least `threshold` kroner more.
    """
    priced, unpriced = [], []
    for item in items:
        stores, reference = index.by_store(item["name"], day)
        (priced if stores else unpriced).append((item, stores, reference))
    available = [store for store in _offers.STORES if any(store in stores for _, stores, _ in priced)]
    reference_total = round(sum(reference for _, _, reference in priced), 2)
    plans = []
    for size in range(1, min(MAX_STORES_PER_TRIP, len(available)) + 1):
        best = None
        for subset in combinations(available, size):
            total, groups, regular = 0.0, {store: [] for store in subset}, []
            for item, stores, reference in priced:
                options = [(stores[s]["price"], subset.index(s), s) for s in subset if s in stores]
                if options:
                    price, _, store = min(options)
                    groups[store].append(_line(item, stores[store]))
                    total += price
                else:
                    regular.append(item)
                    total += reference
            if not all(groups.values()):
                continue  # a store with nothing to buy is the smaller plan
            if best is None or round(total, 2) < best[0]:
                best = (round(total, 2), subset, groups, regular)
        if best is None:
            break
        total, subset, groups, regular = best
        busiest = max(subset, key=lambda s: (len(groups[s]), -subset.index(s)))
        groups[busiest] += [_line(item) for item in regular] + [_line(item) for item, _, _ in unpriced]
        plans.append({
            "store_count": size, "total": total, "saving": round(reference_total - total, 2),
            "extra_saving": round(plans[-1]["total"] - total, 2) if plans else 0.0,
            "stores": [{"store": s, "store_name": _offers.STORES[s]["name"], "items": groups[s],
                        "total": round(sum(line["offer"]["price"] for line in groups[s] if line["offer"]), 2)}
                       for s in subset]})
    chosen = 0
    while (chosen + 1 < len(plans) and plans[chosen + 1]["extra_saving"] > 0
           and plans[chosen + 1]["extra_saving"] >= threshold):
        chosen += 1
    if not plans and items:
        plans.append({"store_count": 1, "total": 0.0, "saving": 0.0, "extra_saving": 0.0, "stores": [
            {"store": None, "store_name": "Any store", "items": [_line(item) for item in items], "total": 0.0}]})
    return {"plans": plans, "chosen": chosen if plans else None, "reference_total": reference_total,
            "priced_items": len(priced), "unpriced_items": len(unpriced)}


def trips(db, args, now, index=None):
    """Shopping trips of a week from the unchecked list: items per trip, split per store."""
    monday = week_start(args.get("week"), now)
    today = local_today(now)
    settings = get_settings(db)
    threshold = args.get("threshold")
    if threshold in (None, ""):
        threshold = settings["store_threshold"]
    else:
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            raise InvalidRequest("threshold must be a number of kroner") from None
        if not 0 <= threshold <= 1000:
            raise InvalidRequest("threshold must be a number of kroner from 0 to 1000")
    trips_per_week = args.get("trips")
    if trips_per_week in (None, ""):
        trips_per_week = settings["trips_per_week"]
    elif str(trips_per_week) not in ("1", "2", "3", "4"):
        raise InvalidRequest("trips must be 1, 2, 3 or 4")
    dates = trip_dates(monday, int(trips_per_week), today)
    end = monday + timedelta(days=6)
    state = _trip_state(db, monday)
    hidden = set(state.get("items") or []) if state else set()
    week = week_items(db, monday, today)
    items = [item for item in week if item["id"] not in hidden]
    cleared = None
    if state:
        cleared = {"at": state.get("cleared_at"), "by": state.get("cleared_by"),
                   "items": len(week) - len(items)}
    if index is None:
        _store.refresh(db, now)
        index = OfferIndex(_store.cached_offers(db))
    grouped = assign_trips(items, dates, index)
    result = []
    for number, day in enumerate(dates, start=1):
        following = dates[number] if number < len(dates) else end + timedelta(days=1)
        planned = store_plans(grouped[day], day, index, threshold)
        result.append({"trip": number, "date": day.isoformat(), "weekday": WEEKDAYS[day.weekday()],
                       "covers_until": (following - timedelta(days=1)).isoformat(),
                       "items": len(grouped[day]), **planned})
    return {"week": monday.isoformat(), "threshold": threshold, "trips_per_week": int(trips_per_week),
            "trips": result, "cleared": cleared}


def week_items(db, monday, today):
    """Unchecked list items that belong to the trips of the week starting `monday`."""
    end = monday + timedelta(days=6)
    current_week = monday <= today <= end
    items = []
    for item in _store.list_items(db):
        if item["checked"]:
            continue
        need = item.get("need_date")
        if need and not monday.isoformat() <= need <= end.isoformat():
            continue
        if not need and not current_week:
            continue
        items.append(item)
    return items


# ----- clearing the planned trips -----
#
# Trips are computed from the list, so "Clear all" on the trip planner stores which items were
# planned (shoppinglist_trip_state: {week, token, items: [item ids], cleared_at, cleared_by}).
# Those items stay on the list but get no trip or store split that week; items added later are
# planned as usual. undo_clear (with the token, within the undo window) or replan brings them back.

def _trip_state(db, monday):
    return db.get_collection(TRIP_STATE).find_one({"week": monday.isoformat()})


def clear_trips(db, body, username, now):
    monday = week_start(body.get("week"), now)
    week = monday.isoformat()
    state = _trip_state(db, monday)
    hidden = set(state.get("items") or []) if state else set()
    planned = [item["id"] for item in week_items(db, monday, local_today(now)) if item["id"] not in hidden]
    if not planned:
        return {"week": week, "cleared": 0, "undo": None}
    token = uuid.uuid4().hex
    document = {"week": week, "token": token, "items": sorted(hidden | set(planned)),
                "previous": sorted(hidden), "cleared_at": _offers.iso(now), "cleared_by": username}
    db.get_collection(TRIP_STATE).replace_one({"week": week}, document, upsert=True)
    return {"week": week, "cleared": len(planned), "undo": _store.undo_info(token, now)}


def undo_clear_trips(db, body, now):
    monday = week_start(body.get("week"), now)
    token = _store.undo_token(body)
    state = _trip_state(db, monday)
    if state is None or state.get("token") != token:
        raise InvalidRequest("Nothing to undo", 404)
    if _store.undo_expired(state, now):
        raise InvalidRequest("The undo has expired", 410)
    collection = db.get_collection(TRIP_STATE)
    previous = state.get("previous") or []
    if previous:
        collection.update_one({"week": monday.isoformat()}, {"$set": {"items": previous, "token": None}})
    else:
        collection.delete_one({"week": monday.isoformat()})
    return {"week": monday.isoformat(), "restored": True}


def replan_trips(db, body, now):
    monday = week_start(body.get("week"), now)
    removed = db.get_collection(TRIP_STATE).delete_one({"week": monday.isoformat()}).deleted_count
    return {"week": monday.isoformat(), "restored": bool(removed)}
