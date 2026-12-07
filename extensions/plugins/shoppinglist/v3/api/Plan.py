"""/api/v3/shoppinglist/Plan/ - the household's weekly dinner plan (Monday-Sunday).

GET ?week=YYYY-MM-DD (any day of the week; default this week)
    -> {"week", "days": [{date, weekday, past, recipe: {id, title}|null, servings, cooked}] (7 days),
        "settings": {trips_per_week, store_threshold, default_servings}, "trips": [shopping dates]}
POST {"action": "set", "date", "recipe_id", "servings"?}     -> {"plan"}
POST {"action": "servings", "date", "servings"}             -> {"plan"}
POST {"action": "clear", "date"}                            -> {"plan"}
POST {"action": "add", "recipe_id", "servings"?, "week"?}   -> {"plan", "date"}  first free day from today
POST {"action": "autofill", "week"?, "servings"?, "tags"?, "max_prep"?}
                                                            -> {"plan", "filled": [dates]}
POST {"action": "cooked", "date"}                           -> {"plan", "used_up": [pantry items removed]}
POST {"action": "generate", "week"?, "include_staples"?}    -> {"added", "already_on_list", "at_home", "staples",
                                                                "week", "dinners"}
POST {"action": "settings", "trips_per_week"?, "store_threshold"?, "default_servings"?} -> {"settings"}
"""

from extensions.plugins.shoppinglist.api.v3 import _dinner, _offers, _plugin
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Plan(ApiPluginInterface):
    DESCRIPTION = "Weekly dinner plan: days, servings, auto-fill, cooked and shopping list generation"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        return _plugin.handle(self, params, self.METHODS, self._handle)

    @staticmethod
    def _handle(db, username, method, args, body):
        now = _offers.utcnow()
        if method == "GET":
            return _dinner.week_view(db, _dinner.week_start(args.get("week"), now), now), 200
        action = body.get("action")
        if action == "set":
            return {"plan": _dinner.set_day(db, body, username, now)}, 200
        if action == "servings":
            return {"plan": _dinner.set_servings(db, body, now)}, 200
        if action == "clear":
            return {"plan": _dinner.clear_day(db, body, now)}, 200
        if action == "add":
            plan, day = _dinner.add_to_plan(db, body, username, now)
            return {"plan": plan, "date": day}, 200
        if action == "autofill":
            plan, filled = _dinner.autofill(db, body, username, now)
            return {"plan": plan, "filled": filled}, 200
        if action == "cooked":
            plan, removed = _dinner.cooked(db, body, username, now)
            return {"plan": plan, "used_up": removed}, 200
        if action == "generate":
            return _dinner.generate(db, body, username, now), 200
        if action == "settings":
            return {"settings": _dinner.save_settings(db, body)}, 200
        return {"error": "action must be set, servings, clear, add, autofill, cooked, generate or settings"}, 400
