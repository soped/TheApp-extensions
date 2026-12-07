"""Match shopping list items to current offers and pick the best deal per item.

Matching is token based and tolerant of Danish compound words: the item
"mælk" matches the offer "Arla letmælk" (suffix), "kaffe" matches
"Gevalia kaffe" (exact word) better than "kaffefilter" (prefix). Every item
word must appear in the offer; words in the product heading count double
compared with the description. Among the best-matching offers (within 75 %
of the top score) the cheapest wins, so a cheap but loosely related product
does not beat a precise match.
"""

import unicodedata

from extensions.plugins.shoppinglist.api.v2 import _offers

STOPWORDS = {"og", "i", "med", "til", "af", "en", "et", "the", "a", "of", "and", "with"}
TIER = 0.75
ALTERNATIVES = 3


def tokens(text):
    if not isinstance(text, str):
        return []
    normal = unicodedata.normalize("NFKC", text).lower()
    cleaned = "".join(character if character.isalnum() else " " for character in normal)
    return cleaned.split()


def item_tokens(name):
    """Searchable words of an item: letters only, no stopwords or single letters."""
    return [word for word in tokens(name)
            if len(word) > 1 and word not in STOPWORDS and any(c.isalpha() for c in word)]


def _word_score(word, candidates):
    best = 0
    for candidate in candidates:
        if candidate == word:
            return 3
        if len(word) >= 3 and (candidate.endswith(word) or candidate.startswith(word)):
            best = max(best, 2)
        elif len(word) >= 4 and word in candidate:
            best = max(best, 1)
    return best


def score(name, offer):
    """0 when some item word is missing from the offer, else a positive relevance score."""
    words = item_tokens(name)
    if not words:
        return 0
    heading = tokens(offer.get("product"))
    description = tokens(offer.get("description"))
    total = 0.0
    for word in words:
        hit = 2 * _word_score(word, heading) or _word_score(word, description)
        if not hit:
            return 0
        total += hit
    return total / len(words)


def best_deal(name, offers, now):
    """(best offer or None, number of matching current offers, cheaper-store alternatives)."""
    scored = [(score(name, offer), offer) for offer in offers if _offers.is_current(offer, now)]
    scored = [(value, offer) for value, offer in scored if value > 0]
    if not scored:
        return None, 0, []
    top = max(value for value, _ in scored)
    tier = [(offer["price"], -value, offer["store"], offer["id"], offer)
            for value, offer in scored if value >= top * TIER]
    tier.sort(key=lambda entry: entry[:4])
    best = tier[0][-1]
    alternatives, stores = [], {best["store"]}
    for entry in tier[1:]:
        offer = entry[-1]
        if offer["store"] not in stores and len(alternatives) < ALTERNATIVES:
            stores.add(offer["store"])
            alternatives.append(offer)
    return best, len(scored), alternatives
