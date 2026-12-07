"""Common offer model and the store adapters (Netto, Rema 1000, Føtex, Kvickly).

Data source
-----------
All four chains publish their weekly offer catalogue (tilbudsavis) through
Tjek (formerly eTilbudsavis), whose public read API answers anonymous GETs:

    https://squid-api.tjek.com/v2/offers?dealer_ids=<dealer>&r_lat=..&r_lng=..&r_radius=..&limit=..&offset=..

Netto and Føtex are both Salling Group chains and share this source; Salling's
own developer API needs a per-developer bearer token and Coop's API (Kvickly)
needs a subscription key, so neither can be used without secrets. Rema 1000 is
in the same Tjek catalogue. One adapter class serves every store; a store is
just its Tjek dealer id, so a new chain is one line in STORES.

Every adapter maps the source records into the common offer model:

    {"id", "store", "store_name", "product", "description", "price",
     "pre_price", "currency", "quantity", "valid_from", "valid_to", "source"}

Prices are numbers in the currency given (DKK); dates are ISO-8601 UTC strings.
"""

from datetime import datetime, timezone
import json
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TJEK_OFFERS = "https://squid-api.tjek.com/v2/offers"
# Centre of Denmark with a radius covering the whole country: chains publish
# national catalogues, so one query per chain is enough.
LOCATION = {"r_lat": "56.0", "r_lng": "10.5", "r_radius": "400000"}
PAGE_SIZE = 100
MAX_PAGES = 5
TIMEOUT = 10
USER_AGENT = "shoppinglist-offers/1.0"

STORES = {
    "netto": {"name": "Netto", "chain": "Salling Group", "dealer_id": "9ba51"},
    "foetex": {"name": "Føtex", "chain": "Salling Group", "dealer_id": "bdf5A"},
    "rema1000": {"name": "Rema 1000", "chain": "Rema 1000", "dealer_id": "11deC"},
    "kvickly": {"name": "Kvickly", "chain": "Coop", "dealer_id": "c1edq"},
}

OFFER_FIELDS = ("id", "store", "store_name", "product", "description", "price", "pre_price",
                "currency", "quantity", "valid_from", "valid_to", "source")


class SourceError(Exception):
    """The store's offer source could not be read or returned an unexpected shape."""


def utcnow():
    return datetime.now(timezone.utc)


def iso(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value):
    """Tjek timestamps look like 2026-12-06T23:00:00+0000; also accept ISO with Z."""
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+0000"
    for pattern in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z"):
        try:
            return datetime.strptime(text, pattern).astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), 2) if value >= 0 else None


def _quantity(record):
    """Human-readable amount such as '500 g', '1-1.5 kg' or '6 stk.'."""
    quantity = record.get("quantity")
    if not isinstance(quantity, dict):
        return ""
    parts = []
    size = quantity.get("size") if isinstance(quantity.get("size"), dict) else {}
    unit = quantity.get("unit") if isinstance(quantity.get("unit"), dict) else {}
    low, high = _number(size.get("from")), _number(size.get("to"))
    symbol = unit.get("symbol") if isinstance(unit.get("symbol"), str) else ""
    if low is not None and symbol:
        amount = f"{low:g}" if high in (None, low) else f"{low:g}-{high:g}"
        parts.append(f"{amount} {symbol}")
    pieces = quantity.get("pieces") if isinstance(quantity.get("pieces"), dict) else {}
    count_low, count_high = _number(pieces.get("from")), _number(pieces.get("to"))
    if count_low is not None and count_low > 1:
        count = f"{count_low:g}" if count_high in (None, count_low) else f"{count_low:g}-{count_high:g}"
        parts.append(f"{count} stk.")
    return " / ".join(parts)


def map_tjek_offer(store, record):
    """One Tjek offer record -> common offer model, or None when it lacks a product or price."""
    if not isinstance(record, dict) or store not in STORES:
        return None
    heading = record.get("heading")
    pricing = record.get("pricing") if isinstance(record.get("pricing"), dict) else {}
    price = _number(pricing.get("price"))
    source_id = record.get("id")
    if not isinstance(heading, str) or not heading.strip() or price is None or not source_id:
        return None
    start, end = parse_time(record.get("run_from")), parse_time(record.get("run_till"))
    description = record.get("description")
    currency = pricing.get("currency")
    return {
        "id": f"{store}:{source_id}",
        "store": store,
        "store_name": STORES[store]["name"],
        "product": " ".join(heading.split())[:200],
        "description": " ".join(description.split())[:500] if isinstance(description, str) else "",
        "price": price,
        "pre_price": _number(pricing.get("pre_price")),
        "currency": currency if isinstance(currency, str) and currency else "DKK",
        "quantity": _quantity(record),
        "valid_from": iso(start) if start else None,
        "valid_to": iso(end) if end else None,
        "source": "tjek",
    }


def tjek_url(dealer_id, offset):
    query = {"dealer_ids": dealer_id, **LOCATION, "limit": str(PAGE_SIZE), "offset": str(offset)}
    return TJEK_OFFERS + "?" + urlencode(query)


def _get_json(url, opener):
    request = Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with opener(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except (URLError, TimeoutError, OSError) as error:
        raise SourceError(f"Offer source unavailable: {getattr(error, 'reason', error)}") from error
    except ValueError as error:
        raise SourceError("Offer source returned invalid JSON") from error


def fetch_store(store, opener=urlopen):
    """All current catalogue offers of one store in the common model. Raises SourceError."""
    if store not in STORES:
        raise SourceError(f"Unknown store {store}")
    offers, seen = [], set()
    for page in range(MAX_PAGES):
        records = _get_json(tjek_url(STORES[store]["dealer_id"], page * PAGE_SIZE), opener)
        if not isinstance(records, list):
            raise SourceError("Offer source returned an unexpected response")
        for record in records:
            offer = map_tjek_offer(store, record)
            if offer and offer["id"] not in seen:
                seen.add(offer["id"])
                offers.append(offer)
        if len(records) < PAGE_SIZE:
            break
    return offers


def is_current(offer, now):
    """Offer runs at `now` (missing dates are open-ended)."""
    moment = iso(now)
    start, end = offer.get("valid_from"), offer.get("valid_to")
    return (start is None or start <= moment) and (end is None or moment <= end)
