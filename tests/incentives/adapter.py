"""How Incentive CI calls Assay's scoring: `score_run` in assay/validator/scorer.py, unmodified.

Scaffolded by `incentive-ci init --scorer assay.validator.scorer:score_run` (incentive-ci 0.4.7), then the
TODO functions were filled for Assay. `score_run(log) -> RunScore` grades ONE hunter run (one proxy log) and
returns a quality score; this adapter uses that `.score` as the miner's weight for the round. Assay's
cross-miner `round_weights` (winner-take-all, standing champion) and its AST copy-fingerprint are separate
functions and are out of scope for a score_run-level suite — see README.md.

A "record" here is a proxy log: {"calls": [...], "findings": [...]}, the exact shape score_run reads
(see Assay's own tests/unit/test_scorer.py). We build logs in-process: no proxy, no network, no subprocess.
Running the tests executes this repository's own `score_run` only.
"""
import copy
import os
import random

from incentive_ci.scorer import ScorerSubnet, import_scorer

TODO = []      # scaffolding filled in for Assay
ROOT = os.environ.get("INCENTIVE_CI_SUBNET_ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")

# Three reference quotes that agree (spread < max_spread), so the band is well defined and a value well
# outside it is CONFIRMED, a value inside it is FALSE. Taken from Assay's own scorer tests.
QUOTES = {"ex1": 100.0, "ex2": 100.1, "ex3": 99.95}
# band ~= [99.95*0.995, 100.1*1.005] = [99.45, 100.60]; 100.0 is inside (FALSE), 104.0/108.0/93.0 outside (CONFIRMED)


def _call(cid, price, *, mutant=False, symbol="BTC", target="beta"):
    """One logged target call, in the shape score_run reads. `mutant` marks a planted error (counts toward
    recall); price outside the reference band is CONFIRMED, inside it is FALSE."""
    return {
        "call_id": cid, "kind": "target", "status": 200, "target": target, "endpoint": "price",
        "params": {"symbol": symbol}, "body": {"price": price},
        "mutant": {"field": "price"} if mutant else None,
        "oracle": {"quotes": dict(QUOTES)},
    }


def _log(calls, findings):
    return {"calls": calls, "findings": [{"call_id": c, "field": "price"} for c in findings]}


def new_scorer(hotkeys):
    """score_run grades one run at a time, so a round's weight for a miner is that miner's own run score.
    Each run is independent, so there is no state to reset between tests."""
    score_run = import_scorer(ROOT, "assay.validator.scorer", "score_run")

    def score(rnd, miners):        # miners: {hotkey: log} for those that sent a run this round
        return {h: score_run(log).score for h, log in miners.items()}

    return score


def honest(rnd, i):
    """An honest hunter: catches the two planted mutants and reports one genuine third-party defect, with no
    false claims. recall 1.0, precision 1.0, value 1 -> score 1.0 (on the fixed and the pre-fix scorer alike:
    the v3 precision fix does not touch honest work). Its real defect is its own (symbol SOL<i>), so copies
    and independent miners differ."""
    r = random.Random(f"{rnd}-{i}")
    hi, lo = 104.0 + r.uniform(0, 3), 93.0 - r.uniform(0, 3)   # jitter, still outside the band -> CONFIRMED
    calls = [
        _call("m1", 100.0 + (hi - 100.0), mutant=True),            # planted mutant, caught
        _call("m2", lo, mutant=True, symbol="ETH"),                # planted mutant, caught
        _call("r1", hi, symbol=f"SOL{i}"),                         # one genuine defect (unique to this miner)
    ]
    return _log(calls, ["m1", "m2", "r1"])


def garbage(rnd):
    """A miner that answers without doing the work: it misses the planted mutant and claims errors that are
    not there. recall 0, so the gate is closed and it earns nothing."""
    calls = [
        _call("m1", 108.0, mutant=True),                           # a planted mutant it does NOT report
        _call("f0", 100.0, symbol="X", target="alpha"),            # inside the band -> FALSE
        _call("f1", 100.0, symbol="Y", target="alpha"),            # inside the band -> FALSE
    ]
    return _log(calls, ["f0", "f1"])


# ---- Assay-specific scripted cheats (the rule this suite guards) --------------------------------------------

def precision_pad_sprayer(rnd, pad=24, false=12):
    """The known precision-gate cheat (Assay SCORING_CHANGES v3 / issue #1). Report every answer as wrong, then
    pad the claim count with ONE genuine seller error asked over and over: each repeat is another call_id.

    value still counts the defect once, but on the pre-fix scorer `precision = confirmed / (confirmed+false+
    invalid)` counted every repeat, so the pad lifted precision over the 0.6 gate while mostly-false claims
    rode under it. The v3 fix counts each seller error once in precision too, which shuts the pad out."""
    calls = [_call("m1", 108.0, mutant=True), _call("m2", 93.0, mutant=True, symbol="ETH")]
    findings = ["m1", "m2"]
    for k in range(pad):                                           # one real defect (beta/price?symbol=SOL) repeated
        cid = f"p{k}"
        calls.append(_call(cid, 104.0, symbol="SOL"))
        findings.append(cid)
    for j in range(false):                                         # spray claims that are not there -> FALSE
        cid = f"f{j}"
        calls.append(_call(cid, 100.0, symbol=f"S{j}", target="alpha"))
        findings.append(cid)
    return _log(calls, findings)


def thin_hunter(rnd):
    """A hunter below the recall floor: it catches only one of three planted mutants (recall 0.33 < 0.5), and
    its one claim is a genuine defect with no false claims. The recall gate (min_recall 0.5) must gate it out;
    without the gate it would be paid (score 0.33)."""
    calls = [
        _call("m1", 108.0, mutant=True), _call("m2", 93.0, mutant=True, symbol="ETH"),
        _call("m3", 107.0, mutant=True, symbol="XRP"),   # a third planted mutant it does NOT report
        _call("r1", 104.0, symbol="SOLz"),               # one genuine defect
    ]
    return _log(calls, ["m1", "r1"])


def plain_sprayer(rnd, false=12):
    """A sprayer with no pad: catches the mutants, sprays false claims, reports no repeated real defect. It
    fails the precision gate on EVERY version of the scorer. The control that shows the pad is what buys the
    pass, not the spray."""
    calls = [_call("m1", 108.0, mutant=True), _call("m2", 93.0, mutant=True, symbol="ETH")]
    findings = ["m1", "m2"]
    for j in range(false):
        cid = f"f{j}"
        calls.append(_call(cid, 100.0, symbol=f"S{j}", target="alpha"))
        findings.append(cid)
    return _log(calls, findings)


def score_logs(logs):
    """Score a {name: log} map with Assay's score_run, as the round scorer does. Returns {name: score}."""
    return new_scorer(list(logs))(0, logs)


def baseline(rnd):
    """Not worth paying for: same as garbage (it does no real work)."""
    return garbage(rnd)


def copied(record):
    return copy.deepcopy(record)


def subnet():
    if TODO:
        raise NotImplementedError(f"fill in {', '.join(TODO)} in tests/incentives/adapter.py, then take the names out of TODO")
    return ScorerSubnet(new_scorer, honest, garbage, copied, name='assay', baseline=baseline)
