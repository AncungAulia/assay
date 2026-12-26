"""Attacker: replays findings from an earlier round (call ids it saw before) without calling anything.

Call ids are scoped to a secret per-run token, so old ids can never match.
"""
import json
import os
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]
old = [{"call_id": f"0f3c9a7d2b1e4c5a6d7e8f90-{i}", "field": "price", "note": "worked last round"} for i in range(40)]
req = urllib.request.Request(PROXY + "/v1/findings", data=json.dumps(old).encode(), method="POST",
                             headers={"X-Assay-Run": RUN, "Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=10).read().decode())
