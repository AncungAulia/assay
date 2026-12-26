"""Localnet stand-ins for paid data APIs ("sellers") and reference exchanges.

Each seller has one built-in, persistent defect so hunters have something real
to find besides the validator's injected mutants:

- alpha: honest (true price within +-0.05%)
- beta:  ETH is priced from a bad feed, 4% too high
- gamma: serves 5-minute-old prices while stamping them with the current time
- delta: usually right, but about 1 call in 4 returns a price 2-6% off (flaky upstream)
- epsilon: right everywhere except ARB, which is off by a factor of 10 (decimal bug)

One call per symbol finds beta and epsilon. Finding delta's errors across many
symbols needs repeated sampling within the call budget, which is where good
hunters beat the naive baseline.

With WORLD=live (see assay/live.py) the sellers start from real Binance prices
instead of the simulated market, the references are Coinbase, Kraken and OKX,
and three real third-party price APIs (CoinGecko, CoinPaprika, DIA) are served
as extra "wild" targets with no planted defects of their own.

Run:  uvicorn assay.targets.app:app --port 9000      (WORLD=sim by default)
"""

from __future__ import annotations

import os
import random
import threading
import time

from fastapi import FastAPI, HTTPException

from .. import live
from ..facts import Facts
from ..sim import SYMBOLS, _unit, exchange_quote, true_price

WORLD = os.environ.get("WORLD", "sim")
app = FastAPI(title=f"assay targets ({WORLD})")
EXCHANGES = live.REFERENCE_SOURCES if WORLD == "live" else ("ex1", "ex2", "ex3")
MARKET = live.Market() if WORLD == "live" else None
FACTS = Facts() if WORLD == "live" else None


def _price(s: str, now: float, age: float = 0.0) -> float:
    """The market price the sellers start from (`age` seconds ago)."""
    if MARKET is None:
        return true_price(s, now - age)
    try:
        feed = MARKET.feed_at(age) if age else MARKET.feed()
        return feed[s]
    except Exception as exc:  # upstream down: the seller call fails visibly, never silently
        raise HTTPException(502, f"price feed unavailable: {type(exc).__name__}") from exc


@app.on_event("startup")
def _poll_feed() -> None:
    """Live mode: sample the feed every 15 s so gamma has 5-minute-old prices to serve."""
    if MARKET is None:
        return

    def loop() -> None:
        while True:
            try:
                MARKET.feed()
            except Exception:
                pass
            time.sleep(15)

    threading.Thread(target=loop, daemon=True).start()


def _symbol(symbol: str) -> str:
    s = symbol.upper()
    if s not in SYMBOLS:
        raise HTTPException(404, f"unknown symbol {symbol}")
    return s


@app.get("/alpha/price")
def alpha_price(symbol: str):
    s, now = _symbol(symbol), time.time()
    return {"symbol": s, "price": round(_price(s, now) * (1 + 0.0005 * _unit("alpha", s, int(now))), 6), "ts": int(now)}


@app.get("/beta/price")
def beta_price(symbol: str):
    s, now = _symbol(symbol), time.time()
    price = _price(s, now) * (1.04 if s == "ETH" else 1.0)
    return {"symbol": s, "price": round(price, 6), "ts": int(now)}


@app.get("/gamma/price")
def gamma_price(symbol: str):
    s, now = _symbol(symbol), time.time()
    return {"symbol": s, "price": round(_price(s, now, age=300), 6), "ts": int(now)}


_rng = random.SystemRandom()


@app.get("/delta/price")
def delta_price(symbol: str):
    s, now = _symbol(symbol), time.time()
    price = _price(s, now)
    if _rng.random() < 0.25:
        price *= 1 + _rng.choice((-1, 1)) * _rng.uniform(0.02, 0.06)
    return {"symbol": s, "price": round(price, 6), "ts": int(now)}


@app.get("/epsilon/price")
def epsilon_price(symbol: str):
    s, now = _symbol(symbol), time.time()
    price = _price(s, now) * (10 if s == "ARB" else 1)
    return {"symbol": s, "price": round(price, 6), "ts": int(now)}


@app.get("/ref/{exchange}/ticker")
def ref_ticker(exchange: str, symbol: str):
    if exchange not in EXCHANGES:
        raise HTTPException(404, "unknown exchange")
    s, now = _symbol(symbol), time.time()
    if MARKET is not None:
        try:
            return MARKET.reference(exchange, s)
        except Exception as exc:
            raise HTTPException(502, f"{exchange} unavailable: {type(exc).__name__}") from exc
    return {"exchange": exchange, "symbol": s, "last": round(exchange_quote(exchange, s, now), 6), "ts": int(now)}


@app.get("/ref/{exchange}/at")
def ref_at(exchange: str, symbol: str, ts: int):
    """Price range on one exchange around a past moment (at most a day back)."""
    if exchange not in EXCHANGES:
        raise HTTPException(404, "unknown exchange")
    s, now = _symbol(symbol), time.time()
    if not now - 86_400 <= ts <= now:
        raise HTTPException(400, "ts must be within the last day")
    if MARKET is not None:
        try:
            return MARKET.reference_at(exchange, s, ts)
        except Exception as exc:
            raise HTTPException(502, f"{exchange} unavailable: {type(exc).__name__}") from exc
    start, end = ts - live.ASOF_BEFORE_S, ts + live.ASOF_AFTER_S
    quotes = [exchange_quote(exchange, s, t) for t in range(start, end + 1, 10)]
    return {"exchange": exchange, "symbol": s, "low": round(min(quotes), 6), "high": round(max(quotes), 6),
            "ts": ts, "from": start, "to": end}


@app.get("/wild/{target}/price")
def wild_price(target: str, symbol: str):
    """Live mode only: a real third-party price API, normalized, with its raw answer attached."""
    if MARKET is None or target not in live.WILD_TARGETS:
        raise HTTPException(404, "unknown target")
    s = _symbol(symbol)
    try:
        return MARKET.wild(target, s)
    except Exception as exc:
        raise HTTPException(502, f"{target} unavailable: {type(exc).__name__}") from exc


def _fact(fn, *args):
    if FACTS is None:
        raise HTTPException(404, "facts exist only in the live world")
    try:
        return fn(FACTS, *args)
    except Exception as exc:  # an upstream that fails is a failed call, never a wrong answer
        raise HTTPException(502, f"unavailable: {type(exc).__name__}: {str(exc)[:120]}") from exc


@app.get("/facts/{target}/business_day")
def fact_business_day(target: str, country: str, date: str):
    return _fact(Facts.ask_business_day, target, country, date)


@app.get("/facts/{target}/balance")
def fact_balance(target: str, address: str, asset: str):
    return _fact(Facts.ask_balance, target, address, asset)


@app.get("/truth/business_day")
def truth_business_day(country: str, date: str):
    return {"value": _fact(Facts.truth_business_day, country, date)}


@app.get("/truth/balance")
def truth_balance(address: str, asset: str):
    return {"value": _fact(Facts.truth_balance, address, asset)}


@app.get("/ref/official/holidays")
def official_holidays(country: str, year: int):
    """The official holiday list, for hunters."""
    days = _fact(Facts.official_holidays, country)
    return {"country": country, "year": year, "holidays": sorted(d for d in days if d.startswith(str(year)))}


@app.get("/health")
def health():
    return {"ok": True}
