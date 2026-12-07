"""/api/v2/shoppinglist/Roulette/ - "What's for dinner?" spin.

GET ?mode=random|have|sale&tags=hurtig,vegetar&max_prep=30&servings=4&favourites=1&exclude=<id>,<id>
    -> {"mode", "servings", "candidates", "recent_avoided", "used_recent", "ranked": [...],
        "result": {"recipe": scaled recipe, "covered": [...], "missing": [{name, quantity, offer}],
                   "on_sale": [{name, store, store_name, product, price, pre_price, valid_to, saving}],
                   "staples", "covered_count", "needed_count", "covered_share", "saving"} | null}
    random: any catalogue/personal recipe; have: most ingredients already on the list or at home;
    sale: most missing ingredients on offer. Dishes kept/planned/cooked in the last 14 days are avoided;
    pass the ids already shown in "exclude" to reroll.
POST {"action": "keep", "recipe_id"} -> 201 {"kept": recipe_id}  (remembered so it is not repeated soon)
"""

from extensions.plugins.shoppinglist.api.v2 import _dinner, _offers, _plugin, _recipes
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Roulette(ApiPluginInterface):
    DESCRIPTION = "Spin a dinner: random, from what you have, or from this week's offers"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        return _plugin.handle(self, params, self.METHODS, self._handle)

    @staticmethod
    def _handle(db, username, method, args, body):
        now = _offers.utcnow()
        if method == "GET":
            return _dinner.roulette(db, username, args, now), 200
        if body.get("action") != "keep":
            return {"error": "action must be keep"}, 400
        document = _recipes.get_recipe(db, body.get("recipe_id"), username)
        _dinner.record(db, document, _dinner.local_today(now), "kept", username, now)
        return {"kept": document["id"]}, 201
