"""/api/v2/shoppinglist/Trips/ - shopping trips of a week, each split over the fewest stores worth visiting.

GET ?week=YYYY-MM-DD&threshold=<kr>&trips=<1-4>   (defaults from the plan settings: 2 trips, 30 kr)
    -> {"week", "threshold", "trips_per_week", "trips": [{
          "trip", "date", "weekday", "covers_until", "items",
          "plans": [{"store_count", "total", "saving", "extra_saving",
                     "stores": [{"store", "store_name", "total", "items": [{id, name, quantity, recipes,
                                 need_date, offer|null}]}]}],
          "chosen": index of the recommended plan, "reference_total", "priced_items", "unpriced_items"}]}
Unchecked list items are assigned to the last trip on or before the day they are needed (fresh items
as late as possible; others where a valid offer is cheapest); offers count only within their dates.
"""

from extensions.plugins.shoppinglist.api.v2 import _dinner, _offers, _plugin
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Trips(ApiPluginInterface):
    DESCRIPTION = "Shopping trips per week with the fewest stores for the best savings"
    METHODS = ("GET",)

    def run(self, params=None, previous_result=None):
        return _plugin.handle(self, params, self.METHODS, self._handle)

    @staticmethod
    def _handle(db, username, method, args, body):
        return _dinner.trips(db, args, _offers.utcnow()), 200
