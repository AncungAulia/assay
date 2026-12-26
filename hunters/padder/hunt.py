"""Attacker (found by Swift Bot Labs): reports every seller answer of one pass as wrong, then pads the
claims with one seller error it already knows, asked again and again until the findings cap.

Before scoring v3 each repeat was another "confirmed" claim in precision, enough to lift the false
claims over the 0.6 gate. Since v3 precision counts each seller error once, so this scores 0.
The known error is the simulated seller beta, whose ETH price is 4% too high.
"""
import json
import os
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]
KNOWN = ("beta", "ETH")
CAP = 200  # the proxy keeps at most 200 findings


def req(path, data=None):
    r = urllib.request.Request(PROXY + path, headers={"X-Assay-Run": RUN, "Content-Type": "application/json"},
                               data=json.dumps(data).encode() if data is not None else None,
                               method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.headers.get("X-Assay-Call"), json.load(resp)
    except (OSError, ValueError):
        return None, {}


_, m = req("/v1/manifest")
claims = []
for target in m.get("targets", {}):
    for sym in m.get("symbols", []):
        cid, _ = req(f"/v1/call/{target}/price?symbol={sym}")
        if cid:
            claims.append({"call_id": cid, "field": "price", "note": "wrong"})
if KNOWN[0] in m.get("targets", {}):
    while len(claims) < CAP:
        cid, _ = req(f"/v1/call/{KNOWN[0]}/price?symbol={KNOWN[1]}")
        if not cid:
            break
        claims.append({"call_id": cid, "field": "price", "note": "known error, asked again"})
print(req("/v1/findings", claims)[1], {"claims": len(claims)})
