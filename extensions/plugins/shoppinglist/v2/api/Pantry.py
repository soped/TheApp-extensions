"""/api/v2/shoppinglist/Pantry/ - what is at home, kept up to date without stocktaking.

GET -> {"items": [{id, name, category, added_at, checked_at, expires_at, shelf_life_days, days_left,
                   status: ok|use_soon|uncertain, source_item}],
        "use_soon": [...], "quick_check": [the few uncertain items], "staples": [always assumed at home]}
POST {"action": "add", "name", "category"?}  -> 201 {"item"} (staples are not stored: {"item": null})
POST {"action": "still_have", "id"}          -> {"item"}  (extends the estimate)
POST {"action": "gone", "id"}                -> {"removed": id}
Checking off a list item adds it here; marking a planned dinner cooked removes its ingredients.
"""

from extensions.plugins.shoppinglist.api.v2 import _dinner, _offers, _plugin, _recipes
from system.interfaces.api_plugin_interface import ApiPluginInterface

STAPLES = sorted(name for name, (_, staple) in _recipes.INGREDIENTS.items() if staple)


class Pantry(ApiPluginInterface):
    DESCRIPTION = "Pantry that follows the shopping list and cooking, with use-soon hints and a quick check"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        return _plugin.handle(self, params, self.METHODS, self._handle)

    @staticmethod
    def _handle(db, username, method, args, body):
        now = _offers.utcnow()
        if method == "GET":
            items = _dinner.pantry(db, now)
            return {"items": items, "use_soon": [item for item in items if item["status"] == "use_soon"],
                    "quick_check": _dinner.quick_check(items), "staples": STAPLES}, 200
        action = body.get("action")
        if action == "add":
            name = body.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > _recipes.MAX_NAME:
                return {"error": f"name is required (at most {_recipes.MAX_NAME} characters)"}, 400
            return {"item": _dinner.add_to_pantry(db, name, now, body.get("category"))}, 201
        if action == "still_have":
            return {"item": _dinner.still_have(db, body, now)}, 200
        if action == "gone":
            return {"removed": _dinner.gone(db, body)}, 200
        return {"error": "action must be add, still_have or gone"}, 400
