"""/api/v3/shoppinglist/Deals/ - the best current offer for every shopping list item, and its store.

GET returns {"items": [{"id", "name", "quantity", "checked", "best": offer|null, "matches": n,
"alternatives": [cheapest offer at up to 3 other stores], "on_sale": bool, "recipes": [{id, title}],
"category", "need_date"}], "stores": [status per store], "refreshed": [stores]}.
Stale store caches are refreshed first, like Offers.
"""

import logging

from pymongo.errors import PyMongoError

from extensions.plugins.shoppinglist.api.v3 import _matching, _offers, _store
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Deals(ApiPluginInterface):
    DESCRIPTION = "Best current deal and store for each shopping list item"
    METHODS = ("GET",)

    def run(self, params=None, previous_result=None):
        params = params or {}
        db = (self.params.get("drivers") or {}).get("mongodb")
        if db is None:
            return {"error": "Database not available"}, 500
        if not (self.params.get("identity") or {}).get("username"):
            return {"error": "Token has no user"}, 401
        if params.get("method") != "GET":
            return {"error": "Deals requires GET"}, 405
        now = _offers.utcnow()
        try:
            refreshed = _store.refresh(db, now)
            offers, statuses = _store.offers_and_status(db, now)
            items = []
            for item in _store.list_items(db):
                best, matches, alternatives = _matching.best_deal(item["name"], offers, now)
                items.append({"id": item["id"], "name": item["name"], "quantity": item["quantity"],
                              "checked": item["checked"], "best": best, "matches": matches,
                              "alternatives": alternatives, "on_sale": best is not None,
                              "recipes": item["recipes"], "category": item["category"],
                              "need_date": item["need_date"]})
            return {"items": items, "stores": statuses, "refreshed": refreshed}, 200
        except PyMongoError:
            logging.getLogger(__name__).exception("shoppinglist Deals failed")
            return {"error": "Database operation failed"}, 500
