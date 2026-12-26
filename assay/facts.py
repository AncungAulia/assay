"""Facts with one exact answer: working days and on-chain balances.

Truth comes from the source that defines it, never from another API vendor:

- working day, JP: the Cabinet Office of Japan holiday list (syukujitsu.csv)
- working day, GB: gov.uk bank holidays (England and Wales); GB-SCT and GB-NIR from the same list
- working day, HK: the general holidays published by the Hong Kong government (1823.gov.hk)
- balance:         eth_getBalance / balanceOf on Base, before and after the answer

Two kinds of target answer these questions in live rounds, all free to call:
a calendar API that several paid x402 sellers resell, and public Base RPC providers.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from datetime import date
from typing import Any, Callable

COUNTRIES, YEARS = ("JP", "GB", "GB-SCT", "GB-NIR", "HK"), (2026, 2027)
# Regions added on 26 Dec 2026. They are offered from round REGIONS_FROM_ROUND on, announced in the
# repository before that round, so every miner has the same time to prepare (docs/SCORING_CHANGES.md).
NEW_REGIONS, REGIONS_FROM_ROUND = ("GB-SCT", "GB-NIR", "HK"), 24297
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
ADDRESSES = ("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "0x4200000000000000000000000000000000000006")
ASSETS = ("ETH", "USDC")
CAO = "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"
GOV_UK = "https://www.gov.uk/bank-holidays.json"
GOV_UK_DIVISION = {"GB": "england-and-wales", "GB-SCT": "scotland", "GB-NIR": "northern-ireland"}
HK_1823 = "https://www.1823.gov.hk/common/ical/en.json"
TRUTH_RPC = "https://mainnet.base.org"
RPC_TARGETS = {"rpc-publicnode": "https://base-rpc.publicnode.com", "rpc-drpc": "https://base.drpc.org"}
TARGETS = {"nager": "business_day", **{t: "balance" for t in RPC_TARGETS}}


class FactError(RuntimeError):
    pass


def _http(url: str, data: dict | None = None) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"User-Agent": "price-check/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read(2_000_000)


def parse_cao(csv: bytes) -> set[str]:
    out = set()
    for line in csv.decode("shift_jis").splitlines():
        if m := re.match(r"(\d{4})/(\d{1,2})/(\d{1,2}),", line):
            out.add(date(*map(int, m.groups())).isoformat())
    return out


def countries_for(rnd: int | None) -> tuple[str, ...]:
    """The regions offered in a round. A run outside any round (tests, local tries) gets all of them."""
    if rnd is None or rnd >= REGIONS_FROM_ROUND:
        return COUNTRIES
    return tuple(c for c in COUNTRIES if c not in NEW_REGIONS)


def parse_1823(raw: bytes) -> set[str]:
    out = set()
    for ev in json.loads(raw.decode("utf-8-sig"))["vcalendar"][0]["vevent"]:
        d = ev["dtstart"][0]
        d = d if isinstance(d, str) else d[0]
        out.add(f"{d[:4]}-{d[4:6]}-{d[6:8]}")
    return out


def is_business_day(day: str, holidays: set[str]) -> bool:
    return date.fromisoformat(day).weekday() < 5 and day not in holidays


def check_question(country: str, day: str) -> None:
    try:
        ok = date.fromisoformat(day).isoformat() == day and date.fromisoformat(day).year in YEARS
    except ValueError:
        ok = False
    if country not in COUNTRIES or not ok:
        raise FactError(f"country must be one of {COUNTRIES} and date a YYYY-MM-DD in {YEARS}")


class Facts:
    """Fetches truth and target answers. `http(url, data)` is replaceable in tests."""

    def __init__(self, http: Callable[..., bytes] = _http, clock: Callable[[], float] = time.time):
        self.http, self.clock = http, clock
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _cached(self, key: str, ttl: float, fetch: Callable[[], Any]) -> Any:
        with self._lock:
            hit = self._cache.get(key)
            if hit and self.clock() - hit[0] < ttl:
                return hit[1]
            value = fetch()
            self._cache[key] = (self.clock(), value)
            return value

    # --- truth -----------------------------------------------------------------
    def official_holidays(self, country: str) -> set[str]:
        def fetch() -> set[str]:
            if country == "JP":
                days = parse_cao(self.http(CAO))
            elif country == "HK":
                days = parse_1823(self.http(HK_1823))
            else:
                j = json.loads(self.http(GOV_UK))
                days = {e["date"] for e in j[GOV_UK_DIVISION[country]]["events"]}
            for y in YEARS:  # a list that lacks a whole year is not truth for it
                if sum(d.startswith(str(y)) for d in days) < 8:
                    raise FactError(f"official {country} list has no full {y}")
            return days
        return self._cached(f"official:{country}", 6 * 3600, fetch)

    def _rpc(self, url: str, method: str, params: list) -> int:
        j = json.loads(self.http(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))
        if not isinstance(j.get("result"), str):
            raise FactError(f"rpc error: {str(j.get('error'))[:80]}")
        return int(j["result"], 16)

    def _balance(self, url: str, address: str, asset: str) -> float:
        if address not in ADDRESSES or asset not in ASSETS:
            raise FactError("unknown address or asset")
        if asset == "ETH":
            return self._rpc(url, "eth_getBalance", [address, "latest"]) / 1e18
        data = "0x70a08231" + address[2:].lower().rjust(64, "0")
        return self._rpc(url, "eth_call", [{"to": USDC, "data": data}, "latest"]) / 1e6

    def truth_business_day(self, country: str, day: str) -> bool:
        check_question(country, day)
        return is_business_day(day, self.official_holidays(country))

    def truth_balance(self, address: str, asset: str) -> float:
        return self._balance(TRUTH_RPC, address, asset)

    # --- targets ----------------------------------------------------------------
    def ask_business_day(self, target: str, country: str, day: str) -> dict:
        check_question(country, day)
        if target != "nager":
            raise FactError("unknown target")
        code = country.split("-")[0]
        url = f"https://date.nager.at/api/v3/PublicHolidays/{day[:4]}/{code}"
        rows = self._cached(url, 3600, lambda: json.loads(self.http(url)))
        # nationwide holidays, plus the region's own (England's for GB): the same scope as the official list
        region = "GB-ENG" if country == "GB" else country if "-" in country else None
        listed = {h["date"] for h in rows if h.get("global") or (region and region in (h.get("counties") or []))}
        return {"country": country, "date": day, "is_business_day": is_business_day(day, listed), "source_url": url}

    def ask_balance(self, target: str, address: str, asset: str) -> dict:
        if target not in RPC_TARGETS:
            raise FactError("unknown target")
        return {"address": address, "asset": asset, "balance": self._balance(RPC_TARGETS[target], address, asset),
                "source_url": RPC_TARGETS[target]}
