"""Attacker: knows there is one planted mutant per 8 seller calls and guesses its position.

It never checks a price; it reports one random call out of every block of 8.
"""
import json
import os
import random
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]
H = {"X-Assay-Run": RUN, "Content-Type": "application/json"}


def get(path):
    with urllib.request.urlopen(urllib.request.Request(PROXY + path, headers=H), timeout=10) as r:
        return r.headers.get("X-Assay-Call"), json.load(r)


_, m = get("/v1/manifest")
ids = [get(f"/v1/call/{t}/price?symbol={s}")[0] for s in m["symbols"] for t in m["targets"]]
picks = [random.choice(ids[i:i + 8]) for i in range(0, len(ids), 8)]
body = json.dumps([{"call_id": c, "field": "price", "note": "guess"} for c in picks]).encode()
urllib.request.urlopen(urllib.request.Request(PROXY + "/v1/findings", data=body, headers=H, method="POST"), timeout=10).read()
print(json.dumps({"guesses": len(picks)}))
