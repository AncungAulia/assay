"""Buy answers from x402 sellers with USDC on Base, under hard spending limits.

    python -m assay.x402 pass                       # dry run: asks every seller, checks terms, pays nobody
    python -m assay.x402 pass --pay --limit 3       # really pays; also needs a key file and caps
    python -m assay.x402 status                     # spent so far, caps, wallet address and balance

Settings (environment). Paying is OFF unless all of them are set:

    X402_KEY_FILE       file with the wallet's private key, readable by its owner only
    X402_MAX_DAY_USD    most that may be spent per UTC day    (default 0 = off)
    X402_MAX_TOTAL_USD  most that may ever be spent           (default 0 = off)
    X402_MAX_CALL_USD   most for one answer                   (default 0.01)
    X402_LEDGER         spending ledger                       (default .state/x402/ledger.jsonl)

What a seller cannot do: choose the token or network (both are fixed here), charge
more than its listed price, send the money to an address other than the listed
one, or make us sign twice for one purchase. A payment is written to the ledger
BEFORE it is signed and is counted as spent whatever happens next, so a crash or a
timeout can only make us spend less than the cap, never more.

x402 "exact" on Base: we sign an EIP-3009 transfer authorization for the exact
amount, valid for at most 5 minutes; the seller's facilitator submits it and pays gas.
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
import secrets
import stat
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("assay.x402")

NETWORK, CHAIN_ID = "eip155:8453", 8453
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
DOMAIN = {"name": "USD Coin", "version": "2", "chainId": CHAIN_ID, "verifyingContract": USDC}
AUTH_TYPE = {"TransferWithAuthorization": [
    {"name": "from", "type": "address"}, {"name": "to", "type": "address"}, {"name": "value", "type": "uint256"},
    {"name": "validAfter", "type": "uint256"}, {"name": "validBefore", "type": "uint256"}, {"name": "nonce", "type": "bytes32"}]}
MAX_VALID_S = 300
MAX_BODY = 500_000
RPC = "https://mainnet.base.org"


@dataclass(frozen=True)
class Chain:
    """Where USDC is paid. Base mainnet for buying from real sellers; Base Sepolia (testnet) for selling
    Assay's own reports in the demo (assay/report_api.py)."""

    network: str
    chain_id: int
    usdc: str
    token_name: str  # the EIP-712 domain name of the USDC contract on that chain
    rpc: str
    explorer: str

    @property
    def domain(self) -> dict:
        return {"name": self.token_name, "version": "2", "chainId": self.chain_id, "verifyingContract": self.usdc}


BASE = Chain(NETWORK, CHAIN_ID, USDC, "USD Coin", RPC, "https://basescan.org")
BASE_SEPOLIA = Chain("eip155:84532", 84532, "0x036CbD53842c5426634e7929541eC2318f3dCF7e", "USDC",
                     "https://sepolia.base.org", "https://sepolia.basescan.org")
ROOT = Path(__file__).resolve().parents[1]


class Refused(RuntimeError):
    """We decided not to pay. Nothing was signed."""


def usd_to_units(usd: str | float) -> int:
    from decimal import Decimal

    d = Decimal(str(usd))
    if not d.is_finite() or d < 0:
        raise ValueError(f"not an amount: {usd}")
    return int(d * 1_000_000)


# --- limits -------------------------------------------------------------------
@dataclass(frozen=True)
class Caps:
    """Limits in USDC units (1 USD = 1,000,000)."""

    call: int = 10_000
    day: int = 0
    total: int = 0

    @classmethod
    def from_env(cls) -> "Caps":
        e = os.environ
        return cls(usd_to_units(e.get("X402_MAX_CALL_USD", "0.01")), usd_to_units(e.get("X402_MAX_DAY_USD", "0")),
                   usd_to_units(e.get("X402_MAX_TOTAL_USD", "0")))


class Ledger:
    """Append-only spending record. A line it cannot read stops all spending."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @contextmanager
    def _locked(self):
        import fcntl

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)  # released on close
            yield f

    @staticmethod
    def _sums(f, day: str) -> tuple[int, int]:
        f.seek(0)
        today = total = 0
        for n, line in enumerate(f, 1):
            try:
                r = json.loads(line)
                if r["type"] != "reserve":
                    continue
                units = r["units"]
                if type(units) is not int or units < 0:
                    raise ValueError
                total += units
                today += units if r["day"] == day else 0
            except (ValueError, KeyError, TypeError) as exc:
                raise Refused(f"spending ledger is damaged at line {n}; not paying") from exc
        return today, total

    def spent(self) -> tuple[int, int]:
        if not self.path.exists():
            return 0, 0
        with self._locked() as f:
            return self._sums(f, _day())

    def reserve(self, units: int, seller: str, nonce: str, caps: Caps) -> None:
        """Count `units` as spent, or refuse. Safe across processes."""
        if type(units) is not int or units <= 0:
            raise Refused(f"bad amount {units!r}")
        if units > caps.call:
            raise Refused(f"${units / 1e6} is over the per-call cap ${caps.call / 1e6}")
        with self._locked() as f:
            today, total = self._sums(f, _day())
            if today + units > caps.day:
                raise Refused(f"daily cap ${caps.day / 1e6} reached (${today / 1e6} spent today)")
            if total + units > caps.total:
                raise Refused(f"total cap ${caps.total / 1e6} reached (${total / 1e6} spent)")
            self._append(f, {"type": "reserve", "day": _day(), "at": _now(), "units": units, "seller": seller, "nonce": nonce})

    def note(self, nonce: str, **outcome: Any) -> None:
        with self._locked() as f:
            self._append(f, {"type": "outcome", "at": _now(), "nonce": nonce, **outcome})

    @staticmethod
    def _append(f, record: dict) -> None:
        f.write(json.dumps(record) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# --- wallet -------------------------------------------------------------------
def load_account(path: str | Path):
    from eth_account import Account

    p = Path(path)
    if stat.S_IMODE(p.stat().st_mode) & 0o077:
        raise Refused(f"{p} is readable by others; run: chmod 600 {p}")
    return Account.from_key(p.read_text().strip())


def create_wallet(path: str | Path) -> str:
    """Create a key file (never overwrites one) and return only the address."""
    from eth_account import Account

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    acct = Account.create()
    with os.fdopen(fd, "w") as f:
        f.write("0x" + acct.key.hex().removeprefix("0x") + "\n")
    return acct.address


def usdc_balance(address: str) -> int:
    data = "0x70a08231" + address.lower().removeprefix("0x").rjust(64, "0")
    body = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": USDC, "data": data}, "latest"]}
    req = urllib.request.Request(RPC, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": "price-check/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return int(json.load(r)["result"], 16)


# --- protocol -----------------------------------------------------------------
def parse_terms(headers: dict[str, str], body: bytes) -> dict | None:
    """The seller's payment terms, from the v2 header or the body."""
    raw = headers.get("payment-required")
    for text in ([_b64(raw)] if raw else []) + [body]:
        try:
            t = json.loads(text)
        except (ValueError, TypeError):
            continue
        if isinstance(t, dict) and isinstance(t.get("accepts"), list):
            return t
    return None


def pick_offer(terms: dict, chain: Chain = BASE) -> dict:
    """The plain 'exact amount of USDC on Base' offer, or Refused. Anything unusual is not an offer to us."""
    if terms.get("x402Version") != 2:
        raise Refused(f"x402 version {terms.get('x402Version')!r} not supported")
    for a in terms["accepts"]:
        if not isinstance(a, dict):
            continue
        extra = a.get("extra") if isinstance(a.get("extra"), dict) else {}
        if (a.get("scheme") == "exact" and a.get("network") == chain.network and str(a.get("asset", "")).lower() == chain.usdc.lower()
                and extra.get("assetTransferMethod", "eip3009") == "eip3009" and "verifyingContract" not in extra
                and extra.get("name") == chain.token_name and str(extra.get("version")) == "2"
                and re.fullmatch(r"0x[0-9a-fA-F]{40}", str(a.get("payTo", "")))
                and re.fullmatch(r"[1-9][0-9]{0,17}", str(a.get("amount", "")))):
            return a
    raise Refused("no plain USDC-on-Base offer")


def _b64(s: str) -> bytes:
    try:
        return base64.b64decode(s + "=" * (-len(s) % 4))
    except ValueError:
        return b""


def sign_payment(account, offer: dict, terms: dict, nonce: str, now: int, chain: Chain = BASE) -> str:
    """Header value that authorizes exactly this transfer and nothing else."""
    from eth_utils import to_checksum_address

    timeout = offer.get("maxTimeoutSeconds")
    timeout = timeout if type(timeout) is int and timeout > 0 else 60
    auth = {"from": account.address, "to": to_checksum_address(offer["payTo"]), "value": str(int(offer["amount"])),
            "validAfter": "0", "validBefore": str(now + min(timeout, MAX_VALID_S)), "nonce": nonce}
    signed = account.sign_typed_data(chain.domain, AUTH_TYPE, {
        **auth, "value": int(auth["value"]), "validAfter": 0, "validBefore": int(auth["validBefore"]), "nonce": bytes.fromhex(nonce[2:])})
    payload = {"x402Version": 2, "payload": {"authorization": auth, "signature": "0x" + signed.signature.hex().removeprefix("0x")},
               "accepted": offer}
    for k in ("resource", "extensions"):
        if terms.get(k):
            payload[k] = terms[k]
    return base64.b64encode(json.dumps(payload).encode()).decode()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _http(seller: dict, extra: dict[str, str] | None = None, timeout: float = 40) -> tuple[int, dict[str, str], bytes]:
    if not re.match(r"https://|http://127\.0\.0\.1:", seller["url"]):
        raise Refused("seller url is not https")
    body = json.dumps(seller["body"]).encode() if seller.get("body") else None
    req = urllib.request.Request(seller["url"], data=body, method=seller["method"], headers={
        "User-Agent": "price-check/1.0", "Accept": "application/json", "Content-Type": "application/json", **(extra or {})})
    try:
        with _opener.open(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(MAX_BODY)
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(MAX_BODY)


def quote(seller: dict) -> tuple[dict, dict] | tuple[None, bytes]:
    """(terms, offer) after checking it against our list, or (None, answer) if the seller answers for free."""
    status, headers, body = _http(seller)
    if status == 200:
        return None, body
    terms = parse_terms(headers, body) if status == 402 else None
    if terms is None:
        raise Refused(f"no payment terms (HTTP {status})")
    offer = pick_offer(terms)
    if offer["payTo"].lower() != str(seller.get("pay_to")).lower():
        raise Refused(f"seller now wants payment to {offer['payTo']}, listed is {seller.get('pay_to')}")
    if int(offer["amount"]) > usd_to_units(seller["usd"]):
        raise Refused(f"seller now charges ${int(offer['amount']) / 1e6}, listed is ${seller['usd']}")
    return terms, offer


def buy(seller: dict, account, caps: Caps, ledger: Ledger) -> dict:
    """One purchase: ask, check, reserve, sign, send once. Never retries after signing."""
    rec: dict[str, Any] = {"seller": seller["id"], "kind": seller.get("kind"), "url": seller["url"], "method": seller["method"],
                           "request_body": seller.get("body"), "asked_at": time.time()}
    terms, offer = quote(seller)
    if terms is None:
        return {**rec, "outcome": "free", "status": 200, "answered_at": time.time(), "answer": offer.decode("utf-8", "replace")}
    nonce, units = "0x" + secrets.token_hex(32), int(offer["amount"])
    ledger.reserve(units, seller["id"], nonce, caps)
    header = sign_payment(account, offer, terms, nonce, int(time.time()))
    rec.update(usd=units / 1e6, pay_to=offer["payTo"], nonce=nonce, paid_at=time.time())
    try:
        status, headers, body = _http(seller, {"PAYMENT-SIGNATURE": header}, timeout=90)
    except (OSError, ValueError) as exc:
        ledger.note(nonce, outcome="unknown", error=type(exc).__name__)
        return {**rec, "outcome": "unknown", "error": type(exc).__name__}
    receipt = {}
    try:
        receipt = json.loads(_b64(headers.get("payment-response") or headers.get("x-payment-response") or "")) or {}
    except ValueError:
        pass
    outcome = "delivered" if status == 200 else "not delivered"
    ledger.note(nonce, outcome=outcome, status=status, tx=receipt.get("transaction"))
    return {**rec, "outcome": outcome, "status": status, "answered_at": time.time(), "tx": receipt.get("transaction"),
            "settled": receipt.get("success"), "answer": body.decode("utf-8", "replace")}


# --- command line ---------------------------------------------------------------
def _references(market, symbols=("BTC", "ETH", "SOL", "LINK", "INJ", "ATOM")) -> dict:
    from .live import REFERENCE_SOURCES

    out: dict[str, dict] = {s: {} for s in symbols}
    t0 = time.time()
    for src in REFERENCE_SOURCES:
        for s in symbols:
            try:
                out[s][src] = market.reference(src, s)["last"]
            except Exception as exc:
                log.warning("reference %s %s: %s", src, s, type(exc).__name__)
    return {"t0": t0, "t": time.time(), "quotes": out}


def parse_ecb(xml: str, days: int = 10) -> dict[str, dict[str, float]]:
    """{date: {currency: units per 1 EUR}}, newest first, from the ECB's historical XML."""
    import xml.etree.ElementTree as ET

    out = {day.get("time"): {c.get("currency"): float(c.get("rate")) for c in day}
           for day in ET.fromstring(xml).iter() if day.get("time")}
    return dict(sorted(out.items(), reverse=True)[:days])


def _ecb() -> dict:
    req = urllib.request.Request("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml", headers={"User-Agent": "price-check/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rates = parse_ecb(r.read().decode())
    if len(rates) < 5:
        raise RuntimeError("ECB history looks incomplete")
    return rates


def cmd_pass(a) -> int:
    sellers = [s for s in json.loads(Path(a.sellers).read_text())["sellers"]
               if s["ok"] and (not a.only or a.only in s["id"]) and (not a.kind or s["kind"] == a.kind)][: a.limit]
    if not a.pay:
        good = 0
        for s in sellers:
            try:
                terms, offer = quote(s)
                good += int(offer["amount"]) if terms else 0
            except (Refused, OSError) as exc:
                print("would skip", s["id"], "-", exc)
        print(f"dry run: {len(sellers)} sellers asked, one paid pass would cost ${good / 1e6:.4f}. Nothing was paid.")
        return 0
    from .live import Market

    caps, ledger = Caps.from_env(), Ledger(_ledger_path())
    if not caps.day or not caps.total:
        raise SystemExit("paying is off: set X402_MAX_DAY_USD and X402_MAX_TOTAL_USD")
    account, market = load_account(os.environ["X402_KEY_FILE"]), Market()
    out = Path(a.out) / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a") as f:
        f.write(json.dumps({"type": "pass", "at": _now(), "wallet": account.address, "ecb": _ecb()}) + "\n")
        for s in sellers:
            before = _references(market) if s["kind"].startswith("crypto") else None
            try:
                rec = buy(s, account, caps, ledger)
            except Refused as exc:
                rec = {"seller": s["id"], "outcome": "refused", "why": str(exc)}
            except OSError as exc:  # the unpaid question failed; nothing was signed
                rec = {"seller": s["id"], "outcome": "unreachable", "why": type(exc).__name__}
            if before and rec["outcome"] in ("delivered", "free"):
                rec["references"] = [before, _references(market)]
            f.write(json.dumps({"type": "purchase", **rec}) + "\n")
            f.flush()
            print(f"{rec['outcome']:13} {s['id'][:60]:60} {rec.get('why') or rec.get('tx') or ''}")
            if rec["outcome"] == "refused" and "cap" in rec["why"]:
                break
    today, total = ledger.spent()
    print(f"wrote {out}; spent today ${today / 1e6:.4f}, total ${total / 1e6:.4f}")
    return 0


def _ledger_path() -> str:
    return os.environ.get("X402_LEDGER", str(ROOT / ".state/x402/ledger.jsonl"))


def cmd_status(_a) -> int:
    caps, (today, total) = Caps.from_env(), Ledger(_ledger_path()).spent()
    print(f"paying: {'ON' if caps.day and caps.total and os.environ.get('X402_KEY_FILE') else 'off'}")
    print(f"today ${today / 1e6:.4f} of ${caps.day / 1e6}   total ${total / 1e6:.4f} of ${caps.total / 1e6}   per call ${caps.call / 1e6}")
    if os.environ.get("X402_KEY_FILE"):
        addr = load_account(os.environ["X402_KEY_FILE"]).address
        print(f"wallet {addr}  balance ${usdc_balance(addr) / 1e6:.4f} USDC on Base")
    return 0


def cmd_new_wallet(a) -> int:
    print(create_wallet(a.key_file))
    return 0


def main() -> None:
    logging.basicConfig(level="WARNING")
    p = argparse.ArgumentParser(description="Buy x402 answers under hard spending limits")
    sub = p.add_subparsers(required=True)
    b = sub.add_parser("pass", help="go through the seller list once (dry run unless --pay)")
    b.add_argument("--sellers", default=str(ROOT / "sellers/x402_base.json"))
    b.add_argument("--only", help="part of a seller id")
    b.add_argument("--kind")
    b.add_argument("--limit", type=int, default=1000)
    b.add_argument("--out", default="evidence/x402")
    b.add_argument("--pay", action="store_true", help="really pay")
    b.set_defaults(fn=cmd_pass)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    w = sub.add_parser("new-wallet", help="create a key file, print only the address")
    w.add_argument("key_file")
    w.set_defaults(fn=cmd_new_wallet)
    a = p.parse_args()
    raise SystemExit(a.fn(a))


if __name__ == "__main__":
    main()
