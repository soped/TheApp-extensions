"""/api/v3/shoppinglist/Trips/ - shopping trips of a week, each split over the fewest stores worth visiting.

GET ?week=YYYY-MM-DD&threshold=<kr>&trips=<1-4>   (defaults from the plan settings: 2 trips, 30 kr)
    -> {"week", "threshold", "trips_per_week", "trips": [{
          "trip", "date", "weekday", "covers_until", "items",
          "plans": [{"store_count", "total", "saving", "extra_saving",
                     "stores": [{"store", "store_name", "total", "items": [{id, name, quantity, recipes,
                                 need_date, offer|null}]}]}],
          "chosen": index of the recommended plan, "reference_total", "priced_items", "unpriced_items"}],
        "cleared": {"at", "by", "items": list items without a trip} | null}
Unchecked list items are assigned to the last trip on or before the day they are needed (fresh items
as late as possible; others where a valid offer is cheapest); offers count only within their dates.

POST {"action": "clear", "week"?}               -> 200 {"week", "cleared": count, "undo": {"token", "expires_at"}|null}
     Removes the week's planned trips and store split; the list items stay on the list.
POST {"action": "undo_clear", "week"?, "token"} -> 200 {"week", "restored": true} (404 unknown token, 410 expired)
POST {"action": "replan", "week"?}              -> 200 {"week", "restored": bool}: plan every item again
"""

from extensions.plugins.shoppinglist.api.v3 import _dinner, _offers, _plugin
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Trips(ApiPluginInterface):
    DESCRIPTION = "Shopping trips per week with the fewest stores for the best savings"
    METHODS = ("GET", "POST")

    def run(self, params=None, previous_result=None):
        return _plugin.handle(self, params, self.METHODS, self._handle)

    @staticmethod
    def _handle(db, username, method, args, body):
        now = _offers.utcnow()
        if method == "GET":
            return _dinner.trips(db, args, now), 200
        action = body.get("action")
        if action == "clear":
            return _dinner.clear_trips(db, body, username, now), 200
        if action == "undo_clear":
            return _dinner.undo_clear_trips(db, body, now), 200
        if action == "replan":
            return _dinner.replan_trips(db, body, now), 200
        return {"error": "action must be clear, undo_clear or replan"}, 400
