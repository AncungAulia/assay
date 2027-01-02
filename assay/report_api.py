"""Assay's own paid API: the audit report for each data seller, sold over x402.

    REPORT_CATALOG=catalog.json REPORT_PAY_TO=0x... uvicorn assay.report_api:app --port 8402

    GET /sellers             free: every audited seller, with counts and the price of its full report
    GET /report/{seller_id}  paid: every answer we bought from that seller, how it was judged, the
                             official value, the payment on chain and the hash of the answer

The demo runs on Base Sepolia (testnet USDC): moving to Base mainnet is the REPORT_CHAIN setting.
The server holds no private key. It only names the address to pay; the x402 facilitator checks the
buyer's signed USDC authorization and submits it, and the report is sent only once that succeeded.
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .x402 import BASE, BASE_SEPOLIA, Chain, usd_to_units

CHAINS = {"base": BASE, "base-sepolia": BASE_SEPOLIA}
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")


class Settings:
    def __init__(self) -> None:
        self.catalog = Path(os.environ.get("REPORT_CATALOG", "catalog.json"))
        self.pay_to = os.environ.get("REPORT_PAY_TO", "")
        self.price = usd_to_units(os.environ.get("REPORT_PRICE_USD", "0.01"))
        self.chain: Chain = CHAINS[os.environ.get("REPORT_CHAIN", "base-sepolia")]
        self.facilitator = os.environ.get("REPORT_FACILITATOR", "https://x402.org/facilitator").rstrip("/")
        self.public_url = os.environ.get("REPORT_PUBLIC_URL", "").rstrip("/")


S = Settings()
app = FastAPI(title="Assay seller reports", docs_url=None, redoc_url=None)
_settled: set[str] = set()  # nonces already paid for, so one payment buys one report even before it is on chain
_lock = threading.Lock()


def _catalog() -> dict[str, Any]:
    try:
        return json.loads(S.catalog.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(503, "the report catalog is not available") from None


def _seller(seller_id: str) -> dict:
    for s in _catalog().get("sellers", []):
        if s["id"] == seller_id:
            return s
    raise HTTPException(404, f"no report for {seller_id!r}; GET /sellers lists them")


def offer(resource: str) -> dict:
    """The one way to pay: this exact amount of USDC, to this address, on this chain."""
    if not ADDRESS.fullmatch(S.pay_to):
        raise HTTPException(503, "REPORT_PAY_TO is not set")
    return {"scheme": "exact", "network": S.chain.network, "asset": S.chain.usdc, "amount": str(S.price),
            "payTo": S.pay_to, "maxTimeoutSeconds": 120,
            "extra": {"name": S.chain.token_name, "version": "2", "assetTransferMethod": "eip3009"}}


def terms(resource: str, error: str | None = None) -> dict:
    t: dict[str, Any] = {"x402Version": 2, "accepts": [offer(resource)],
                         "resource": {"url": resource, "description": "Assay audit report for one data seller",
                                      "mimeType": "application/json"}}
    if error:
        t["error"] = error
    return t


def _payment_required(resource: str, error: str | None = None) -> JSONResponse:
    t = terms(resource, error)
    return JSONResponse(t, status_code=402,
                        headers={"PAYMENT-REQUIRED": base64.b64encode(json.dumps(t).encode()).decode()})


def _decode(header: str) -> dict | None:
    try:
        p = json.loads(base64.b64decode(header + "=" * (-len(header) % 4)))
    except ValueError:
        return None
    return p if isinstance(p, dict) else None


def _matches(accepted: Any, want: dict) -> bool:
    """The buyer must have signed for exactly our offer, not a cheaper or different one."""
    if not isinstance(accepted, dict):
        return False
    keys = ("scheme", "network", "amount")
    return (all(str(accepted.get(k)) == str(want[k]) for k in keys)
            and str(accepted.get("asset", "")).lower() == want["asset"].lower()
            and str(accepted.get("payTo", "")).lower() == want["payTo"].lower())


def _facilitator(step: str, payload: dict, requirements: dict) -> dict:
    r = httpx.post(f"{S.facilitator}/{step}", timeout=60,
                   json={"x402Version": 2, "paymentPayload": payload, "paymentRequirements": requirements})
    try:
        return r.json()
    except ValueError:
        return {"error": f"facilitator answered HTTP {r.status_code}"}


@app.get("/health")
def health():
    return {"ok": True, "chain": S.chain.network, "price_usd": S.price / 1e6, "pay_to": S.pay_to}


@app.get("/sellers")
def sellers():
    cat = _catalog()
    return {"generated_at": cat.get("generated_at"), "price_usd": S.price / 1e6, "network": S.chain.network,
            "about": cat.get("about"),
            "sellers": [{k: s.get(k) for k in ("id", "kind", "verdict", "wrong", "comparable", "fixed", "usd")}
                        | {"report": f"{S.public_url}/report/{s['id']}"} for s in cat.get("sellers", [])]}


@app.get("/report/{seller_id}")
def report(seller_id: str, request: Request):
    seller = _seller(seller_id)
    resource = f"{S.public_url or str(request.base_url).rstrip('/')}/report/{seller_id}"
    header = request.headers.get("payment-signature")
    if not header:
        return _payment_required(resource)
    payload = _decode(header)
    want = offer(resource)
    if payload is None or payload.get("x402Version") != 2 or not _matches(payload.get("accepted"), want):
        return _payment_required(resource, "the payment does not match the offer")
    nonce = str(((payload.get("payload") or {}).get("authorization") or {}).get("nonce", ""))
    with _lock:
        if not nonce or nonce in _settled:
            return _payment_required(resource, "this payment was already used")
        _settled.add(nonce)
    try:
        check = _facilitator("verify", payload, want)
        if not check.get("isValid"):
            raise ValueError(check.get("invalidReason") or check.get("error") or "payment not valid")
        done = _facilitator("settle", payload, want)
        if not done.get("success"):
            raise ValueError(done.get("errorReason") or done.get("error") or "payment not settled")
    except (ValueError, httpx.HTTPError) as exc:
        with _lock:
            _settled.discard(nonce)  # nothing was taken, so the same authorization may be tried again
        return _payment_required(resource, str(exc))
    receipt = {"success": True, "transaction": done.get("transaction"), "network": S.chain.network,
               "payer": done.get("payer") or check.get("payer")}
    body = {"seller": seller, "paid": receipt | {"explorer": f"{S.chain.explorer}/tx/{done.get('transaction')}"},
            "about": _catalog().get("about")}
    return JSONResponse(body, headers={"PAYMENT-RESPONSE": base64.b64encode(json.dumps(receipt).encode()).decode()})
