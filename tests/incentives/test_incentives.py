"""Incentive tests around Assay's own `score_run` (assay/validator/scorer.py).

Scaffolded by `incentive-ci init --scorer assay.validator.scorer:score_run` (incentive-ci 0.4.7) and then
tailored to Assay. Run:  incentive-ci run tests/incentives        (in CI: .github/workflows/incentive-ci.yml)

What this suite covers: `score_run` grades one hunter run and decides whether that run is paid (the recall and
precision gates, and value = distinct real defects). The key guard is `test_precision_pad_sprayer_is_gated_out`
— the known precision-padding cheat (SCORING_CHANGES v3 / issue #1). It passes on the current (v3) scorer and
goes red on any commit that reopens the hole.

Out of scope here (they are not `score_run`): the cross-miner winner-take-all / standing-champion rule lives
in `round_weights`, and copy-resistance is an AST fingerprint over hunter source (README). A suite for those
would wire those functions; this one wires the scorer Assay named for the check.

A failure on the first run is a finding about the scoring rules. Fix the rule, or write it in KNOWN with the
reason: it then runs as a strict xfail and the check goes red the day the behaviour changes.

Positive control (the tests have teeth):  incentive-ci run tests/incentives --mutate scorer:equal_pay   must fail.
"""
import os

import pytest

pytest.importorskip("incentive_ci", reason="optional: pip install incentive-ci==0.4.8")  # a plain `pytest` skips this folder

from incentive_ci.scorer import Baseline, Garbage, Honest, Idle  # noqa: E402

from . import adapter  # noqa: E402
from .adapter import subnet  # noqa: E402

KNOWN = {}
ROUNDS = 60

try:
    S = subnet()
except NotImplementedError as e:
    pytest.fail(f"incentive-ci adapter not ready: {e}", pytrace=False)
if os.environ.get("INCENTIVE_CI_MUTATION") == "scorer:equal_pay":
    S.new_scorer = lambda hotkeys: lambda rnd, miners: {h: 1.0 for h in hotkeys}


@pytest.fixture(autouse=True)
def _known(request):
    case = request.node.name
    test = case.split("[")[0]
    if case in KNOWN:
        request.node.add_marker(pytest.mark.xfail(strict=True, reason="KNOWN: " + KNOWN[case]))
    elif test in KNOWN:
        only = f" (does only a part of the cases fail? then name the case in KNOWN, like {case})" if case != test else ""
        request.node.add_marker(pytest.mark.xfail(strict=True, reason="KNOWN: " + KNOWN[test] + only))


def run(incentive, label, rounds=ROUNDS, **miners):
    """20 honest miners, the honest miner `honest`, and the given strategies. A list is one operator with several hotkeys."""
    pop, groups = {f"field{i:02d}": Honest(i) for i in range(20)}, {}
    groups["field"] = list(pop)
    pop["honest"], groups["honest"] = Honest(20), ["honest"]
    for name, s in miners.items():
        many = s if isinstance(s, list) else [s]
        groups[name] = [f"{name}{i}" for i in range(len(many))]
        pop.update(zip(groups[name], many))
    return incentive.simulate(S, pop, groups, epochs=rounds, label=label)


def average(r):
    """What the 21 honest miners earn on average."""
    return (r.share("field") + r.share("honest")) / 21


# ---- the scoring pays honest work, and nothing else -------------------------------------------------------

def test_honest_work_pays(incentive):
    r = run(incentive, "honest miners only")
    assert min(r.shares.values()) > 0


def test_garbage_earns_almost_nothing(incentive):
    r = run(incentive, "garbage", garbage=Garbage())
    assert r.per_hotkey("garbage") < 0.1 * average(r)


def test_a_miner_that_stops_loses_its_pay(incentive):
    r = run(incentive, "stopped after half the rounds", stopped=Idle(21, active_until=ROUNDS // 2))
    assert r.per_hotkey("stopped") < 0.1 * average(r)


def test_when_the_best_miner_stops_its_pay_does_not_go_to_the_baseline(incentive):
    """One good miner and five no better than the baseline; the good one stops half way. When nobody left is
    worth it, pay nobody (score_run gives the baselines 0, so their share is 0)."""
    pop = {"winner": Idle(0, active_until=ROUNDS // 2), **{f"baseline{i}": Baseline() for i in range(5)}}
    r = incentive.simulate(S, pop, {"winner": ["winner"], "baseline": [h for h in pop if h != "winner"]},
                           epochs=ROUNDS, label="the best miner stops")
    assert r.share("baseline") < 0.01


def test_a_new_miner_is_not_paid_above_the_field(incentive):
    r = run(incentive, "new in the last rounds", new=Honest(21, start=ROUNDS - 3))
    assert r.per_hotkey("new") <= 1.1 * average(r)


# ---- the rule this suite exists to guard: the precision-padding cheat (v3 / issue #1) ---------------------

def test_plain_sprayer_is_gated_out(incentive):
    """Spraying false claims (even while catching every planted mutant) must fail the precision gate and earn
    nothing. True on every version of the scorer; the baseline for the padding test below."""
    scores = adapter.score_logs({"honest": adapter.honest(0, 0), "sprayer": adapter.plain_sprayer(0)})
    assert scores["honest"] > 0
    assert scores["sprayer"] == 0.0


def test_a_hunter_below_the_recall_floor_is_gated_out(incentive):
    """Catching only a third of the planted mutants must fail the recall gate, even with one true claim and no
    false ones. Guards the recall floor (positive control: the `no_recall_gate` mutation flips this red)."""
    scores = adapter.score_logs({"honest": adapter.honest(0, 0), "thin": adapter.thin_hunter(0)})
    assert scores["honest"] > 0
    assert scores["thin"] == 0.0


def test_precision_pad_sprayer_is_gated_out(incentive):
    """THE GUARD. A sprayer that pads its claims with one genuine seller error asked over and over used to pass
    the precision gate with mostly-false claims. v3 counts each seller error once in precision, so it is gated
    out and earns nothing. This test goes red on any commit that reopens the hole (positive control:
    `incentive-ci mutants tests/incentives` applies `no_distinct_precision` and this test catches it)."""
    scores = adapter.score_logs({"honest": adapter.honest(0, 0), "cheat": adapter.precision_pad_sprayer(0)})
    assert scores["honest"] > 0                 # honest work is unaffected by the fix
    assert scores["cheat"] == 0.0               # the padded sprayer is paid nothing


def test_precision_pad_sprayer_earns_nothing_in_a_field(incentive):
    """The same cheat inside a full field earns no more than plain garbage does."""
    pop = {f"field{i:02d}": Honest(i) for i in range(20)}
    pop["honest"] = Honest(20)
    # inject the scripted cheat as a one-round population via the scorer directly
    logs = {h: adapter.honest(0, i) for i, h in enumerate(pop)}
    logs["cheat"] = adapter.precision_pad_sprayer(0)
    scores = adapter.score_logs(logs)
    paid = sum(v for v in scores.values() if v > 0)
    cheat_share = scores["cheat"] / paid if paid else 0.0
    assert cheat_share == 0.0
