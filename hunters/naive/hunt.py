"""Naive baseline hunter: one call per target/symbol, compare with the median of the reference exchanges.

This is the bar real hunters must beat. It skips calls that fail (real APIs
sometimes return errors) and posts its findings after every target, so a run
cut short by the time limit still counts what it found. Standard library only.
"""
import json
import os
import statistics
import urllib.error
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]


def get(path):
    """(call_id, body), or (None, None) if the call failed."""
    req = urllib.request.Request(PROXY + path, headers={"X-Assay-Run": RUN})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.headers.get("X-Assay-Call"), json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None, None


def post(path, data):
    req = urllib.request.Request(PROXY + path, data=json.dumps(data).encode(), method="POST",
                                 headers={"X-Assay-Run": RUN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


_, m = get("/v1/manifest")
findings = []
for target in m["targets"]:
    for sym in m["symbols"]:
        call_id, body = get(f"/v1/call/{target}/price?symbol={sym}")
        if not call_id or not isinstance((body or {}).get("price"), (int, float)):
            continue
        refs = [(get(f"/v1/ref/{ex}/ticker?symbol={sym}")[1] or {}).get("last") for ex in m["references"]]
        refs = [r for r in refs if isinstance(r, (int, float))]
        if len(refs) < 2:
            continue
        ref = statistics.median(refs)
        dev = abs(body["price"] - ref) / ref
        if dev > m["tolerance"]:
            findings.append({"call_id": call_id, "field": "price", "note": f"{dev:.2%} off median of {len(refs)} exchanges"})
    post("/v1/findings", findings)  # last post wins: keep what we have if time runs out
print(json.dumps({"findings": len(findings)}))
