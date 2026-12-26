"""assay.live parsing, caching and feed history, with a stubbed HTTP getter (no network)."""
import pytest

from assay import live


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def stub(responses):
    calls = []

    def get(url):
        calls.append(url)
        for key, value in responses.items():
            if key in url:
                return value(url) if callable(value) else value
        raise AssertionError(f"unexpected url {url}")

    get.calls = calls
    return get


BINANCE = [{"symbol": f"{s}USDT", "price": str(100.0 + i)} for i, s in enumerate(live.SYMBOLS)]


def test_references_parse_each_exchange():
    get = stub({
        "coinbase": {"price": "46819.59"},
        "kraken": {"error": [], "result": {"XXBTZUSD": {"c": ["46817.1", "0.1"]}, "TAOUSD": {"c": ["172.4", "1"]}}},
        "okx": {"data": [{"instId": "BTC-USDT", "last": "46848.1"}, {"instId": "TAO-USDT", "last": "172.5"}]},
    })
    m = live.Market(get, Clock())
    assert m.reference("coinbase", "BTC")["last"] == 46819.59
    assert m.reference("kraken", "BTC")["last"] == 46817.1
    assert m.reference("kraken", "TAO")["last"] == 172.4
    assert m.reference("okx", "TAO") == {"exchange": "okx", "symbol": "TAO", "last": 172.5, "ts": 1_000_000}


def test_batched_sources_are_cached_within_ttl():
    clock = Clock()
    get = stub({"okx": {"data": [{"instId": f"{s}-USDT", "last": "1"} for s in live.SYMBOLS]}})
    m = live.Market(get, clock)
    for s in live.SYMBOLS:
        m.reference("okx", s)
    assert len(get.calls) == 1  # one batch call serves all 12 symbols
    clock.t += live.REF_TTL
    m.reference("okx", "BTC")
    assert len(get.calls) == 2


def test_wild_targets_keep_source_url_timestamp_and_raw_answer():
    get = stub({
        "coingecko": {cid: {"usd": 10.0, "last_updated_at": 999_990} for cid in live.COINGECKO_IDS.values()},
        "coinpaprika": {"id": "tao-bittensor", "last_updated": "2026-12-20T19:33:05Z", "quotes": {"USD": {"price": 172.1}}},
        "diadata": {"Symbol": "TAO", "Price": 172.3, "Time": "2026-12-20T19:33:05.123456789Z", "Source": "diadata.org"},
    })
    m = live.Market(get, Clock())
    cg = m.wild("coingecko", "TAO")
    assert (cg["price"], cg["ts"]) == (10.0, 999_990) and "coingecko" in cg["source_url"] and cg["raw"]["usd"] == 10.0
    pp = m.wild("coinpaprika", "TAO")
    assert pp["price"] == 172.1 and pp["ts"] == live._iso_ts("2026-12-20T19:33:05Z")
    dia = m.wild("dia", "TAO")
    assert dia["price"] == 172.3 and dia["raw"]["Symbol"] == "TAO"
    m.wild("coingecko", "BTC")
    assert sum("coingecko" in u for u in get.calls) == 1  # one batch per WILD_TTL


def test_feed_history_serves_old_prices_for_gamma():
    clock = Clock()
    prices = iter([100.0, 101.0, 102.0, 103.0])

    def binance(url):
        p = next(prices)
        return [{"symbol": f"{s}USDT", "price": str(p)} for s in live.SYMBOLS]

    m = live.Market(stub({"binance": binance}), clock)
    assert m.feed()["BTC"] == 100.0          # t = 0
    clock.t += 200; m.feed()                  # t = 200 -> 101
    clock.t += 200; m.feed()                  # t = 400 -> 102
    assert m.feed_at(300)["BTC"] == 100.0     # newest snapshot at least 300 s old
    assert m.feed_at(150)["BTC"] == 101.0
    assert m.feed_at(10_000)["BTC"] == 100.0  # nothing that old: oldest we have


def test_kraken_errors_surface():
    m = live.Market(stub({"kraken": {"error": ["EGeneral:Too many requests"], "result": {}}}), Clock())
    with pytest.raises(live.LiveError):
        m.reference("kraken", "BTC")


def test_reference_at_reads_the_range_around_a_past_minute():
    t0 = 1_000_000 - 1_000_000 % 1800  # chunk start
    ts = t0 + 600
    mins = [t0 + 60 * i for i in range(30)]
    low = {m: 100.0 + i for i, m in enumerate(mins)}
    get = stub({
        "coinbase": [[m, low[m], low[m] + 0.5, 0, 0, 1] for m in reversed(mins)],                       # time, low, high
        "kraken": {"error": [], "result": {"XXBTZUSD": [[m, "0", str(low[m] + 0.5), str(low[m]), "0"] for m in mins], "last": 1}},
        "okx": {"data": [[str(m * 1000), "0", str(low[m] + 0.5), str(low[m]), "0"] for m in reversed(mins)]},
    })
    m = live.Market(get, Clock(t0 + 1700.0))
    for src in live.REFERENCE_SOURCES:
        r = m.reference_at(src, "BTC", ts)
        assert (r["low"], r["high"]) == (108.0, 111.5), src  # minutes 8..11: two before, its own, one after
    m.reference_at("kraken", "BTC", ts + 60)
    assert sum("kraken" in u for u in get.calls) == 1  # same chunk, still fresh enough
    with pytest.raises(live.LiveError):
        m.reference_at("okx", "BTC", t0 + 9999)
