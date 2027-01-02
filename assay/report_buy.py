"""Buy one Assay seller report with testnet USDC on Base Sepolia (the demo buyer).

    python -m assay.report_buy http://HOST:PORT/report/SELLER_ID --pay-to 0x... --key-file ~/.assay/sepolia-buyer.key

It pays only if the server asks for exactly USDC on Base Sepolia, to the address given with --pay-to,
for at most --max-usd (default 0.05). Base Sepolia only: this never signs anything on mainnet.
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import time
import urllib.error
import urllib.request

from .x402 import BASE_SEPOLIA, Refused, _b64, load_account, parse_terms, pick_offer, sign_payment, usd_to_units


def _get(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "assay-report-buyer/1.0",
                                               **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(2_000_000)


def buy_report(url: str, account, pay_to: str, max_usd: str = "0.05") -> dict:
    status, headers, body = _get(url)
    if status == 200:
        return {"free": True, "body": json.loads(body)}
    terms = parse_terms(headers, body) if status == 402 else None
    if terms is None:
        raise Refused(f"no payment terms (HTTP {status})")
    offer = pick_offer(terms, BASE_SEPOLIA)
    if offer["payTo"].lower() != pay_to.lower():
        raise Refused(f"server wants payment to {offer['payTo']}, expected {pay_to}")
    if int(offer["amount"]) > usd_to_units(max_usd):
        raise Refused(f"server asks ${int(offer['amount']) / 1e6}, more than ${max_usd}")
    header = sign_payment(account, offer, terms, "0x" + secrets.token_hex(32), int(time.time()), BASE_SEPOLIA)
    status, headers, body = _get(url, {"PAYMENT-SIGNATURE": header})
    receipt = json.loads(_b64(headers.get("payment-response", "")) or b"{}")
    if status != 200:
        raise Refused(f"not delivered (HTTP {status}): {body[:300]!r}")
    return {"receipt": receipt, "body": json.loads(body)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("--pay-to", required=True, help="the address the report is expected to be paid to")
    ap.add_argument("--key-file", required=True, help="buyer key file (testnet wallet), readable by its owner only")
    ap.add_argument("--max-usd", default="0.05")
    a = ap.parse_args(argv)
    try:
        out = buy_report(a.url, load_account(a.key_file), a.pay_to, a.max_usd)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    r = out.get("receipt") or {}
    print(f"paid: tx {r.get('transaction')} on {r.get('network')}" if r else "free answer")
    print(json.dumps(out["body"], indent=1)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
