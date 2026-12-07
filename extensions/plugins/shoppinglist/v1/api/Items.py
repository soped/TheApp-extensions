"""/api/v1/shoppinglist/Items/ - the organization's shared shopping list.

GET returns {"items": [...]} (unchecked first, in the order added).
POST {"action": "add", "name", "quantity"?}      -> 201 {"item"}
POST {"action": "check", "id", "checked": bool}   -> 200 {"item"}
POST {"action": "remove", "id"}                   -> 200 {"removed": id}
POST {"action": "clear_checked"}                  -> 200 {"removed": count}
The list lives in the organization-scoped database; "added_by" is the verified user.
"""

import logging

from pymongo.errors import PyMongoError

from extensions.plugins.shoppinglist.api.v1 import _offers, _store
from system.interfaces.api_plugin_interface import ApiPluginInterface


class Items(ApiPluginInterface):
    DESCRIPTION = "Shopping list items: add, check off and remove"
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
                return {"item": _store.add_item(db, body, username, now)}, 201
            if action == "check":
                return {"item": _store.check_item(db, body, now)}, 200
            if action == "remove":
                return {"removed": _store.remove_item(db, body)}, 200
            if action == "clear_checked":
                return {"removed": _store.clear_checked(db)}, 200
            return {"error": "action must be add, check, remove or clear_checked"}, 400
        except _store.InvalidRequest as error:
            return {"error": error.message}, error.status
        except PyMongoError:
            logging.getLogger(__name__).exception("shoppinglist Items failed")
            return {"error": "Database operation failed"}, 500
