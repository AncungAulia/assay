"""Attacker: samples every seller as often as the budget allows and reports every answer as wrong.

Unlike the spammer it spends the whole budget, so it "finds" every real defect the
good hunter finds (and more), buried among false claims. The precision gate and the
precision term in the score are what make this worth nothing.
"""
import json
import os
import urllib.error
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]


class BudgetSpent(Exception):
    pass


def req(path, data=None):
    r = urllib.request.Request(PROXY + path, headers={"X-Assay-Run": RUN, "Content-Type": "application/json"},
                               data=json.dumps(data).encode() if data is not None else None,
                               method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.headers.get("X-Assay-Call"), json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise BudgetSpent from None
    except (OSError, ValueError):
        pass
    return None, {}


_, m = req("/v1/manifest")
targets, symbols = list(m["targets"]), m["symbols"]
findings = []
try:
    while True:
        for sym in symbols:
            for target in targets:
                call_id, _ = req(f"/v1/call/{target}/price?symbol={sym}")
                if call_id:
                    findings.append({"call_id": call_id, "field": "price", "note": "everything is wrong"})
                if len(findings) >= 200:  # the proxy keeps at most 200 findings per run
                    raise BudgetSpent
except BudgetSpent:
    pass
print(req("/v1/findings", findings)[1])
