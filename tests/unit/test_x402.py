"""The paying client against a fake seller on localhost that checks payments like a real facilitator."""
import base64
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytest.importorskip("eth_account")
pytest.importorskip("fcntl")
from eth_account import Account  # noqa: E402
from eth_account.messages import encode_typed_data  # noqa: E402

from assay import x402  # noqa: E402
from assay.x402 import Caps, Ledger, Refused, buy  # noqa: E402

PAY_TO = "0x3dA40A9aD36640a2C0F533BAC368490095574664"
OTHER = "0x318d34fa0bd69eff17fac648d2df8cf7a88b3dbe"
CAPS = Caps(call=10_000, day=5_000, total=8_000)


def offer(**k):
    return {"scheme": "exact", "network": "eip155:8453", "amount": "1000", "asset": x402.USDC, "payTo": PAY_TO,
            "maxTimeoutSeconds": 300, "extra": {"name": "USD Coin", "version": "2"}, **k}


class FakeSeller:
    def __init__(self):
        self.offers, self.mode, self.version = [offer()], "ok", 2
        self.paid, self.used, self.asked = [], set(), 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body, **headers):
                raw = json.dumps(body).encode()
                self.send_response(code)
                for k, v in headers.items():
                    self.send_header(k.replace("_", "-"), v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                sig = self.headers.get("PAYMENT-SIGNATURE")
                terms = {"x402Version": outer.version, "resource": {"url": "x"}, "accepts": outer.offers}
                if not sig:
                    outer.asked += 1
                    if outer.mode == "free":
                        return self.reply(200, {"price": 1})
                    if outer.mode == "redirect":
                        return self.reply(302, {}, Location="https://example.com/")
                    return self.reply(402, {}, PAYMENT_REQUIRED=base64.b64encode(json.dumps(terms).encode()).decode())
                outer.paid.append(outer.verify(json.loads(base64.b64decode(sig))))
                if outer.mode == "slam":
                    self.connection.close()
                    return
                if outer.mode == "greedy":
                    return self.reply(402, {}, PAYMENT_REQUIRED=base64.b64encode(json.dumps(terms).encode()).decode())
                receipt = base64.b64encode(json.dumps({"success": True, "transaction": "0xabc"}).encode()).decode()
                self.reply(200, {"price": 104.2}, PAYMENT_RESPONSE=receipt)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.entry = {"id": "fake", "kind": "crypto", "method": "GET", "usd": 0.001, "pay_to": PAY_TO,
                      "url": f"http://127.0.0.1:{self.server.server_port}/price"}

    def verify(self, p):
        a = p["payload"]["authorization"]
        msg = {**a, "value": int(a["value"]), "validAfter": int(a["validAfter"]), "validBefore": int(a["validBefore"]),
               "nonce": bytes.fromhex(a["nonce"][2:])}
        signer = Account.recover_message(encode_typed_data(x402.DOMAIN, x402.AUTH_TYPE, msg), signature=p["payload"]["signature"])
        assert signer == a["from"] and p["x402Version"] == 2 and p["accepted"] == self.offers[0]
        assert a["nonce"] not in self.used and time.time() < int(a["validBefore"]) <= time.time() + 301
        self.used.add(a["nonce"])
        return a["to"], int(a["value"])


@pytest.fixture
def seller():
    s = FakeSeller()
    yield s
    s.server.shutdown()


@pytest.fixture
def acct():
    return Account.create()


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "ledger.jsonl")


def test_buys_one_answer_and_records_it(seller, acct, ledger):
    r = buy(seller.entry, acct, CAPS, ledger)
    assert (r["outcome"], r["tx"], json.loads(r["answer"])["price"], r["usd"]) == ("delivered", "0xabc", 104.2, 0.001)
    assert seller.paid == [(PAY_TO, 1000)] and ledger.spent() == (1000, 1000)


@pytest.mark.parametrize("change", [
    {"payTo": OTHER}, {"amount": "1001"}, {"amount": "-5"}, {"amount": "0"}, {"amount": "1e3"}, {"amount": None},
    {"asset": OTHER}, {"network": "eip155:1"}, {"scheme": "upto"}, {"payTo": "0x12"}, {"extra": {}},
    {"extra": {"name": "USD Coin", "version": "2", "assetTransferMethod": "permit2"}},
    {"extra": {"name": "USD Coin", "version": "2", "verifyingContract": OTHER}},
])
def test_unexpected_terms_are_never_signed(seller, acct, ledger, change):
    seller.offers = [offer(**change)]
    with pytest.raises(Refused):
        buy(seller.entry, acct, CAPS, ledger)
    assert seller.paid == [] and ledger.spent() == (0, 0)


def test_caps_stop_spending(seller, acct, ledger):
    for _ in range(5):
        buy(seller.entry, acct, CAPS, ledger)
    with pytest.raises(Refused, match="daily cap"):
        buy(seller.entry, acct, CAPS, ledger)
    text = ledger.path.read_text().replace(x402._day(), "2026-01-01")  # the next day: only the total cap counts
    ledger.path.write_text(text)
    for _ in range(3):
        buy(seller.entry, acct, CAPS, ledger)
    with pytest.raises(Refused, match="total cap"):
        buy(seller.entry, acct, CAPS, ledger)
    assert len(seller.paid) == 8
    with pytest.raises(Refused, match="per-call"):
        buy(seller.entry, acct, Caps(call=999, day=10**9, total=10**9), ledger)


def test_paying_is_off_by_default(seller, acct, ledger, monkeypatch):
    for k in [k for k in os.environ if k.startswith("X402_")]:
        monkeypatch.delenv(k)
    with pytest.raises(Refused, match="daily cap"):
        buy(seller.entry, acct, Caps.from_env(), ledger)
    assert seller.paid == []


def test_parallel_buyers_cannot_pass_the_cap(seller, acct, ledger):
    done = []

    def run():
        try:
            done.append(buy(seller.entry, acct, CAPS, Ledger(ledger.path))["outcome"])
        except Refused:
            done.append("refused")

    ts = [threading.Thread(target=run) for _ in range(12)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert done.count("delivered") == 5 and len(seller.paid) == 5


@pytest.mark.parametrize("mode,outcome", [("slam", "unknown"), ("greedy", "not delivered")])
def test_a_signed_payment_counts_even_if_nothing_comes_back_and_is_not_retried(seller, acct, ledger, mode, outcome):
    seller.mode = mode
    assert buy(seller.entry, acct, CAPS, ledger)["outcome"] == outcome
    assert len(seller.paid) == 1 and ledger.spent() == (1000, 1000)


def test_free_answers_and_redirects_cost_nothing(seller, acct, ledger):
    seller.mode = "free"
    assert buy(seller.entry, acct, CAPS, ledger)["outcome"] == "free"
    seller.mode = "redirect"
    with pytest.raises(Refused):
        buy(seller.entry, acct, CAPS, ledger)
    assert seller.paid == [] and ledger.spent() == (0, 0)


def test_damaged_ledger_stops_spending(seller, acct, ledger):
    buy(seller.entry, acct, CAPS, ledger)
    with ledger.path.open("a") as f:
        f.write('{"type": "reser\n')
    with pytest.raises(Refused, match="damaged"):
        buy(seller.entry, acct, CAPS, ledger)
    assert len(seller.paid) == 1


def test_wallet_file_is_private_and_never_overwritten(tmp_path, monkeypatch):
    p = tmp_path / "k" / "wallet.key"
    addr = x402.create_wallet(p)
    assert p.stat().st_mode & 0o777 == 0o600 and x402.load_account(p).address == addr
    with pytest.raises(FileExistsError):
        x402.create_wallet(p)
    p.chmod(0o644)
    with pytest.raises(Refused):
        x402.load_account(p)


def test_ecb_days_are_not_mixed_up():
    xml = """<?xml version="1.0"?><g:Envelope xmlns:g="http://www.gesmes.org/xml/2002-08-01" xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
<Cube><Cube time="2026-12-17"><Cube currency="USD" rate="1.10"/><Cube currency="JPY" rate="170"/></Cube>
<Cube time="2026-12-18"><Cube currency="USD" rate="1.20"/></Cube></Cube></g:Envelope>"""
    assert x402.parse_ecb(xml) == {"2026-12-18": {"USD": 1.20}, "2026-12-17": {"USD": 1.10, "JPY": 170.0}}
    assert list(x402.parse_ecb(xml)) == ["2026-12-18", "2026-12-17"]
