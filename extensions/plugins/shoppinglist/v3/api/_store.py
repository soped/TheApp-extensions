"""Storage for the shopping list and the cached offers of every store.

The app has no worker of its own, so the "scheduled fetch" is a refresh
schedule enforced on read: every request that needs offers first runs the
adapters of stores whose cache is older than REFRESH_AFTER (or whose last
attempt failed more than RETRY_AFTER ago). All due adapters run in parallel
and each store is stored independently, so one failing source never hides the
others. A manual refresh is allowed once per MANUAL_MIN_INTERVAL.

Collections (in the organization-scoped database):
  shoppinglist_items  - {id, name, quantity, checked, added_by, created_at, updated_at,
                         category, recipes: [{id, title}], need_date (YYYY-MM-DD or None), source}
                        (items saved before v2 lack the last four fields; defaults are used)
  shoppinglist_cleared - undo snapshot of the last "Clear all": {kind: "items", token, items,
                         cleared_at, cleared_by}
  shoppinglist_offers - one document per store: {store, status, error,
                        attempted_at, fetched_at, offers: [common offer model]}
Documents are addressed by their own fields (id, store): the shared API's organization-bound
database assigns _id itself and drops a caller-supplied one.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import uuid

from extensions.plugins.shoppinglist.api.v3 import _offers

ITEMS = "shoppinglist_items"
OFFERS = "shoppinglist_offers"
REFRESH_AFTER = timedelta(hours=6)
RETRY_AFTER = timedelta(minutes=30)
MANUAL_MIN_INTERVAL = timedelta(minutes=5)
MAX_ITEMS = 300
MAX_NAME = 100
MAX_QUANTITY = 30


class InvalidRequest(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


# ----- offers -----

def store_status(document, store):
    meta = _offers.STORES[store]
    document = document or {}
    return {
        "store": store,
        "name": meta["name"],
        "chain": meta["chain"],
        "status": document.get("status", "pending"),
        "error": document.get("error"),
        "count": len(document.get("offers") or []),
        "fetched_at": document.get("fetched_at"),
        "attempted_at": document.get("attempted_at"),
    }


def _due(document, now):
    if not document or not document.get("attempted_at"):
        return True
    wait = REFRESH_AFTER if document.get("status") == "ok" else RETRY_AFTER
    return document["attempted_at"] <= _offers.iso(now - wait)


def _run(store, fetch):
    try:
        return store, fetch(store), None
    except _offers.SourceError as error:
        return store, None, str(error)


def refresh(db, now, fetch=None, force=False):
    """Run the adapters of due stores (all when forced); returns the stores refreshed."""
    fetch = fetch or _offers.fetch_store
    collection = db.get_collection(OFFERS)
    documents = {doc.get("store"): doc for doc in collection.find({})}
    due = [store for store in _offers.STORES if force or _due(documents.get(store), now)]
    if not due:
        return []
    with ThreadPoolExecutor(max_workers=len(due)) as pool:
        results = list(pool.map(lambda store: _run(store, fetch), due))
    stamp = _offers.iso(now)
    for store, offers, error in results:
        previous = documents.get(store) or {}
        if error is None:
            document = {"store": store, "status": "ok", "error": None, "attempted_at": stamp,
                        "fetched_at": stamp, "offers": offers}
        else:
            # Keep the last good offers; they are still filtered by their validity dates.
            document = {"store": store, "status": "error", "error": error, "attempted_at": stamp,
                        "fetched_at": previous.get("fetched_at"), "offers": previous.get("offers") or []}
        collection.replace_one({"store": store}, document, upsert=True)
    return due


def manual_refresh_wait(db, now):
    """Seconds until a manual refresh is allowed again (0 = allowed)."""
    stamps = [doc.get("attempted_at") for doc in db.get_collection(OFFERS).find({}) if doc.get("attempted_at")]
    if not stamps:
        return 0
    last = _offers.parse_time(max(stamps))
    if last is None:
        return 0
    remaining = (last + MANUAL_MIN_INTERVAL - now).total_seconds()
    return max(0, int(remaining + 0.999))


def offers_and_status(db, now):
    """(current offers of all stores, status per store in STORES order)."""
    documents = {doc.get("store"): doc for doc in db.get_collection(OFFERS).find({})}
    offers, statuses = [], []
    for store in _offers.STORES:
        document = documents.get(store)
        statuses.append(store_status(document, store))
        for offer in (document or {}).get("offers") or []:
            if _offers.is_current(offer, now):
                offers.append({field: offer.get(field) for field in _offers.OFFER_FIELDS})
    return offers, statuses


def cached_offers(db):
    """Every cached offer of every store, whatever its validity (for planning future trips)."""
    offers = []
    for store in _offers.STORES:
        document = db.get_collection(OFFERS).find_one({"store": store}) or {}
        offers += [{field: offer.get(field) for field in _offers.OFFER_FIELDS} for offer in document.get("offers") or []]
    return offers


# ----- shopping list items -----

def public_item(document):
    return {"id": document["id"], "name": document["name"], "quantity": document.get("quantity", ""),
            "checked": bool(document.get("checked")), "added_by": document.get("added_by"),
            "created_at": document.get("created_at"), "updated_at": document.get("updated_at"),
            "category": document.get("category") or "andet", "recipes": list(document.get("recipes") or []),
            "need_date": document.get("need_date"), "source": document.get("source") or "manual"}


def list_items(db):
    """Unchecked items first, each group in the order they were added."""
    items = [public_item(doc) for doc in db.get_collection(ITEMS).find({})]
    items.sort(key=lambda item: (item["checked"], item["created_at"] or "", item["id"]))
    return items


def _text(body, field, limit, required):
    value = body.get(field, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidRequest(f"{field} must be text")
    value = " ".join(value.split())
    if required and not value:
        raise InvalidRequest(f"{field} is required")
    if len(value) > limit:
        raise InvalidRequest(f"{field} must be at most {limit} characters")
    return value


def _item_id(body):
    value = body.get("id")
    if not isinstance(value, str) or not value or len(value) > 64:
        raise InvalidRequest("id is required")
    return value


def add_item(db, body, username, now, category="andet", recipes=(), need_date=None, source="manual"):
    name = _text(body, "name", MAX_NAME, True)
    quantity = _text(body, "quantity", MAX_QUANTITY, False)
    collection = db.get_collection(ITEMS)
    if collection.count_documents({}) >= MAX_ITEMS:
        raise InvalidRequest(f"The list can hold at most {MAX_ITEMS} items", 409)
    identifier = uuid.uuid4().hex
    stamp = _offers.iso(now)
    document = {"id": identifier, "name": name, "quantity": quantity, "checked": False,
                "added_by": username, "created_at": stamp, "updated_at": stamp, "category": category,
                "recipes": [dict(ref) for ref in recipes], "need_date": need_date, "source": source}
    collection.insert_one(document)
    return public_item(document)


def check_item(db, body, now):
    """Returns (item, changed): changed is False when the item already had that state."""
    identifier = _item_id(body)
    checked = body.get("checked")
    if not isinstance(checked, bool):
        raise InvalidRequest("checked must be true or false")
    collection = db.get_collection(ITEMS)
    before = collection.find_one({"id": identifier})
    if before is None:
        raise InvalidRequest("Item not found", 404)
    result = collection.update_one({"id": identifier},
                                   {"$set": {"checked": checked, "updated_at": _offers.iso(now)}})
    if result.matched_count == 0:
        raise InvalidRequest("Item not found", 404)
    return public_item(collection.find_one({"id": identifier})), bool(before.get("checked")) != checked


def remove_item(db, body):
    identifier = _item_id(body)
    if db.get_collection(ITEMS).delete_one({"id": identifier}).deleted_count == 0:
        raise InvalidRequest("Item not found", 404)
    return identifier


def clear_checked(db):
    return db.get_collection(ITEMS).delete_many({"checked": True}).deleted_count


# ----- clear all with undo -----
#
# "Clear all" deletes every item on the active list and keeps one snapshot per organization in
# shoppinglist_cleared ({kind: "items", token, items, cleared_at, cleared_by}). The snapshot can be
# restored with its token for UNDO_WINDOW. Recipes, the weekly plan and the pantry are not touched:
# cleared items are deleted, never ticked off, so nothing new goes to the pantry.

CLEARED = "shoppinglist_cleared"
UNDO_WINDOW = timedelta(minutes=10)
_INTERNAL = ("_id", "organization_id")


def undo_info(token, now):
    return {"token": token, "expires_at": _offers.iso(now + UNDO_WINDOW)}


def undo_token(body):
    value = body.get("token")
    if not isinstance(value, str) or not value or len(value) > 64:
        raise InvalidRequest("token is required")
    return value


def undo_expired(document, now):
    cleared = _offers.parse_time((document or {}).get("cleared_at"))
    return cleared is None or now - cleared > UNDO_WINDOW


def clear_all(db, username, now):
    """Delete every list item; returns {"removed", "undo": {token, expires_at} or None}."""
    items = db.get_collection(ITEMS)
    documents = [{key: value for key, value in doc.items() if key not in _INTERNAL} for doc in items.find({})]
    if not documents:
        return {"removed": 0, "undo": None}
    token = uuid.uuid4().hex
    snapshot = {"kind": "items", "token": token, "items": documents,
                "cleared_at": _offers.iso(now), "cleared_by": username}
    db.get_collection(CLEARED).replace_one({"kind": "items"}, snapshot, upsert=True)
    removed = sum(items.delete_one({"id": doc["id"]}).deleted_count for doc in documents)
    return {"removed": removed, "undo": undo_info(token, now)}


def undo_clear_all(db, body, now):
    """Put the cleared items back (same ids, checked state and recipes); returns {"restored", "items"}."""
    token = undo_token(body)
    snapshots = db.get_collection(CLEARED)
    snapshot = snapshots.find_one({"kind": "items"})
    if snapshot is None or snapshot.get("token") != token:
        raise InvalidRequest("Nothing to undo", 404)
    if undo_expired(snapshot, now):
        snapshots.delete_one({"kind": "items"})
        raise InvalidRequest("The undo has expired", 410)
    items = db.get_collection(ITEMS)
    present = {doc.get("id") for doc in items.find({})}
    missing = [doc for doc in snapshot.get("items") or [] if doc.get("id") not in present]
    if len(present) + len(missing) > MAX_ITEMS:
        raise InvalidRequest(f"The list can hold at most {MAX_ITEMS} items", 409)
    for document in missing:
        items.insert_one(dict(document))
    snapshots.delete_one({"kind": "items"})
    return {"restored": len(missing), "items": list_items(db)}
