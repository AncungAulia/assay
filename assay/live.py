"""The live world: real market data from free public APIs (WORLD=live).

Three roles, all fetched by the targets container (which has internet access;
hunters never do):

- references: Coinbase, Kraken and OKX spot tickers. The validator's ground truth.
- feed: Binance spot prices. The simulated sellers (alpha..epsilon) start from
  this real price and add their built-in defects, so only the defects are synthetic.
- wild targets: CoinGecko, CoinPaprika and DIA. Real third-party price APIs with
  no planted defects of their own; a confirmed finding there is a real-world error.
  Each answer carries the source URL, its own timestamp and the raw slice it came
  from, so a finding can be rechecked.

Calls are batched where the API allows and cached briefly, which keeps the load
far under every free rate limit (CoinGecko is the tightest, ~30 calls/min).
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from collections import deque
from typing import Any, Callable

SYMBOLS = ("BTC", "ETH", "SOL", "TAO", "LINK", "AVAX", "DOT", "ATOM", "NEAR", "ARB", "OP", "INJ")
REFERENCE_SOURCES = ("coinbase", "kraken", "okx")
WILD_TARGETS = ("coingecko", "coinpaprika", "dia")

COINGECKO_IDS = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "TAO": "bittensor", "LINK": "chainlink",
                 "AVAX": "avalanche-2", "DOT": "polkadot", "ATOM": "cosmos", "NEAR": "near", "ARB": "arbitrum",
                 "OP": "optimism", "INJ": "injective-protocol"}
PAPRIKA_IDS = {"BTC": "btc-bitcoin", "ETH": "eth-ethereum", "SOL": "sol-solana", "TAO": "tao-bittensor",
               "LINK": "link-chainlink", "AVAX": "avax-avalanche", "DOT": "dot-polkadot", "ATOM": "atom-cosmos",
               "NEAR": "near-near-protocol", "ARB": "arb-arbitrum", "OP": "op-optimism", "INJ": "inj-injective-protocol"}
KRAKEN_PAIRS = {s: ("XBT" if s == "BTC" else s) + "USD" for s in SYMBOLS}

REF_TTL = 2.0  # seconds a reference/feed batch is reused
WILD_TTL = 15.0  # wild APIs: at most one batch call per 15 s each
ASOF_BEFORE_S, ASOF_AFTER_S = 120, 60  # as-of window around a seller's timestamp (aggregators average over a while)
ASOF_CHUNK_S = 1800  # minute candles are fetched in 30-minute chunks
FEED_HISTORY_S = 900  # keep 15 min of feed snapshots (gamma serves 5-minute-old prices)

Getter = Callable[[str], Any]


class LiveError(RuntimeError):
    pass


def http_json(url: str, timeout: float = 8.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "price-check/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class _Cached:
    def __init__(self, ttl: float):
        self.ttl, self.at, self.value, self.lock = ttl, 0.0, None, threading.Lock()

    def get(self, fetch: Callable[[], Any], now: float) -> Any:
        with self.lock:
            if self.value is None or now - self.at >= self.ttl:
                self.value, self.at = fetch(), now
            return self.value


class Market:
    """Real prices with caching. `get` is the HTTP JSON getter (stubbed in tests)."""

    def __init__(self, get: Getter = http_json, clock: Callable[[], float] = time.time):
        self.get, self.clock = get, clock
        self._cache: dict[str, _Cached] = {}
        self.feed_history: deque[tuple[float, dict[str, float]]] = deque()
        self._chunks: dict[tuple[str, str, int], tuple[float, list[tuple[int, float, float]]]] = {}

    def _cached(self, key: str, ttl: float, fetch: Callable[[], Any]) -> Any:
        c = self._cache.setdefault(key, _Cached(ttl))
        return c.get(fetch, self.clock())

    # --- references -----------------------------------------------------------
    def reference(self, source: str, symbol: str) -> dict:
        if source == "coinbase":
            url = f"https://api.exchange.coinbase.com/products/{symbol}-USD/ticker"
            j = self._cached(f"coinbase:{symbol}", REF_TTL, lambda: self.get(url))
            last = float(j["price"])
        elif source == "kraken":
            url = "https://api.kraken.com/0/public/Ticker?pair=" + ",".join(KRAKEN_PAIRS.values())
            j = self._cached("kraken", REF_TTL, lambda: self.get(url))
            last = _kraken_last(j, symbol)
        elif source == "okx":
            url = "https://www.okx.com/api/v5/market/tickers?instType=SPOT"
            j = self._cached("okx", REF_TTL, lambda: self.get(url))
            last = next(float(t["last"]) for t in j["data"] if t["instId"] == f"{symbol}-USDT")
        else:
            raise LiveError(f"unknown reference {source}")
        return {"exchange": source, "symbol": symbol, "last": last, "ts": int(self.clock())}

    def reference_at(self, source: str, symbol: str, ts: int) -> dict:
        """Lowest and highest trade price on one exchange around unix time `ts` (1-minute candles)."""
        now = self.clock()
        if ts > now:
            raise LiveError("timestamp is in the future")
        start, end = ts - ASOF_BEFORE_S, ts + ASOF_AFTER_S
        rows = [r for b in range(start // ASOF_CHUNK_S, end // ASOF_CHUNK_S + 1) if b * ASOF_CHUNK_S <= now
                for r in self._candles(source, symbol, b, needed_until=min(end, now - 20))]
        hit = [(lo, hi) for t, lo, hi in rows if t + 60 > start and t <= end]
        if not hit:
            raise LiveError(f"{source} has no {symbol} trades around {ts}")
        return {"exchange": source, "symbol": symbol, "low": min(lo for lo, _ in hit),
                "high": max(hi for _, hi in hit), "ts": ts, "from": start, "to": end}

    def _candles(self, source: str, symbol: str, bucket: int, needed_until: float) -> list[tuple[int, float, float]]:
        """(open time, low, high) rows of one chunk; refetched only if the cached copy is too old to cover the need."""
        key = (source, symbol, bucket)
        start, end = bucket * ASOF_CHUNK_S, (bucket + 1) * ASOF_CHUNK_S
        cached = self._chunks.get(key)
        if cached and cached[0] >= min(needed_until, end):
            return cached[1]
        now = self.clock()
        if source == "coinbase":
            j = self.get(f"https://api.exchange.coinbase.com/products/{symbol}-USD/candles?granularity=60&start={start}&end={end}")
            rows = [(int(r[0]), float(r[1]), float(r[2])) for r in j]
        elif source == "kraken":
            j = self.get(f"https://api.kraken.com/0/public/OHLC?pair={KRAKEN_PAIRS[symbol]}&interval=1&since={start - 60}")
            if j.get("error"):
                raise LiveError(f"kraken: {j['error']}")
            series = next(v for k, v in j["result"].items() if k != "last")
            rows = [(int(r[0]), float(r[3]), float(r[2])) for r in series]
        elif source == "okx":
            j = self.get(f"https://www.okx.com/api/v5/market/history-candles?instId={symbol}-USDT&bar=1m&limit=31"
                         f"&after={end * 1000 + 1}") if now - end > 3600 else \
                self.get(f"https://www.okx.com/api/v5/market/candles?instId={symbol}-USDT&bar=1m&limit=100")
            rows = [(int(r[0]) // 1000, float(r[3]), float(r[2])) for r in j["data"]]
        else:
            raise LiveError(f"unknown reference {source}")
        rows = [r for r in rows if start <= r[0] < end]
        if len(self._chunks) > 500:
            self._chunks.clear()
        self._chunks[key] = (now, rows)
        return rows

    # --- feed for the simulated sellers ----------------------------------------
    def feed(self) -> dict[str, float]:
        url = "https://api.binance.com/api/v3/ticker/price?symbols=" + urllib.request.quote(
            json.dumps([f"{s}USDT" for s in SYMBOLS], separators=(",", ":")))

        def fetch() -> dict[str, float]:
            rows = self.get(url)
            prices = {r["symbol"][:-4]: float(r["price"]) for r in rows if r["symbol"].endswith("USDT")}
            now = self.clock()
            self.feed_history.append((now, prices))
            while self.feed_history and now - self.feed_history[0][0] > FEED_HISTORY_S:
                self.feed_history.popleft()
            return prices

        return self._cached("feed", REF_TTL, fetch)

    def feed_at(self, age_s: float) -> dict[str, float]:
        """The newest feed snapshot at least `age_s` old (the oldest one we have if none is that old)."""
        self.feed()
        cutoff = self.clock() - age_s
        older = [p for t, p in self.feed_history if t <= cutoff]
        return older[-1] if older else self.feed_history[0][1]

    # --- wild targets ----------------------------------------------------------
    def wild(self, target: str, symbol: str) -> dict:
        if target == "coingecko":
            url = ("https://api.coingecko.com/api/v3/simple/price?vs_currencies=usd&include_last_updated_at=true&ids="
                   + ",".join(COINGECKO_IDS.values()))
            j = self._cached("coingecko", WILD_TTL, lambda: self.get(url))
            raw = j[COINGECKO_IDS[symbol]]
            price, ts = float(raw["usd"]), int(raw["last_updated_at"])
        elif target == "coinpaprika":
            url = f"https://api.coinpaprika.com/v1/tickers/{PAPRIKA_IDS[symbol]}"
            j = self._cached(f"coinpaprika:{symbol}", WILD_TTL, lambda: self.get(url))
            raw = {"id": j["id"], "last_updated": j["last_updated"], "quotes": {"USD": {"price": j["quotes"]["USD"]["price"]}}}
            price, ts = float(j["quotes"]["USD"]["price"]), _iso_ts(j["last_updated"])
        elif target == "dia":
            url = f"https://api.diadata.org/v1/quotation/{symbol}"
            j = self._cached(f"dia:{symbol}", WILD_TTL, lambda: self.get(url))
            raw = {k: j.get(k) for k in ("Symbol", "Price", "Time", "Source")}
            price, ts = float(j["Price"]), _iso_ts(j["Time"])
        else:
            raise LiveError(f"unknown wild target {target}")
        return {"symbol": symbol, "price": price, "ts": ts, "source_url": url, "raw": raw}


def _kraken_last(j: dict, symbol: str) -> float:
    if j.get("error"):
        raise LiveError(f"kraken: {j['error']}")
    want = KRAKEN_PAIRS[symbol]
    alt = {"XBTUSD": "XXBTZUSD", "ETHUSD": "XETHZUSD"}.get(want, want)
    res = j["result"]
    row = res.get(want) or res.get(alt)
    if row is None:
        raise LiveError(f"kraken has no {want}")
    return float(row["c"][0])


def _iso_ts(s: str) -> int:
    """ISO-8601 to unix seconds; tolerates 'Z' and nanosecond fractions (DIA)."""
    from datetime import datetime

    s = s.strip().replace("Z", "+00:00")
    s = re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], s, count=1)  # exactly 6 fraction digits
    return int(datetime.fromisoformat(s).timestamp())
