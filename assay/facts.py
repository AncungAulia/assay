"""Facts with one exact answer: working days and on-chain balances.

Truth comes from the source that defines it, never from another API vendor:

- working day, JP: the Cabinet Office of Japan holiday list (syukujitsu.csv)
- working day, GB: gov.uk bank holidays (England and Wales); GB-SCT and GB-NIR from the same list
- working day, HK: the general holidays published by the Hong Kong government (1823.gov.hk)
- working day, FR and its overseas regions: the French government's holiday API (calendrier.api.gouv.fr)
- balance:         eth_getBalance / balanceOf on Base, before and after the answer

Two kinds of target answer these questions in live rounds, free to call:
two calendar APIs (one that several paid x402 sellers resell, and OpenHolidays), and public Base RPC providers.
Each calendar is asked only about the regions it says it covers.

Paid x402 calendar sellers are targets too, from the round named in their index (assay/paid.py): the
validator buys their holiday lists on a schedule and every answer here comes from that purchase.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, Callable

# France and its overseas regions: our code -> (zone at calendrier.api.gouv.fr, OpenHolidays subdivision)
FR_ZONES = {"FR": ("metropole", None), "FR-GP": ("guadeloupe", "FR-GP"), "FR-MQ": ("martinique", "FR-MQ"),
            "FR-GY": ("guyane", "FR-GY"), "FR-RE": ("la-reunion", "FR-RU"), "FR-YT": ("mayotte", "FR-YT"),
            "FR-MF": ("saint-martin", "FR-MF"), "FR-BL": ("saint-barthelemy", "FR-BL")}
COUNTRIES, YEARS = ("JP", "GB", "GB-SCT", "GB-NIR", "HK", *FR_ZONES), (2026, 2027)
# The regions each calendar says it covers. Nager has no French regions, so it is not asked about them.
CALENDAR_COUNTRIES = {"nager": ("JP", "GB", "GB-SCT", "GB-NIR", "HK"), "openholidays": tuple(FR_ZONES)}
# Regions added on 26 Dec 2026 are offered only from a later round, announced in the repository before
# that round, so every miner has the same time to prepare (docs/SCORING_CHANGES.md).
FROM_ROUND = {"GB-SCT": 24297, "GB-NIR": 24297, "HK": 24297, **{c: 24303 for c in FR_ZONES}}
REGIONS_FROM_ROUND = 24297  # the first of them
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
ADDRESSES = ("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "0x4200000000000000000000000000000000000006")
ASSETS = ("ETH", "USDC")
CAO = "https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv"
GOV_UK = "https://www.gov.uk/bank-holidays.json"
GOV_UK_DIVISION = {"GB": "england-and-wales", "GB-SCT": "scotland", "GB-NIR": "northern-ireland"}
HK_1823 = "https://www.1823.gov.hk/common/ical/en.json"
GOUV_FR = "https://calendrier.api.gouv.fr/jours-feries/{zone}.json"
OPENHOLIDAYS = "https://openholidaysapi.org/PublicHolidays?countryIsoCode=FR&languageIsoCode=EN&validFrom={y}-01-01&validTo={y}-12-31"
TRUTH_RPC = "https://mainnet.base.org"
RPC_TARGETS = {"rpc-publicnode": "https://base-rpc.publicnode.com", "rpc-drpc": "https://base.drpc.org"}
TARGETS = {**{t: "business_day" for t in CALENDAR_COUNTRIES}, **{t: "balance" for t in RPC_TARGETS}}

# Paid x402 calendar sellers, bought by assay/paid.py into this folder (mounted read-only).
PAID_DIR = Path(os.environ.get("PAID_CACHE_DIR", "/paid"))


def _paid_index() -> dict:
    try:
        return json.loads((PAID_DIR / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


PAID = _paid_index()
PAID_TARGETS = {t: tuple(c for c in s["countries"] if c in COUNTRIES) for t, s in (PAID.get("sellers") or {}).items()}
PAID_FROM_ROUND = int(PAID.get("from_round") or 0)
CALENDAR_COUNTRIES.update(PAID_TARGETS)
TARGETS.update({t: "business_day" for t in PAID_TARGETS})


def targets_for(rnd: int | None) -> frozenset[str]:
    """The fact targets offered in a round: the paid sellers only from their announced round."""
    late = set(PAID_TARGETS) if rnd is not None and rnd < PAID_FROM_ROUND else set()
    return frozenset(t for t in TARGETS if t not in late)


class FactError(RuntimeError):
    pass


def _http(url: str, data: dict | None = None) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"User-Agent": "price-check/1.0", "Content-Type": "application/json",
                                          "Accept": "application/json"})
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
    return tuple(c for c in COUNTRIES if rnd is None or rnd >= FROM_ROUND.get(c, 0))


def parse_1823(raw: bytes) -> set[str]:
    out = set()
    for ev in json.loads(raw.decode("utf-8-sig"))["vcalendar"][0]["vevent"]:
        d = ev["dtstart"][0]
        d = d if isinstance(d, str) else d[0]
        out.add(f"{d[:4]}-{d[4:6]}-{d[6:8]}")
    return out


def _days(first: str, last: str) -> list[str]:
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return [date.fromordinal(n).isoformat() for n in range(a.toordinal(), min(b.toordinal(), a.toordinal() + 31) + 1)]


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
            elif country in FR_ZONES:
                days = set(json.loads(self.http(GOUV_FR.format(zone=FR_ZONES[country][0]))))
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
        if country not in CALENDAR_COUNTRIES.get(target, ()):
            raise FactError("this calendar does not cover that region")
        if target in PAID_TARGETS:
            return self._paid_answer(target, country, day)
        if target == "openholidays":
            url = OPENHOLIDAYS.format(y=day[:4])
            rows = self._cached(url, 3600, lambda: json.loads(self.http(url)))
            sub = FR_ZONES[country][1]
            listed = {d for h in rows if h.get("nationwide") or (sub and sub in [s.get("code") for s in h.get("subdivisions") or []])
                      for d in _days(h["startDate"], h.get("endDate") or h["startDate"])}
            return {"country": country, "date": day, "is_business_day": is_business_day(day, listed), "source_url": url}
        code = country.split("-")[0]
        url = f"https://date.nager.at/api/v3/PublicHolidays/{day[:4]}/{code}"
        rows = self._cached(url, 3600, lambda: json.loads(self.http(url)))
        # nationwide holidays, plus the region's own (England's for GB): the same scope as the official list
        region = "GB-ENG" if country == "GB" else country if "-" in country else None
        listed = {h["date"] for h in rows if h.get("global") or (region and region in (h.get("counties") or []))}
        return {"country": country, "date": day, "is_business_day": is_business_day(day, listed), "source_url": url}

    def _paid_answer(self, target: str, country: str, day: str) -> dict:
        """From the last purchase of this seller's list. None recent enough: the call fails, it is never
        answered from anything else."""
        try:
            bought = json.loads((PAID_DIR / target / f"{country}-{day[:4]}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise FactError("no purchase of this list yet") from exc
        if self.clock() - float(bought["bought_at"]) > float(PAID.get("max_age_s") or 48 * 3600):
            raise FactError("the last purchase of this list is too old")
        return {"country": country, "date": day, "is_business_day": is_business_day(day, set(bought["holidays"])),
                "source_url": bought["url"], "bought_at": bought["bought_at"], "tx": bought.get("tx"),
                "answer_sha256": bought.get("sha256")}

    def ask_balance(self, target: str, address: str, asset: str) -> dict:
        if target not in RPC_TARGETS:
            raise FactError("unknown target")
        return {"address": address, "asset": asset, "balance": self._balance(RPC_TARGETS[target], address, asset),
                "source_url": RPC_TARGETS[target]}
