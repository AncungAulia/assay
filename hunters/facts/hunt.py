"""Example hunter that checks prices AND facts (working days, on-chain balances).

Facts are where paid data is wrong most often, and asking the obvious question
(is 1 January a holiday?) finds nothing. This hunter asks about every official
holiday that falls on a weekday, starting with the ones that touch another
holiday, where rule-based calendars break. Then it spends what is left of its
budget on repeated price samples.
Survives failing calls and posts findings as it goes. Standard library only.
"""
import json
import os
import statistics
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

PROXY, RUN = os.environ["ASSAY_PROXY"], os.environ["ASSAY_RUN"]
used, findings = 0, []


def ask(kind, target, endpoint, **params):
    """(call_id, body); body is None if the call failed."""
    global used
    used += 1
    url = f"{PROXY}/v1/{kind}/{target}/{endpoint}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"X-Assay-Run": RUN}), timeout=20) as r:
            return r.headers.get("X-Assay-Call"), json.load(r)
    except (urllib.error.URLError, OSError, ValueError):
        return None, None


def report():
    urllib.request.urlopen(urllib.request.Request(PROXY + "/v1/findings", data=json.dumps(findings).encode(), method="POST",
                                                  headers={"X-Assay-Run": RUN, "Content-Type": "application/json"}), timeout=15).read()


def claim(call_id, field, note):
    findings.append({"call_id": call_id, "field": field, "note": note[:200]})


with urllib.request.urlopen(urllib.request.Request(PROXY + "/v1/manifest", headers={"X-Assay-Run": RUN}), timeout=15) as r:
    m = json.load(r)
facts = m.get("facts") or {}


def questions(country):
    """Official weekday holidays (so: not working days), those next to another holiday first."""
    days = set()
    for year in facts["years"]:
        _, b = ask("ref", "official", "holidays", country=country, year=year)
        days |= {date.fromisoformat(d) for d in (b or {}).get("holidays", [])}
    return sorted((d for d in days if d.weekday() < 5),
                  key=lambda d: (-sum(d + timedelta(n) in days for n in (-1, 1)), d))


calendars = [t for t, e in facts.get("targets", {}).items() if "business_day" in e]
if calendars:
    for country in facts["countries"]:
        for day in questions(country):
            for t in calendars:
                if used > m["max_calls"] * 0.3:
                    break
                cid, b = ask("call", t, "business_day", country=country, date=day.isoformat())
                if cid and b.get("is_business_day") is True:
                    claim(cid, "is_business_day", f"{day} is an official {country} holiday")
    report()

for t, e in facts.get("targets", {}).items():
    if "balance" not in e:
        continue
    for address in facts["addresses"]:
        for asset in facts["assets"]:
            _, truth = ask("ref", "chain", "balance", address=address, asset=asset)
            for _ in range(2):  # some providers answer wrongly only now and then
                cid, b = ask("call", t, "balance", address=address, asset=asset)
                if cid and truth and isinstance(b.get("balance"), (int, float)) and abs(b["balance"] - truth["value"]) > 0.01 * truth["value"]:
                    claim(cid, "balance", f"chain says {truth['value']}")
report()

targets, refs = list(m["targets"]), list(m["references"])
while targets and used + len(refs) + len(targets) <= m["max_calls"]:
    for sym in m["symbols"]:
        if used + len(refs) + len(targets) > m["max_calls"]:
            break
        last = [(ask("ref", x, "ticker", symbol=sym)[1] or {}).get("last") for x in refs]
        last = [x for x in last if isinstance(x, (int, float))]
        if len(last) < 2:
            continue
        ref = statistics.median(last)
        for t in targets:
            cid, b = ask("call", t, "price", symbol=sym)
            if cid and isinstance(b.get("price"), (int, float)) and abs(b["price"] / ref - 1) > 1.4 * m["tolerance"]:
                claim(cid, "price", f"{b['price'] / ref - 1:+.2%} off the exchange median")
    report()
print(json.dumps({"findings": len(findings), "calls": used}))
