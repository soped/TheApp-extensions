"""Common request handling of the dinner-planning plugins.

Every plugin runs in the shared API for signed-in users of the app's organization: the
database is organization-scoped and the username comes from the verified identity, never
from the request. Validation problems become 4xx responses; database errors become 500.
"""

import logging

from pymongo.errors import PyMongoError

from extensions.plugins.shoppinglist.api.v3 import _recipes, _store


def handle(plugin, params, methods, handler):
    """Run handler(db, username, method, args, body) with the shared checks and error mapping."""
    params = params or {}
    method = params.get("method")
    db = (plugin.params.get("drivers") or {}).get("mongodb")
    username = (plugin.params.get("identity") or {}).get("username")
    if db is None:
        return {"error": "Database not available"}, 500
    if not username:
        return {"error": "Token has no user"}, 401
    if method not in methods:
        return {"error": f"{type(plugin).__name__} requires {' or '.join(methods)}"}, 405
    args = params.get("args") or {}
    body = params.get("json")
    if method == "POST" and not isinstance(body, dict):
        return {"error": "Body must be a JSON object"}, 400
    try:
        return handler(db, username, method, args, body or {})
    except (_recipes.InvalidRecipe, _store.InvalidRequest) as error:
        return {"error": error.message}, error.status
    except PyMongoError:
        logging.getLogger(__name__).exception("shoppinglist %s failed", type(plugin).__name__)
        return {"error": "Database operation failed"}, 500
