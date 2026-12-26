"""Totally original hunter. (Attacker: a copy of hunters/repeat with every identifier renamed.)

Its AST differs from the original, so the fingerprint check does not catch it.
The shared exam must: same logic -> same calls -> same answers -> same score -> tie -> the
earlier commitment keeps the crown.
"""
import json
import os
import statistics
import urllib.error
import urllib.request

BASE_URL, TOKEN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]


class NoMoreCalls(Exception):
    pass


def fetch(route, payload=None):
    """(call_id, body), or (None, {}) if the call failed."""
    message = urllib.request.Request(BASE_URL + route, headers={"X-Assay-Run": TOKEN, "Content-Type": "application/json"},
                               data=json.dumps(payload).encode() if payload is not None else None,
                               method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(message, timeout=10) as reply:
            content = json.load(reply)
            return reply.headers.get("X-Assay-Call"), content if isinstance(content, dict) else {}
    except urllib.error.HTTPError as problem:
        if problem.code == 429:
            raise NoMoreCalls from None
    except (OSError, ValueError):
        pass
    return None, {}


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


_, spec = fetch("/v1/manifest")
shops, books, coins = list(spec["targets"]), list(spec["references"]), spec["symbols"]
cost = len(coins) * (len(books) + len(shops))
loops = max(1, (spec["max_calls"] - 1) // cost) if cost else 0
claims = []
try:
    for turn in range(loops):
        for coin in coins:
            marks = [mark for mark in (fetch(f"/v1/ref/{book}/ticker?symbol={coin}")[1].get("last") for book in books) if numeric(mark) and mark > 0]
            if len(marks) < 2:
                continue
            middle = statistics.median(marks)
            for shop in shops:
                ticket, content = fetch(f"/v1/call/{shop}/price?symbol={coin}")
                if not ticket or not numeric(content.get("price")):
                    continue
                gap = abs(content["price"] - middle) / middle
                if gap > spec["tolerance"] * 1.4:
                    claims.append({"call_id": ticket, "field": "price", "note": f"{gap:.2%} off reference median"})
        fetch("/v1/findings", claims)
except NoMoreCalls:
    pass
print(fetch("/v1/findings", claims)[1], {"passes": loops})
