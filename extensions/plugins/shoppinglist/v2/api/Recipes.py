"""/api/v2/shoppinglist/Recipes/ - Danish recipe catalogue and the user's personal recipes.

GET ?q=&tags=hurtig,vegetar&max_prep=30&favourites=1&personal=1
    -> {"recipes": [summary + favourite/personal flags + ingredient count], "total", "tags", "units", "categories"}
GET ?id=<recipe id>&servings=<n> -> {"recipe": full recipe scaled to n servings (base_servings = original)}
POST {"action": "create", title, description?, servings, prep_minutes?, tags[], ingredients[], steps[], url?}
                                                 -> 201 {"recipe"}
POST {"action": "update", "id", ...same fields}  -> 200 {"recipe"}   (own personal recipes only)
POST {"action": "delete", "id"}                  -> 200 {"deleted": id}
POST {"action": "favourite", "id", "favourite": bool} -> 200 {"id", "favourite"}
POST {"action": "parse", "text"}                 -> 200 {"draft": parsed recipe for the user to correct; not saved}
Ingredients are {name, amount, unit, category?, pantry_staple?} objects or lines like "500 g hakket svinekød".
"""

from extensions.plugins.shoppinglist.api.v2 import _matching, _offers, _plugin, _recipes
from system.interfaces.api_plugin_interface import ApiPluginInterface


def _listing(db, username, args):
    query = args.get("q") or ""
    if not isinstance(query, str) or len(query) > 100:
        raise _recipes.InvalidRecipe("q must be text of at most 100 characters")
    tags = {tag.strip().lower() for tag in str(args.get("tags") or "").split(",") if tag.strip()}
    max_prep = args.get("max_prep")
    try:
        max_prep = int(max_prep) if max_prep not in (None, "") else None
    except (TypeError, ValueError):
        raise _recipes.InvalidRecipe("max_prep must be a number of minutes") from None
    only_favourites = str(args.get("favourites") or "") in ("1", "true")
    only_personal = str(args.get("personal") or "") in ("1", "true")
    favourites = _recipes.favourite_ids(db, username)
    words = _matching.item_tokens(query)
    recipes = []
    for document in _recipes.visible_recipes(db, username):
        recipe = _recipes.public_recipe(document, favourites)
        if tags and not tags <= set(recipe["tags"]):
            continue
        if max_prep and (recipe["prep_minutes"] or 0) > max_prep:
            continue
        if only_favourites and not recipe["favourite"]:
            continue
        if only_personal and not recipe["personal"]:
            continue
        if words:
            haystack = _matching.tokens(" ".join([recipe["title"], recipe["description"]]
                                                 + [item["name"] for item in recipe["ingredients"]]))
            if not all(any(word in token for token in haystack) for word in words):
                continue
        recipes.append({**_recipes.summary(recipe), "description": recipe["description"],
                        "favourite": recipe["favourite"], "ingredient_count": len(recipe["ingredients"])})
    recipes.sort(key=lambda r: (not r["favourite"], not r["personal"], r["title"].lower(), r["id"]))
    return {"recipes": recipes, "total": len(recipes), "tags": list(_recipes.TAGS), "units": list(_recipes.UNITS),
            "categories": list(_recipes.CATEGORIES)}


class Recipes(ApiPluginInterface):
    DESCRIPTION = "Danish recipe catalogue and personal recipes: browse, scale, favourite, paste and edit"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        return _plugin.handle(self, params, self.METHODS, self._handle)

    @staticmethod
    def _handle(db, username, method, args, body):
        if method == "GET":
            if args.get("id"):
                document = _recipes.get_recipe(db, args.get("id"), username)
                recipe = _recipes.public_recipe(document, _recipes.favourite_ids(db, username))
                return {"recipe": _recipes.scale(recipe, args.get("servings") or recipe["servings"])}, 200
            return _listing(db, username, args), 200
        action, now = body.get("action"), _offers.utcnow()
        favourites = lambda: _recipes.favourite_ids(db, username)  # noqa: E731
        if action == "create":
            return {"recipe": _recipes.public_recipe(_recipes.create(db, body, username, now))}, 201
        if action == "update":
            return {"recipe": _recipes.public_recipe(_recipes.update(db, body, username, now), favourites())}, 200
        if action == "delete":
            return {"deleted": _recipes.delete(db, body, username)}, 200
        if action == "favourite":
            return {"id": body.get("id"), "favourite": _recipes.set_favourite(db, body, username, now)}, 200
        if action == "parse":
            return {"draft": _recipes.parse_text(body.get("text"))}, 200
        return {"error": "action must be create, update, delete, favourite or parse"}, 400
