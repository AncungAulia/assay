"""Deterministic fake market used on localnet.

Every price is a pure function of (symbol, time), so the validator can recompute
ground truth exactly while sellers and reference exchanges serve slightly
different views of the same market.
"""

from __future__ import annotations

import hashlib
import math

BASE_PRICES = {
    "BTC": 90_000.0, "ETH": 3_200.0, "SOL": 180.0, "TAO": 450.0,
    "LINK": 22.0, "AVAX": 38.0, "DOT": 7.5, "ATOM": 9.0,
    "NEAR": 5.5, "ARB": 0.85, "OP": 1.9, "INJ": 24.0,
}
SYMBOLS = tuple(BASE_PRICES)


def _unit(*parts: object) -> float:
    """Stable pseudo-random number in [-1, 1) from the given parts."""
    digest = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**63 - 1.0


def true_price(symbol: str, t: float) -> float:
    """The market's 'real' price at unix time t (slow drift plus a faster wiggle)."""
    base = BASE_PRICES[symbol]
    p1 = _unit("phase1", symbol) * math.pi
    p2 = _unit("phase2", symbol) * math.pi
    return base * (1 + 0.02 * math.sin(t / 600 + p1) + 0.004 * math.sin(t / 37 + p2))


def exchange_quote(exchange: str, symbol: str, t: float) -> float:
    """What one reference exchange reports: the true price within +-0.08%."""
    return true_price(symbol, t) * (1 + 0.0008 * _unit(exchange, symbol, int(t)))
