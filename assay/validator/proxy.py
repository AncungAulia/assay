"""The validator proxy: the only thing a sandboxed hunter can talk to.

Hunter API (every request needs header ``X-Assay-Run: <run token>``):

    GET  /v1/manifest                      targets, endpoints and reference sources
    GET  /v1/call/{target}/{endpoint}?...  call a seller; response may carry a planted mutant
    GET  /v1/ref/{source}/{endpoint}?...   read a reference exchange (never mutated)
    POST /v1/findings                      [{"call_id", "field", "note"}], last post wins

Validator API (header ``X-Admin-Token``):

    POST /admin/runs                       {"run", "miner", "seed", "exam"}  (same exam -> same tape + mutants)
    GET  /admin/runs/{run}                 full log of the run: calls, mutants, findings
    POST /admin/replays                    an exam made only of recorded answers (e.g. bought from x402 sellers)
    DELETE /admin/exams/{exam}             drop an exam's tape and runs after scoring

Every call is logged with the exact bytes the hunter saw, so a finding can only
point at a response that really happened. Hunters choose only from allowlisted
targets, endpoints and query parameters; they can never name a URL.
"""

from __future__ import annotations

import hmac
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from fastapi import Body, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import facts
from ..protocol import MUTANT_BLOCK, mutation_for  # noqa: F401  (the proxy plants mutants with it)
from .scorer import Rules, _seller_time

UPSTREAM = os.environ.get("UPSTREAM_BASE", "http://127.0.0.1:9000")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
LOG_DIR = Path(os.environ.get("PROXY_LOG_DIR", ".state/proxy"))
MAX_CALLS_PER_RUN = int(os.environ.get("MAX_CALLS_PER_RUN", "400"))
MAX_FINDINGS = 200

# Allowlist: target -> endpoint -> (upstream path, allowed params, numeric fields that may be mutated)
TARGETS: dict[str, dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]]] = {
    "alpha": {"price": ("/alpha/price", ("symbol",), ("price",))},
    "beta": {"price": ("/beta/price", ("symbol",), ("price",))},
    "gamma": {"price": ("/gamma/price", ("symbol",), ("price",))},
    "delta": {"price": ("/delta/price", ("symbol",), ("price",))},
    "epsilon": {"price": ("/epsilon/price", ("symbol",), ("price",))},
}
WORLD = os.environ.get("WORLD", "sim")
# In the live world our own simulated sellers are practice: they carry planted errors and count for
# recall and precision, but their built-in defects earn nothing (see docs/SCORING_CHANGES.md).
PRACTICE = frozenset(TARGETS) if WORLD == "live" else frozenset()
if WORLD == "live":  # real third-party price APIs next to the simulated sellers (see assay/live.py)
    for _w in ("coingecko", "coinpaprika", "dia"):
        TARGETS[_w] = {"price": (f"/wild/{_w}/price", ("symbol",), ("price",))}
REFERENCES: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    ex: {"ticker": (f"/ref/{ex}/ticker", ("symbol",)),
         "at": (f"/ref/{ex}/at", ("symbol", "ts"))}  # price range around a past moment, to check older answers
    for ex in (("coinbase", "kraken", "okx") if WORLD == "live" else ("ex1", "ex2", "ex3"))
}
# Questions with one exact answer (assay/facts.py). They are a separate section of the
# manifest, so hunters written for prices only keep working unchanged.
FACT_PARAMS = {"business_day": ("country", "date"), "balance": ("address", "asset")}
FACT_FIELD = {"business_day": "is_business_day", "balance": "balance"}
FACTS: dict[str, dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]]] = {}
FACT_REFERENCES: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {}
if WORLD == "live":
    for _t, _e in facts.TARGETS.items():
        FACTS[_t] = {_e: (f"/facts/{_t}/{_e}", FACT_PARAMS[_e], (FACT_FIELD[_e],))}
    FACT_REFERENCES = {"official": {"holidays": ("/ref/official/holidays", ("country", "year"))},
                       "chain": {"balance": ("/truth/balance", FACT_PARAMS["balance"])}}
SYMBOLS = ["BTC", "ETH", "SOL", "TAO", "LINK", "AVAX", "DOT", "ATOM", "NEAR", "ARB", "OP", "INJ"]


@dataclass
class Exam:
    """One shared exam per round: the same tape and the same mutant seed for every hunter.

    The tape is filled lazily: the first time any hunter asks for the n-th sample
    of a (seller, endpoint, params) key, the proxy fetches it once (for paid
    sellers: buys it once) together with the validator's reference snapshot, and
    every later hunter asking for that n-th sample gets the identical answer.
    Two hunters with the same logic therefore make the same calls, see the same
    bytes and the same planted mutants, and get the same score.

    A replay exam has its whole tape filled in advance from recorded answers and
    never fetches anything: what is not on the tape does not exist (404).
    """

    exam: str
    seed: str
    tape: dict[tuple, tuple] = field(default_factory=dict)
    replay: dict | None = None  # {"targets": [...], "references": [...], "symbols": [...]}
    countries: tuple[str, ...] = facts.COUNTRIES  # regions offered in this exam's round (facts.countries_for)
    fact_targets: frozenset[str] = frozenset(facts.TARGETS)  # fact targets offered in this round (facts.targets_for)


@dataclass
class Run:
    run: str
    miner: str
    exam: Exam
    calls: list[dict] = field(default_factory=list)
    target_calls: int = 0
    sample_index: dict[tuple, int] = field(default_factory=dict)  # key -> how many times this run asked it
    findings: list[dict] = field(default_factory=list)
    started: float = field(default_factory=time.time)


RUNS: dict[str, Run] = {}
EXAMS: dict[str, Exam] = {}
SAMPLES_PER_KEY = int(os.environ.get("SAMPLES_PER_KEY", "8"))  # tape depth; asking more repeats the last sample
_LOCK = threading.Lock()
app = FastAPI(title="assay validator proxy")
_client = httpx.Client(base_url=UPSTREAM, timeout=10.0)


# --- mutants ------------------------------------------------------------------
# --- helpers ------------------------------------------------------------------
def _run(token: str | None) -> Run:
    run = RUNS.get(token or "")
    if run is None:
        raise HTTPException(401, "unknown run")
    return run


def _params(request: Request, allowed: tuple[str, ...]) -> dict[str, str]:
    extra = set(request.query_params) - set(allowed)
    if extra:
        raise HTTPException(400, f"parameters not allowed: {sorted(extra)}")
    return {k: request.query_params[k][:64] for k in allowed if k in request.query_params}


def _covers(target: str, countries: tuple[str, ...]) -> list[str]:
    """The regions of this round that a calendar covers (all of them for a calendar we do not know)."""
    covered = facts.CALENDAR_COUNTRIES.get(target, countries)
    return [c for c in countries if c in covered]


def _offered(run: Run, params: dict[str, str], target: str | None = None) -> None:
    """Refused before the call budget: asking about a region that is not offered costs nothing."""
    if run.exam.replay is not None or "country" not in params:
        return
    allowed = _covers(target, run.exam.countries) if target else list(run.exam.countries)
    if params["country"] not in allowed:
        raise HTTPException(400, f"country must be one of {allowed} here in this round")


def _log(run: Run, record: dict) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / f"{run.run}.jsonl").open("a") as f:
        f.write(json.dumps(record, sort_keys=True) + "\n")


def _fetch(path: str, params: dict[str, str]) -> tuple[int, Any]:
    try:
        r = _client.get(path, params=params)
    except httpx.HTTPError as exc:
        return 502, {"error": f"upstream unavailable: {type(exc).__name__}"}
    try:
        return r.status_code, r.json()
    except ValueError:
        return 502, {"error": "upstream returned non-JSON"}


def _oracle_snapshot(params: dict[str, str]) -> dict:
    """Validator-side reference quotes taken at the moment of a target call.

    Hunters never see this. It is the ground truth for tier-3 (live price) checks.
    """
    quotes, t0 = {}, time.time()
    for source, eps in REFERENCES.items():
        path, allowed = eps["ticker"]
        status, body = _fetch(path, {k: v for k, v in params.items() if k in allowed})
        if status == 200 and isinstance(body, dict) and isinstance(body.get("last"), (int, float)):
            quotes[source] = float(body["last"])
    return {"quotes": quotes, "t0": t0, "t": time.time()}


def _fact_oracle(endpoint: str, params: dict[str, str]) -> dict:
    """The exact answer, read from the source that defines it."""
    status, body = _fetch(f"/truth/{endpoint}", params)
    value = body.get("value") if status == 200 and isinstance(body, dict) else None
    return {"fact": endpoint, "truth": [] if value is None else [value], "t": time.time()}


def _with_asof(oracle: dict, body: Any, params: dict[str, str]) -> dict:
    """If the seller stamped its answer as older than our snapshot, add reference ranges for that moment."""
    ts, rules = _seller_time(body) if isinstance(body, dict) else None, Rules()
    if ts is None or not rules.max_skew_s < oracle["t"] - ts <= rules.max_asof_age_s:
        return oracle
    ranges = {}
    for source, eps in REFERENCES.items():
        status, b = _fetch(eps["at"][0], {"symbol": params.get("symbol", ""), "ts": str(int(ts))})
        if status == 200 and isinstance(b, dict) and all(isinstance(b.get(k), (int, float)) for k in ("low", "high")):
            ranges[source] = [float(b["low"]), float(b["high"])]
    return {**oracle, "asof": {"ts": int(ts), "ranges": ranges}}


def _taped(run: Run, key: tuple, fill) -> tuple:
    """The n-th sample of `key` for this run, filled once per exam by `fill()`."""
    with _LOCK:
        n = run.sample_index.get(key, 0)
        run.sample_index[key] = n + 1
        if run.exam.replay is not None:
            samples = run.exam.tape.get(key)
            return samples[min(n, len(samples) - 1)] if samples else (404, {"error": "not in this exam"}, None)
        tape_key = (*key, min(n, SAMPLES_PER_KEY - 1))
        hit = run.exam.tape.get(tape_key)
    if hit is not None:
        return hit
    value = fill()
    with _LOCK:
        return run.exam.tape.setdefault(tape_key, value)


def _check_budget(run: Run) -> None:
    if len(run.calls) >= MAX_CALLS_PER_RUN:
        raise HTTPException(429, "call budget for this run is used up")


def _record_call(run: Run, kind: str, target: str, endpoint: str, params: dict, status: int, body: Any,
                 mutant: dict | None, oracle: dict | None = None) -> dict:
    with _LOCK:
        if len(run.calls) >= MAX_CALLS_PER_RUN:
            raise HTTPException(429, "call budget for this run is used up")
        idx = len(run.calls)
        rec = {
            "call_id": f"{run.run}-{idx}",
            "index": idx,
            "kind": kind,
            "target": target,
            "practice": kind == "target" and run.exam.replay is None and target in PRACTICE,
            "endpoint": endpoint,
            "params": params,
            "status": status,
            "body": body,
            "mutant": mutant,
            "oracle": oracle,
            "t": time.time(),
        }
        run.calls.append(rec)
    _log(run, {"type": "call", **rec})
    return rec


# --- hunter API ---------------------------------------------------------------
def _fact_manifest(targets: dict, references: dict, countries: tuple[str, ...] = facts.COUNTRIES) -> dict:
    if not targets:
        return {}
    return {
        "targets": {t: {e: {"params": list(spec[1]), "field": spec[2][0],
                            **({"countries": _covers(t, countries)} if e == "business_day" else {})}
                        for e, spec in eps.items()} for t, eps in targets.items()},
        "references": {s: {e: {"params": list(spec[1])} for e, spec in eps.items()} for s, eps in references.items()},
        "countries": list(countries), "years": list(facts.YEARS),
        "addresses": list(facts.ADDRESSES), "assets": list(facts.ASSETS),
    }


@app.get("/v1/manifest")
def manifest(x_assay_run: str | None = Header(default=None)):
    replay = _run(x_assay_run).exam.replay
    if replay is not None:
        return {
            "targets": {t: {"price": {"params": ["symbol"]}} for t in replay["targets"]},
            "references": {x: {"ticker": {"params": ["symbol"]}} for x in replay["references"]},
            "symbols": replay["symbols"], "tolerance": 0.005, "max_calls": MAX_CALLS_PER_RUN,
            "facts": _fact_manifest(replay["facts"], replay["fact_references"]),
        }
    return {
        "targets": {t: {e: {"params": list(spec[1])} for e, spec in eps.items()} for t, eps in TARGETS.items()},
        "references": {s: {e: {"params": list(spec[1])} for e, spec in eps.items()} for s, eps in REFERENCES.items()},
        "practice": sorted(PRACTICE),
        "symbols": SYMBOLS,
        "facts": _fact_manifest({t: e for t, e in FACTS.items() if t in _run(x_assay_run).exam.fact_targets},
                                FACT_REFERENCES, _run(x_assay_run).exam.countries),
        "tolerance": 0.005,
        "max_calls": MAX_CALLS_PER_RUN,
    }


@app.get("/v1/call/{target}/{endpoint}")
def call(target: str, endpoint: str, request: Request, x_assay_run: str | None = Header(default=None)):
    run = _run(x_assay_run)
    spec = (("", ("symbol",), ("price",)) if run.exam.replay is not None and target in run.exam.replay["targets"] and endpoint == "price"
            else {**TARGETS, **FACTS}.get(target, {}).get(endpoint) if run.exam.replay is None
            else run.exam.replay["facts"].get(target, {}).get(endpoint))
    if spec is None or (run.exam.replay is None and target in FACTS and target not in run.exam.fact_targets):
        raise HTTPException(404, "unknown target endpoint")
    path, allowed, numeric = spec
    params = _params(request, allowed)
    _offered(run, params, target)
    _check_budget(run)

    def fill():
        if endpoint in FACT_PARAMS:
            before = _fact_oracle(endpoint, params) if endpoint == "balance" else {"truth": []}  # balances move, holidays do not
            st, b = _fetch(path, params)
            after = _fact_oracle(endpoint, params)
            return st, b, ({**after, "truth": before["truth"] + after["truth"]} if st == 200 else None)
        st, b = _fetch(path, params)
        return st, b, (_with_asof(_oracle_snapshot(params), b, params) if st == 200 else None)

    status, body, oracle = _taped(run, ("target", target, endpoint, tuple(sorted(params.items()))), fill)
    mutant = None
    with _LOCK:
        factor = mutation_for(run.exam.seed, run.target_calls)
        run.target_calls += 1
    if status == 200 and factor is not None and isinstance(body, dict):
        fld = next((f for f in numeric if isinstance(body.get(f), (int, float))), None)
        flag = next((f for f in numeric if isinstance(body.get(f), bool)), None)
        already_wrong = flag and oracle and oracle.get("truth") and body[flag] != oracle["truth"][0]
        if already_wrong:
            pass  # flipping a wrong yes/no would make it right and hide a real error
        elif flag:  # a yes/no answer: the planted error is the opposite answer
            mutant = {"field": flag, "original": body[flag], "factor": None}
            body = {**body, flag: not body[flag]}
        elif fld and body[fld]:  # a zero stays zero whatever the factor: nothing planted
            mutant = {"field": fld, "original": body[fld], "factor": factor}
            body = {**body, fld: round(body[fld] * factor, 6)}
    rec = _record_call(run, "target", target, endpoint, params, status, body, mutant, oracle)
    return JSONResponse(body, status_code=status, headers={"X-Assay-Call": rec["call_id"]})


@app.get("/v1/ref/{source}/{endpoint}")
def ref(source: str, endpoint: str, request: Request, x_assay_run: str | None = Header(default=None)):
    run = _run(x_assay_run)
    spec = (("", ("symbol",)) if run.exam.replay is not None and source in run.exam.replay["references"] and endpoint == "ticker"
            else {**REFERENCES, **FACT_REFERENCES}.get(source, {}).get(endpoint) if run.exam.replay is None
            else run.exam.replay["fact_references"].get(source, {}).get(endpoint))
    if spec is None:
        raise HTTPException(404, "unknown reference endpoint")
    path, allowed = spec
    params = _params(request, allowed)
    _offered(run, params)
    _check_budget(run)
    status, body, *_ = _taped(run, ("ref", source, endpoint, tuple(sorted(params.items()))), lambda: _fetch(path, params))
    rec = _record_call(run, "ref", source, endpoint, params, status, body, None)
    return JSONResponse(body, status_code=status, headers={"X-Assay-Call": rec["call_id"]})


@app.post("/v1/findings")
def findings(payload: list[Any] = Body(...), x_assay_run: str | None = Header(default=None)):
    # list[Any], not list[dict]: one malformed item is skipped instead of rejecting the whole post
    run = _run(x_assay_run)
    clean = []
    for f in payload[:MAX_FINDINGS]:
        if not isinstance(f, dict):
            continue
        clean.append({
            "call_id": str(f.get("call_id", ""))[:64],
            "field": str(f.get("field", ""))[:32],
            "note": str(f.get("note", ""))[:200],
        })
    run.findings = clean
    _log(run, {"type": "findings", "findings": clean, "t": time.time()})
    return {"accepted": len(clean)}


# --- validator API ------------------------------------------------------------
def _admin(token: str | None) -> None:
    if not ADMIN_TOKEN or not hmac.compare_digest(token or "", ADMIN_TOKEN):
        raise HTTPException(403, "admin only")


@app.post("/admin/runs")
def create_run(body: dict = Body(...), x_admin_token: str | None = Header(default=None)):
    _admin(x_admin_token)
    # Runs that name the same exam share its tape and mutant seed. A run without
    # an exam gets a private one (used by tests and ad-hoc local runs).
    exam_id = str(body.get("exam") or f"private-{body['run']}")
    exam = EXAMS.get(exam_id)
    if exam is None:
        rnd = body.get("round")
        rnd = int(rnd) if rnd is not None else None
        exam = EXAMS[exam_id] = Exam(exam=exam_id, seed=str(body["seed"]), countries=facts.countries_for(rnd),
                                     fact_targets=facts.targets_for(rnd))
    run = Run(run=str(body["run"]), miner=str(body.get("miner", "")), exam=exam)
    RUNS[run.run] = run
    _log(run, {"type": "start", "miner": run.miner, "t": run.started})
    return {"ok": True}


@app.post("/admin/replays")
def create_replay(body: dict = Body(...), x_admin_token: str | None = Header(default=None)):
    """{"exam", "seed", "symbols", "answers": {target: {symbol: [[body, oracle], ...]}}, "references": {source: {symbol: [last, ...]}},
    "facts": [{"target", "endpoint", "params", "samples": [[body, oracle], ...]}], "fact_references": [{"source", "endpoint", "params", "body"}]}"""
    _admin(x_admin_token)
    tape: dict[tuple, Any] = {}
    for target, by_symbol in body["answers"].items():
        for symbol, samples in by_symbol.items():
            tape[("target", target, "price", (("symbol", symbol),))] = [(200, b, o) for b, o in samples]
    for source, by_symbol in body["references"].items():
        for symbol, lasts in by_symbol.items():
            tape[("ref", source, "ticker", (("symbol", symbol),))] = [
                (200, {"exchange": source, "symbol": symbol, "last": x}, None) for x in lasts]
    fact_targets: dict[str, dict] = {}
    for f in body.get("facts", []):
        e = f["endpoint"]
        fact_targets.setdefault(f["target"], {})[e] = ("", FACT_PARAMS[e], (FACT_FIELD[e],))
        tape[("target", f["target"], e, tuple(sorted(f["params"].items())))] = [(200, b, o) for b, o in f["samples"]]
    fact_refs: dict[str, dict] = {}
    for f in body.get("fact_references", []):
        fact_refs.setdefault(f["source"], {})[f["endpoint"]] = ("", tuple(f["params"]))
        tape[("ref", f["source"], f["endpoint"], tuple(sorted(f["params"].items())))] = [(200, f["body"], None)]
    EXAMS[str(body["exam"])] = Exam(exam=str(body["exam"]), seed=str(body["seed"]), tape=tape, replay={
        "targets": sorted(body["answers"]), "references": sorted(body["references"]), "symbols": list(body["symbols"]), "facts": fact_targets, "fact_references": fact_refs})
    return {"ok": True, "keys": len(tape)}


@app.get("/admin/runs/{run_id}")
def get_run(run_id: str, x_admin_token: str | None = Header(default=None)):
    _admin(x_admin_token)
    run = RUNS.get(run_id)
    if run is None:
        raise HTTPException(404, "unknown run")
    return {"run": run.run, "miner": run.miner, "exam": run.exam.exam, "seed": run.exam.seed,
            "calls": run.calls, "findings": run.findings}


@app.delete("/admin/exams/{exam_id}")
def drop_exam(exam_id: str, x_admin_token: str | None = Header(default=None)):
    """Free an exam's tape and its runs once the round is scored."""
    _admin(x_admin_token)
    EXAMS.pop(exam_id, None)
    for rid in [r for r, run in RUNS.items() if run.exam.exam == exam_id]:
        RUNS.pop(rid, None)
    return {"ok": True}


@app.get("/health")
def health():
    return {"ok": True}
