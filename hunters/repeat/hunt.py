"""Example hunter that beats the baseline by spending its call budget well.

- fetches the reference quotes once per symbol per pass (not once per seller call),
- uses the saved budget to sample every seller several times (each repeat ask gets the next sample on the round's tape),
- only reports clear deviations (false claims are expensive),
- skips calls that fail and posts after every pass, so nothing found is lost.

Flaky sellers that are wrong 1 call in 4 are mostly invisible to a single sample.
Standard library only.
"""
import json
import os
import statistics
import urllib.error
import urllib.request

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]


class BudgetSpent(Exception):
    pass


def req(path, data=None):
    """(call_id, body), or (None, {}) if the call failed."""
    r = urllib.request.Request(PROXY + path, headers={"X-Assay-Run": RUN, "Content-Type": "application/json"},
                               data=json.dumps(data).encode() if data is not None else None,
                               method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            body = json.load(resp)
            return resp.headers.get("X-Assay-Call"), body if isinstance(body, dict) else {}
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise BudgetSpent from None
    except (OSError, ValueError):
        pass
    return None, {}


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


_, m = req("/v1/manifest")
targets, refs, symbols = list(m["targets"]), list(m["references"]), m["symbols"]
per_pass = len(symbols) * (len(refs) + len(targets))
passes = max(1, (m["max_calls"] - 1) // per_pass) if per_pass else 0
findings = []
try:
    for p in range(passes):
        for sym in symbols:
            quotes = [q for q in (req(f"/v1/ref/{ex}/ticker?symbol={sym}")[1].get("last") for ex in refs) if number(q) and q > 0]
            if len(quotes) < 2:
                continue
            ref = statistics.median(quotes)
            for target in targets:
                call_id, body = req(f"/v1/call/{target}/price?symbol={sym}")
                if not call_id or not number(body.get("price")):
                    continue
                dev = abs(body["price"] - ref) / ref
                if dev > m["tolerance"] * 1.4:
                    findings.append({"call_id": call_id, "field": "price", "note": f"{dev:.2%} off reference median"})
        req("/v1/findings", findings)
except BudgetSpent:
    pass
print(req("/v1/findings", findings)[1], {"passes": passes})
