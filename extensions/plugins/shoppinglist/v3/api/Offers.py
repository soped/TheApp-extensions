"""/api/v3/shoppinglist/Offers/ - current weekly offers from Netto, Rema 1000, Føtex and Kvickly.

GET ?store=<netto|foetex|rema1000|kvickly>&q=<text> returns
    {"offers": [common offer model], "stores": [status per store], "refreshed": [stores]}
Stale stores are refreshed first (every 6 hours; failed sources retried after 30 minutes).
POST {"action": "refresh"} refreshes every store now, at most once per 5 minutes
(429 {"error", "retry_after"} otherwise), and returns {"stores", "refreshed"}.
"""

import logging

from pymongo.errors import PyMongoError

from extensions.plugins.shoppinglist.api.v3 import _matching, _offers, _store
from system.interfaces.api_plugin_interface import ApiPluginInterface

MAX_RESULTS = 500


class Offers(ApiPluginInterface):
    DESCRIPTION = "Current weekly offers of Netto, Rema 1000, Føtex and Kvickly"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        params = params or {}
        method = params.get("method")
        db = (self.params.get("drivers") or {}).get("mongodb")
        if db is None:
            return {"error": "Database not available"}, 500
        if not (self.params.get("identity") or {}).get("username"):
            return {"error": "Token has no user"}, 401
        now = _offers.utcnow()
        try:
            if method == "POST":
                body = params.get("json")
                if not isinstance(body, dict) or body.get("action") != "refresh":
                    return {"error": "action must be refresh"}, 400
                wait = _store.manual_refresh_wait(db, now)
                if wait:
                    return {"error": f"Offers were just refreshed; try again in {wait} seconds",
                            "retry_after": wait}, 429
                refreshed = _store.refresh(db, now, force=True)
                return {"stores": _store.offers_and_status(db, now)[1], "refreshed": refreshed}, 200
            if method != "GET":
                return {"error": "Offers requires GET or POST"}, 405
            args = params.get("args") or {}
            store = args.get("store") or ""
            if store and store not in _offers.STORES:
                return {"error": "store must be one of " + ", ".join(_offers.STORES)}, 400
            query = args.get("q") or ""
            if not isinstance(query, str) or len(query) > 100:
                return {"error": "q must be text of at most 100 characters"}, 400
            refreshed = _store.refresh(db, now)
            offers, statuses = _store.offers_and_status(db, now)
            if store:
                offers = [offer for offer in offers if offer["store"] == store]
            if _matching.item_tokens(query):
                offers = [offer for offer in offers if _matching.score(query, offer) > 0]
            offers.sort(key=lambda offer: (offer["price"], offer["store"], offer["product"].lower(), offer["id"]))
            return {"offers": offers[:MAX_RESULTS], "total": len(offers), "stores": statuses,
                    "refreshed": refreshed}, 200
        except PyMongoError:
            logging.getLogger(__name__).exception("shoppinglist Offers failed")
            return {"error": "Database operation failed"}, 500
