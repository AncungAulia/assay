"""Assay's paid report API: 402 without payment, one report per valid payment, nothing for a wrong one."""

import base64
import json
import secrets
import time

import pytest
from eth_account import Account
from fastapi.testclient import TestClient

from assay import report_api as api
from assay.x402 import BASE_SEPOLIA, Refused, parse_terms, pick_offer, sign_payment

PAY_TO = "0x" + "ab" * 20
CATALOG = {"generated_at": "2027-01-02T00:00:00Z", "about": "test",
           "sellers": [{"id": "shop#jp", "kind": "calendar", "usd": 0.002, "verdict": "wrong", "wrong": 3,
                        "comparable": 3, "fixed": None, "purchases": [{"at": "x", "verdict": "wrong", "said": "22 Sep missing"}]}]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(CATALOG))
    monkeypatch.setattr(api.S, "catalog", path)
    monkeypatch.setattr(api.S, "pay_to", PAY_TO)
    monkeypatch.setattr(api.S, "price", 10_000)
    monkeypatch.setattr(api.S, "chain", BASE_SEPOLIA)
    api._settled.clear()
    calls = []

    def facilitator(step, payload, requirements):
        calls.append(step)
        auth = payload["payload"]["authorization"]
        ok = auth["to"].lower() == requirements["payTo"].lower() and int(auth["value"]) >= int(requirements["amount"])
        if step == "verify":
            return {"isValid": ok, "payer": auth["from"], "invalidReason": None if ok else "wrong amount"}
        return {"success": ok, "transaction": "0x" + "cd" * 32, "payer": auth["from"]}

    monkeypatch.setattr(api, "_facilitator", facilitator)
    c = TestClient(api.app)
    c.calls = calls
    return c


def _pay(client, url="/report/shop%23jp", tamper=None):
    r = client.get(url)
    assert r.status_code == 402
    terms = parse_terms({k.lower(): v for k, v in r.headers.items()}, r.content)
    offer = pick_offer(terms, BASE_SEPOLIA)                 # the demo buyer accepts our own offer
    if tamper:
        offer = tamper(dict(offer))
    header = sign_payment(Account.create(), offer, terms, "0x" + secrets.token_hex(32), int(time.time()), BASE_SEPOLIA)
    return client.get(url, headers={"PAYMENT-SIGNATURE": header}), header


def test_sellers_list_is_free_and_priced(client):
    r = client.get("/sellers")
    assert r.status_code == 200
    d = r.json()
    assert d["price_usd"] == 0.01 and d["network"] == "eip155:84532" and d["sellers"][0]["id"] == "shop#jp"
    assert "purchases" not in d["sellers"][0]                # the detail is what is sold


def test_report_without_payment_asks_for_exactly_usdc_on_base_sepolia(client):
    r = client.get("/report/shop%23jp")
    assert r.status_code == 402
    terms = json.loads(base64.b64decode(r.headers["PAYMENT-REQUIRED"]))
    (a,) = terms["accepts"]
    assert (a["network"], a["asset"], a["amount"], a["payTo"]) == ("eip155:84532", BASE_SEPOLIA.usdc, "10000", PAY_TO)
    assert a["extra"]["name"] == "USDC"


def test_a_valid_payment_buys_the_report_once(client):
    r, header = _pay(client)
    assert r.status_code == 200 and client.calls == ["verify", "settle"]
    assert r.json()["seller"]["purchases"][0]["said"] == "22 Sep missing"
    receipt = json.loads(base64.b64decode(r.headers["PAYMENT-RESPONSE"]))
    assert receipt["success"] and receipt["transaction"].startswith("0x")
    again = client.get("/report/shop%23jp", headers={"PAYMENT-SIGNATURE": header})
    assert again.status_code == 402 and "already used" in again.json()["error"]


def test_a_payment_for_less_or_to_someone_else_gets_nothing(client):
    r, _ = _pay(client, tamper=lambda o: {**o, "amount": "1"})
    assert r.status_code == 402 and "does not match" in r.json()["error"] and client.calls == []
    r, _ = _pay(client, tamper=lambda o: {**o, "payTo": "0x" + "11" * 20})
    assert r.status_code == 402 and client.calls == []


def test_a_payment_the_facilitator_rejects_gets_nothing_and_can_be_retried(client, monkeypatch):
    monkeypatch.setattr(api, "_facilitator", lambda step, p, req: {"isValid": False, "invalidReason": "insufficient_funds"})
    r, header = _pay(client)
    assert r.status_code == 402 and "insufficient_funds" in r.json()["error"]
    assert not api._settled                                   # nothing was taken, the nonce is free again


def test_unknown_seller_is_404(client):
    assert client.get("/report/nobody").status_code == 404


def test_the_buyer_refuses_mainnet_or_an_unexpected_address():
    mainnet = {"x402Version": 2, "accepts": [{"scheme": "exact", "network": "eip155:8453", "asset": BASE_SEPOLIA.usdc,
                                              "amount": "10000", "payTo": PAY_TO, "extra": {"name": "USDC", "version": "2"}}]}
    with pytest.raises(Refused):
        pick_offer(mainnet, BASE_SEPOLIA)
