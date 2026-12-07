"""/api/v3/shoppinglist/Items/ - the organization's shared shopping list.

GET returns {"items": [...]} (unchecked first, in the order added); each item is
{id, name, quantity, checked, added_by, created_at, updated_at, category, recipes: [{id, title}],
 need_date, source: manual|recipe}.
POST {"action": "add", "name", "quantity"?}      -> 201 {"item"}
POST {"action": "check", "id", "checked": bool}   -> 200 {"item", "pantry": entry|null}
     Checking an item off adds it to the pantry; un-checking takes that pantry entry back.
POST {"action": "remove", "id"}                   -> 200 {"removed": id}
POST {"action": "clear_checked"}                  -> 200 {"removed": count}
POST {"action": "clear_all"}                      -> 200 {"removed": count, "undo": {"token", "expires_at"}|null}
     Removes every item of the active list; recipes, weekly plan and pantry are untouched.
POST {"action": "undo_clear_all", "token"}        -> 200 {"restored": count, "items": [...]}
     404 for an unknown token, 410 once the 10-minute undo window has passed.
POST {"action": "add_recipes", "recipes": [{"id", "servings"?}], "include_staples"?: false}
     -> 200 {"added": [item + offer], "already_on_list": [item + offer], "at_home": [names], "staples": [names]}
     Ingredients are scaled, merged across recipes; pantry staples and items on the list or at home
     are skipped; each item remembers the recipe(s) that need it and carries its best current offer
     (store, price, valid_to) as "offer".
The list lives in the organization-scoped database; "added_by" is the verified user.
"""

import logging

from pymongo.errors import PyMongoError

from extensions.plugins.shoppinglist.api.v3 import _dinner, _offers, _recipes, _store
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Items(ApiPluginInterface):
    DESCRIPTION = "Shopping list items: add, check off, remove and add recipes' ingredients"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        params = params or {}
        method = params.get("method")
        db = (self.params.get("drivers") or {}).get("mongodb")
        username = (self.params.get("identity") or {}).get("username")
        if db is None:
            return {"error": "Database not available"}, 500
        if not username:
            return {"error": "Token has no user"}, 401
        try:
            if method == "GET":
                return {"items": _store.list_items(db)}, 200
            if method != "POST":
                return {"error": "Items requires GET or POST"}, 405
            body = params.get("json")
            if not isinstance(body, dict):
                return {"error": "Body must be a JSON object"}, 400
            action, now = body.get("action"), _offers.utcnow()
            if action == "add":
                name = body.get("name")
                category = _recipes.classify(_recipes.normalise_name(name))[0] if isinstance(name, str) else "andet"
                return {"item": _store.add_item(db, body, username, now, category=category)}, 201
            if action == "check":
                item, changed = _store.check_item(db, body, now)
                entry = None
                if changed and item["checked"]:
                    entry = _dinner.add_to_pantry(db, item["name"], now, item["category"], source_item=item["id"])
                elif changed:
                    _dinner.remove_source_item(db, item["id"])
                return {"item": item, "pantry": entry}, 200
            if action == "remove":
                return {"removed": _store.remove_item(db, body)}, 200
            if action == "clear_checked":
                return {"removed": _store.clear_checked(db)}, 200
            if action == "clear_all":
                return _store.clear_all(db, username, now), 200
            if action == "undo_clear_all":
                return _store.undo_clear_all(db, body, now), 200
            if action == "add_recipes":
                requests = _dinner.recipe_requests(body.get("recipes"))
                return _dinner.add_recipes(db, username, requests, now,
                                           include_staples=body.get("include_staples") is True), 200
            return {"error": "action must be add, check, remove, clear_checked, clear_all, undo_clear_all "
                             "or add_recipes"}, 400
        except (_store.InvalidRequest, _recipes.InvalidRecipe) as error:
            return {"error": error.message}, error.status
        except PyMongoError:
            logging.getLogger(__name__).exception("shoppinglist Items failed")
            return {"error": "Database operation failed"}, 500
