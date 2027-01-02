"""Paid x402 calendar sellers in the live exam: bought on a schedule, served from the purchase.

    python -m assay.paid prefetch --catalog sellers/x402_live.json --out ~/.assay/paid \\
        --key-file ~/.assay/wallet.key --ledger ~/.assay/paid-ledger.jsonl

Once a day the validator buys each seller's holiday list for every country and year it offers (one
purchase answers every date of that year), under hard spending caps, and writes what it bought to a
folder. The targets app reads that folder read-only and answers the hunters' questions from it
(assay/facts.py). So:

- the wallet key never enters a container, and stays on the validator host;
- the cost is fixed by the schedule (sellers x countries x years per day), whatever the hunters ask,
  so no hunter can spend the validator's money;
- every answer a hunter gets names the purchase it came from (time, transaction, SHA-256 of the body).

The catalog (a JSON file, see `load_catalog`) lists the sellers: how to ask, the price, and the address
they are paid at. A seller that asks for more, or for payment elsewhere, is refused (assay/x402.py).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from .x402 import Caps, Ledger, Refused, buy, load_account, usd_to_units

REFRESH_S = 20 * 3600     # buy again after this long (a day, with room for the timer's jitter)
MAX_AGE_S = 48 * 3600     # an answer older than this is not served: the call fails instead


def load_catalog(path: str | Path) -> dict:
    """{"from_round": int, "years": [2026, 2027], "sellers": [{"target", "countries", "method", "url", "body",
    "usd", "pay_to"}]}; "url" and "body" may use {country} and {year}."""
    cat = json.loads(Path(path).read_text(encoding="utf-8"))
    for s in cat["sellers"]:
        if not (s["target"] and s["countries"] and s["url"].startswith("https://") and s["pay_to"].startswith("0x")):
            raise ValueError(f"bad catalog entry {s.get('target')!r}")
        usd_to_units(s["usd"])
    return cat


def holidays_in(answer: Any, year: int) -> list[str]:
    """The national holidays of `year` in a seller's answer. The sellers use a few shapes of one idea: a
    list of rows with a date and, for most, a flag saying the day is national (not regional)."""
    j = answer
    for key in ("data",):
        if isinstance(j, dict) and isinstance(j.get(key), dict):
            j = j[key]
    rows = next((j[k] for k in ("holidays", "festivos") if isinstance(j, dict) and isinstance(j.get(k), list)), None)
    if rows is None:
        raise ValueError("no holiday list in the answer")
    out = set()
    for r in rows:
        day = r.get("date") or r.get("fecha")
        if not isinstance(day, str) or not day.startswith(f"{year}-"):
            continue
        national = r.get("global", r.get("is_global", r.get("national", True)))
        if r.get("ambito") is not None:
            national = r["ambito"] == "nacional"
        if national:
            out.add(day[:10])
    return sorted(out)


def _fill(value: Any, country: str, year: int) -> Any:
    if value == "{year}":
        return year  # a JSON body asks for the year as a number
    if isinstance(value, str):
        return value.replace("{country}", country).replace("{year}", str(year))
    if isinstance(value, dict):
        return {k: _fill(v, country, year) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, country, year) for v in value]
    return value


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)  # readers never see half a file


def prefetch(catalog: dict, out: Path, account, caps: Caps, ledger: Ledger, purchases: Path,
             now: float | None = None, buyer=buy) -> dict[str, str]:
    """Buy every (seller, country, year) whose last purchase is older than REFRESH_S. Returns what happened
    to each, e.g. {"shop#JP-2026": "bought"}. Stops buying at the first cap it reaches."""
    now = time.time() if now is None else now
    result: dict[str, str] = {}
    stop = None
    for s in catalog["sellers"]:
        for country in s["countries"]:
            for year in catalog["years"]:
                name = f"{s['target']}#{country}-{year}"
                path = out / s["target"] / f"{country}-{year}.json"
                try:
                    if now - json.loads(path.read_text())["bought_at"] < REFRESH_S:
                        result[name] = "fresh"
                        continue
                except (OSError, ValueError, KeyError):
                    pass
                if stop:
                    result[name] = f"skipped: {stop}"
                    continue
                seller = {"id": name, "kind": "calendar", "method": s["method"], "url": _fill(s["url"], country, year),
                          "body": _fill(s.get("body"), country, year), "usd": s["usd"], "pay_to": s["pay_to"]}
                try:
                    rec = buyer(seller, account, caps, ledger)
                except Refused as exc:
                    result[name] = f"refused: {exc}"
                    if "cap" in str(exc):
                        stop = "a spending cap was reached"
                    continue
                with purchases.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"type": "purchase", **rec}) + "\n")
                if rec.get("outcome") not in ("delivered", "free"):
                    result[name] = f"not delivered: {rec.get('status') or rec.get('error')}"
                    continue
                try:
                    days = holidays_in(json.loads(rec["answer"]), year)
                except ValueError as exc:
                    result[name] = f"unreadable answer: {exc}"
                    continue
                _write(path, {"target": s["target"], "country": country, "year": year, "holidays": days,
                              "url": seller["url"], "bought_at": rec.get("answered_at") or now, "tx": rec.get("tx"),
                              "sha256": hashlib.sha256(rec["answer"].encode()).hexdigest(), "usd": rec.get("usd", 0)})
                result[name] = "bought"
    _write(out / "index.json", {"from_round": int(catalog["from_round"]), "max_age_s": MAX_AGE_S, "years": catalog["years"],
                                "sellers": {s["target"]: {"countries": s["countries"]} for s in catalog["sellers"]}})
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prefetch")
    p.add_argument("--catalog", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--key-file", required=True)
    p.add_argument("--ledger", required=True)
    a = ap.parse_args(argv)
    caps = Caps.from_env()
    if not (caps.day and caps.total):
        print("set X402_MAX_DAY_USD and X402_MAX_TOTAL_USD: without caps nothing is bought", file=sys.stderr)
        return 2
    out = Path(a.out).expanduser()
    result = prefetch(load_catalog(a.catalog), out, load_account(a.key_file), caps, Ledger(Path(a.ledger).expanduser()),
                      out / "purchases.jsonl")
    for name, what in result.items():
        print(f"{name:60} {what}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
