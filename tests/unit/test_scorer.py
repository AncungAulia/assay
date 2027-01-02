import pytest

from assay.validator.scorer import Rules, Verdict, judge_call, round_weights, score_run

QUOTES = {"ex1": 100.0, "ex2": 100.1, "ex3": 99.95}


def call(cid, price, *, mutant=False, symbol="BTC", target="beta", quotes=QUOTES, kind="target", status=200):
    return {
        "call_id": cid, "kind": kind, "status": status, "target": target, "endpoint": "price",
        "params": {"symbol": symbol}, "body": {"price": price},
        "mutant": {"field": "price", "original": 100.0, "factor": price / 100.0} if mutant else None,
        "oracle": {"quotes": dict(quotes)},
    }


@pytest.mark.parametrize("price,verdict", [
    (100.0, Verdict.FALSE),       # inside the band
    (100.6, Verdict.FALSE),       # inside band + 0.5% margin (hi 100.1 * 1.005 = 100.6005)
    (100.7, Verdict.CONFIRMED),
    (99.4, Verdict.CONFIRMED),    # below lo 99.95 * 0.995 = 99.45
    (104.0, Verdict.CONFIRMED),
])
def test_band(price, verdict):
    assert judge_call(call("c", price), "price", Rules())[0] is verdict


def test_disputed_when_references_disagree():
    c = call("c", 120.0, quotes={"ex1": 100.0, "ex2": 103.0, "ex3": 101.0})
    assert judge_call(c, "price", Rules())[0] is Verdict.DISPUTED


def test_disputed_when_too_few_references():
    assert judge_call(call("c", 120.0, quotes={"ex1": 100.0}), "price", Rules())[0] is Verdict.DISPUTED


def test_invalid_for_reference_calls_and_errors():
    assert judge_call(call("c", 120.0, kind="ref"), "price", Rules())[0] is Verdict.INVALID
    assert judge_call(call("c", 120.0, status=502), "price", Rules())[0] is Verdict.INVALID


def log_with(findings, calls):
    return {"calls": calls, "findings": [{"call_id": f, "field": "price"} for f in findings]}


CALLS = [
    call("m1", 108.0, mutant=True),
    call("m2", 93.0, mutant=True, symbol="ETH"),
    call("r1", 104.0, symbol="SOL"),            # real persistent defect
    call("r2", 104.0, symbol="SOL"),            # same defect, second call
    call("ok", 100.0, symbol="TAO", target="alpha"),
]


def test_perfect_hunter():
    s = score_run(log_with(["m1", "m2", "r1", "r2"], CALLS))
    assert (s.planted, s.caught, s.recall, s.precision, s.gate) == (2, 2, 1.0, 1.0, True)
    assert s.real_defects == ["beta/price?symbol=SOL"]  # the repeated defect counts once
    assert s.score == 1.0


def test_false_claims_are_punished():
    honest = score_run(log_with(["m1", "m2", "r1"], CALLS)).score
    noisy = score_run(log_with(["m1", "m2", "r1", "ok"], CALLS)).score
    assert noisy < honest and noisy == pytest.approx(1.0 * 0.75**2)  # precision 0.75 still passes the gate


def test_spamming_everything_does_not_pay():
    spam = score_run(log_with([c["call_id"] for c in CALLS] + ["made-up"] * 3, CALLS))
    assert spam.invalid == 1  # duplicates of the same made-up id count once
    assert spam.score < 1.0


def test_precision_gate_zeroes_a_sprayer_that_catches_every_mutant():
    honest = [call(f"h{i}", 100.0, symbol="TAO", target="alpha") for i in range(5)]
    s = score_run(log_with(["m1", "m2", "r1"] + [c["call_id"] for c in honest], CALLS + honest))
    assert s.recall == 1.0 and s.precision < 0.6
    assert not s.gate and s.score == 0.0


def test_gate_requires_catching_planted_mutants():
    s = score_run(log_with(["r1"], CALLS))  # finds the real bug, ignores planted mutants
    assert not s.gate and s.score == 0.0


def test_no_mutants_planted_means_no_gate():
    s = score_run(log_with(["r1"], [call("r1", 104.0)]))
    assert not s.gate and s.score == 0.0


def test_round_weights_winner_take_all():
    assert round_weights({1: 0.5, 2: 0.9, 3: 0.2}, baseline=0.3) == {2: 1.0}


def test_round_weights_burn_when_nobody_beats_baseline():
    assert round_weights({1: 0.5, 2: 0.52}, baseline=0.5) == {0: 1.0}
    assert round_weights({1: 0.0}, baseline=0.0) == {0: 1.0}
    assert round_weights({}, baseline=0.0) == {0: 1.0}


def test_tie_goes_to_earliest_commitment():
    assert round_weights({1: 0.9, 2: 0.9}, baseline=0.1, first_seen={1: 500, 2: 400}) == {2: 1.0}


def test_later_miner_needs_margin_over_champion():
    seen = {1: 100, 2: 200}
    assert round_weights({1: 1.0, 2: 1.08}, baseline=0.1, first_seen=seen) == {1: 1.0}  # lucky +8%: not enough
    assert round_weights({1: 1.0, 2: 1.2}, baseline=0.1, first_seen=seen) == {2: 1.0}   # real +20%: new champion


def test_owner_uid_cannot_win():
    assert round_weights({0: 5.0, 1: 0.9}, baseline=0.1) == {1: 1.0}


def _timed(price, ts, t=1_000_000.0, t0=None):
    c = call("c", price)
    c["body"]["ts"] = ts
    c["oracle"].update(t=t, t0=t if t0 is None else t0)
    return c


@pytest.mark.parametrize("ts,price,verdict", [
    (1_000_000, 104.0, Verdict.CONFIRMED),         # same moment: judged on the band
    (1_000_000 - 20, 104.0, Verdict.CONFIRMED),    # inside the 30 s window
    (1_000_000 - 600, 104.0, Verdict.DISPUTED),    # honest "this is 10 min old" answer is not called wrong
    (1_000_000 + 120, 100.0, Verdict.DISPUTED),    # timestamp from the future
])
def test_timestamp_window(ts, price, verdict):
    assert judge_call(_timed(price, ts), "price", Rules())[0] is verdict


def test_stale_price_with_fresh_timestamp_is_still_wrong():
    # seller `gamma`: old price, current timestamp -> the lie is in the value, so CONFIRMED
    assert judge_call(_timed(104.0, 1_000_000), "price", Rules())[0] is Verdict.CONFIRMED


def test_slow_reference_snapshot_is_disputed():
    assert judge_call(_timed(104.0, 1_000_000, t=1_000_000, t0=1_000_000 - 45), "price", Rules())[0] is Verdict.DISPUTED


def test_no_seller_timestamp_skips_the_window():
    c = call("c", 104.0)
    c["oracle"].update(t=1.0, t0=1.0)
    assert judge_call(c, "price", Rules())[0] is Verdict.CONFIRMED


def test_millisecond_timestamps_are_understood():
    t = 1_766_000_000.0
    assert judge_call(_timed(104.0, int(t * 1000), t=t), "price", Rules())[0] is Verdict.CONFIRMED
    assert judge_call(_timed(104.0, int((t - 600) * 1000), t=t), "price", Rules())[0] is Verdict.DISPUTED


def test_unjudgeable_mutants_do_not_count_against_recall():
    stale = call("m3", 110.0, mutant=True, symbol="DOT", target="coingecko")
    stale["body"]["ts"] = 1_000_000 - 300               # seller's own timestamp is 5 min old
    stale["oracle"].update(t=1_000_000, t0=1_000_000)
    cancelled = call("m4", 100.2, mutant=True, symbol="NEAR", target="delta")  # mutant undid the seller's error
    calls = CALLS + [stale, cancelled]
    s = score_run(log_with(["m1", "m2", "r1"], calls))
    assert (s.planted, s.caught, s.recall) == (2, 2, 1.0)   # only the two catchable mutants count
    flagged = score_run(log_with(["m1", "m2", "r1", "m3"], calls))
    assert flagged.disputed == 1 and flagged.precision == 1.0  # flagging the stale one is neither right nor wrong


def _old(price, age, ranges, asof_ts=None):
    c = _timed(price, 1_000_000 - age)
    c["oracle"]["asof"] = {"ts": 1_000_000 - age if asof_ts is None else asof_ts, "ranges": ranges}
    return c


OLD = {"ex1": [103.8, 104.1], "ex2": [103.9, 104.2], "ex3": [103.7, 104.0]}  # the market back then


@pytest.mark.parametrize("c,verdict", [
    (_old(104.0, 300, OLD), Verdict.FALSE),                       # right for its own timestamp, though far from now
    (_old(100.0, 300, OLD), Verdict.CONFIRMED),                   # right now, but wrong for the moment it claims
    (_old(108.0, 300, OLD), Verdict.CONFIRMED),
    (_old(108.0, 300, {"ex1": [103.8, 104.1]}), Verdict.DISPUTED),  # one source is not enough
    (_old(108.0, 300, OLD, asof_ts=5), Verdict.DISPUTED),         # ranges for another moment
    (_old(108.0, 4000, OLD), Verdict.DISPUTED),                   # too old
    (_old(108.0, 300, {"ex1": [100.0, 104.0], "ex2": [100.0, 104.0]}), Verdict.DISPUTED),  # market moved too much
])
def test_older_answers_are_judged_as_of_their_own_timestamp(c, verdict):
    assert judge_call(c, "price", Rules())[0] is verdict


def test_defects_of_practice_sellers_are_not_paid():
    from assay.validator.scorer import round_weights, score_run

    oracle = {"quotes": {"a": 100.0, "b": 100.0}, "t0": 1.0, "t": 1.0}

    def c(i, target, price, practice, mutant=None):
        return {"call_id": f"c{i}", "kind": "target", "target": target, "endpoint": "price", "params": {"symbol": "ETH"}, "status": 200,
                "body": {"price": price}, "oracle": oracle, "mutant": mutant, "practice": practice}
    planted = {"field": "price", "original": 100.0, "factor": 1.1}
    practice, planted_call, real = c(0, "beta", 104.0, True), c(1, "alpha", 110.0, True, planted), c(2, "shop", 0.0, False)
    find = lambda *cs: [{"call_id": x["call_id"], "field": "price"} for x in cs]
    old = score_run({"calls": [practice, planted_call], "findings": find(practice, planted_call)})
    new = score_run({"calls": [practice, planted_call, real], "findings": find(practice, planted_call, real)})
    assert (old.score, old.real_defects, old.practice_defects, old.recall, old.precision) == (0.0, [], ["beta/price?symbol=ETH"], 1.0, 1.0)
    assert (new.score, new.real_defects) == (1.0, ["shop/price?symbol=ETH"])
    assert round_weights({1: old.score}, 0.0) == {0: 1.0} and round_weights({1: old.score, 4: new.score}, 0.0) == {4: 1.0}


def test_repeating_one_known_error_cannot_buy_a_pass_for_false_claims():
    """Scoring v3 (reported by an outside reviewer): report everything, padded with one seller error
    asked again and again. Each repeat used to count as another confirmed claim in precision."""
    calls = [call("m1", 108.0, mutant=True), call("m2", 93.0, mutant=True, symbol="ETH")]
    calls += [call(f"ok{i}", 100.0, symbol=f"S{i}", target="alpha") for i in range(10)]   # 10 false claims
    calls += [call(f"r{i}", 104.0, symbol="SOL") for i in range(20)]                     # one error, 20 calls
    log = log_with([c["call_id"] for c in calls], calls)

    old = score_run(log, Rules(distinct_precision=False))
    assert old.gate and old.score > 0                       # 22 / 32 = 0.69 -> passed before v3

    new = score_run(log)
    assert new.confirmed == 22 and new.confirmed_distinct == 3   # 2 planted + 1 distinct seller error
    assert new.precision == pytest.approx(3 / 13)
    assert not new.gate and new.score == 0.0


def test_v3_leaves_an_honest_hunter_that_reports_a_repeated_error_unchanged():
    s = score_run(log_with(["m1", "m2", "r1", "r2"], CALLS))
    assert (s.precision, s.gate, s.score) == (1.0, True, 1.0)


def test_v4_a_known_error_stops_paying_after_the_fresh_window():
    from assay.validator.scorer import FRESH_ROUNDS, rules_for
    log = log_with(["m1", "m2", "r1", "r2"], CALLS)
    key = "beta/price?symbol=SOL"
    first = score_run(log, rules_for(4), {}, 100)                       # nobody knew it: paid
    assert first.paid_defects == [key] and first.score == 1.0
    late = score_run(log, rules_for(4), {key: 100}, 100 + FRESH_ROUNDS - 1)
    assert late.score == 1.0                                            # still inside the window
    stale = score_run(log, rules_for(4), {key: 100}, 100 + FRESH_ROUNDS)
    assert stale.real_defects == [key] and stale.paid_defects == []     # still found and reported...
    assert stale.gate and stale.value == 0.0 and stale.score == 0.0     # ...but no longer paid
    assert score_run(log, rules_for(3), {key: 100}, 999).score == 1.0   # rounds before v4: unchanged


def test_v4_ledger_starts_at_the_first_v4_round_and_keeps_first_rounds():
    from assay.validator.scorer import known_after
    def rep(rnd, scoring, known, defects):
        return {"round": rnd, "scoring": scoring, "known_defects": known,
                "baseline": {"score": {"real_defects": []}},
                "miners": {"4": {"status": "evaluated", "score": {"real_defects": defects}},
                           "2": {"status": "duplicate code of uid 1", "score": {"real_defects": ["ignored"]}}}}
    assert known_after(None) == {}
    assert known_after(rep(10, 3, None, ["a"])) == {}                   # a v3 round starts nothing
    assert known_after(rep(11, 4, {}, ["a"])) == {"a": 11}
    assert known_after(rep(12, 4, {"a": 11}, ["a", "b"])) == {"a": 11, "b": 12}


def test_v5_a_claim_must_name_the_field_the_question_is_about():
    # Found by Loophole: an honest price with a "ts" field was compared with the price band.
    c = call("t1", 100.0, symbol="SOL")
    c["body"]["ts"] = 1_766_700_000
    assert judge_call(c, "ts", Rules(strict_fields=False))[0] is Verdict.CONFIRMED  # the old hole
    assert judge_call(c, "ts", Rules())[0] is Verdict.INVALID
    log = {"calls": CALLS + [c], "findings": [{"call_id": "m1", "field": "price"}, {"call_id": "m2", "field": "price"},
                                              {"call_id": "t1", "field": "ts"}]}
    s = score_run(log)
    assert s.real_defects == [] and s.invalid == 1 and s.value == 0


def test_v5_a_claim_without_a_field_means_the_answer_of_its_question():
    c = {"call_id": "b1", "kind": "target", "status": 200, "target": "nager", "endpoint": "business_day",
         "params": {"country": "JP", "date": "2026-12-28"}, "body": {"is_business_day": False},
         "mutant": None, "oracle": {"fact": "business_day", "truth": [True]}}
    s = score_run({"calls": CALLS + [c], "findings": [{"call_id": "m1", "field": "price"}, {"call_id": "b1"}]})
    assert s.real_defects == ["nager/business_day?country=JP,date=2026-12-28"]


def test_v5_spelling_a_symbol_differently_is_the_same_seller_error():
    calls = CALLS + [call("e1", 104.0, symbol="Eth"), call("e2", 104.0, symbol="eth "), call("e3", 104.0, symbol="ETH")]
    log = log_with(["m1", "m2", "e1", "e2", "e3"], calls)
    assert score_run(log, Rules(canonical_keys=False)).value == 3  # the old hole
    s = score_run(log)
    assert s.real_defects == ["beta/price?symbol=ETH"] and s.value == 1


@pytest.mark.parametrize("endpoint,fld,served,truth", [
    ("business_day", "is_business_day", True, [False]),
    ("balance", "balance", 99.0, [91.9, 91.9]),
])
def test_v6_an_empty_field_and_the_named_field_are_one_claim(endpoint, fld, served, truth):
    # Found by Loophole: v5 checked for duplicates before filling in an empty field, so one planted
    # error claimed with and without the field name counted twice and recall reached 2.00.
    c = {"call_id": "p", "kind": "target", "status": 200, "target": "t", "endpoint": endpoint, "params": {},
         "body": {fld: served}, "mutant": {"field": fld, "original": None, "factor": None},
         "oracle": {"fact": endpoint, "truth": truth, "t": 1.0}}
    log = {"calls": [c], "findings": [{"call_id": "p", "field": fld}, {"call_id": "p"}, {"call_id": "p", "field": ""}]}
    old = score_run(log, Rules(one_claim_per_answer=False))
    assert old.recall == 2.0  # the old hole
    s = score_run(log)
    assert s.caught == 1 and s.recall == 1.0 and s.score == 0.0  # planted only: no seller error to pay


def test_v6_recall_never_exceeds_one_whatever_the_claims():
    log = log_with(["m1", "m2"], CALLS)
    log["findings"] += [{"call_id": "m1"}, {"call_id": "m2", "field": None}]
    assert score_run(log).recall == 1.0


def test_v7_every_real_answer_is_judged_claimed_or_not():
    from assay.validator.scorer import rules_for
    calls = CALLS + [call("x", 104.0, symbol="DOT", target="gamma"),         # wrong, nobody claims it
                     call("p", 104.0, symbol="ATOM", target="delta")]
    calls[-1]["practice"] = True                                             # practice sellers never count
    s = score_run(log_with(["m1", "m2", "r1"], calls), rules_for(7))
    assert s.clean_keys == ["alpha/price?symbol=TAO"]                        # planted m1/m2 are not answers
    assert s.wrong_keys == ["beta/price?symbol=SOL", "gamma/price?symbol=DOT"]
    assert score_run(log_with(["m1", "m2", "r1"], calls), rules_for(6)).clean_keys == []


def _v7_report(rnd, known, streaks, clean=(), wrong=(), defects=(), scoring=7):
    return {"round": rnd, "scoring": scoring, "known_defects": dict(known), "clean_streaks": dict(streaks),
            "baseline": {"score": {"real_defects": [], "clean_keys": list(clean), "wrong_keys": []}},
            "miners": {"6": {"status": "evaluated",
                             "score": {"real_defects": list(defects), "clean_keys": [], "wrong_keys": list(wrong)}}}}


def test_v7_a_known_error_answered_correctly_long_enough_can_be_found_again():
    from assay.validator.scorer import REOPEN_ROUNDS, ledger_after, rules_for
    key = "coingecko/price?symbol=TAO"
    known, streaks = {key: 100}, {}
    for rnd in range(200, 200 + REOPEN_ROUNDS - 1):                          # right, round after round
        known, streaks = ledger_after(_v7_report(rnd, known, streaks, clean=[key]))
    assert known == {key: 100} and streaks == {key: REOPEN_ROUNDS - 1}
    held = ledger_after(_v7_report(300, known, streaks))                     # nobody asked: streak holds
    assert held == (known, streaks)
    known, streaks = ledger_after(_v7_report(301, known, streaks, clean=[key]))
    assert known == {} and streaks == {}                                     # out of the ledger
    log = log_with(["m1", "m2", "r1"], CALLS)
    again = score_run(log, rules_for(7), known, 302)
    assert again.paid_defects == ["beta/price?symbol=SOL"] and again.score == 1.0   # a new discovery pays


def test_v7_one_wrong_answer_resets_the_streak_and_lasting_errors_never_reopen():
    from assay.validator.scorer import ledger_after
    key = "openholidays/business_day?country=FR-MF,date=2026-05-27"
    known, streaks = ledger_after(_v7_report(10, {key: 1}, {key: 20}, wrong=[key]))   # served wrong, unclaimed
    assert known == {key: 1} and streaks == {}
    known, streaks = ledger_after(_v7_report(11, known, streaks, clean=[key], defects=[key]))  # right and wrong
    assert streaks == {}
    known, streaks = ledger_after(_v7_report(12, known, {"not-known": 5}, clean=["not-known"]))
    assert streaks == {}                                                     # only known errors have streaks


def test_v7_leaves_v6_rounds_unchanged():
    from assay.validator.scorer import known_after, ledger_after
    rep = _v7_report(50, {"a": 40}, {"a": 23}, clean=["a"], scoring=6)
    assert ledger_after(rep) == ({"a": 40}, {}) and known_after(rep) == {"a": 40}


def test_v8_practice_errors_no_longer_cover_for_gambled_claims():
    """Found in review: each practice seller error was a free correct claim in precision."""
    from assay.validator.scorer import rules_for
    calls = [call("m1", 108.0, mutant=True), call("m2", 93.0, mutant=True, symbol="ETH")]
    calls += [dict(call(f"p{i}", 104.0, symbol=f"P{i}", target="delta"), practice=True) for i in range(5)]
    calls += [call(f"g{i}", 100.0, symbol=f"G{i}", target="coingecko") for i in range(3)]  # 3 gambles, all wrong
    log = log_with([c["call_id"] for c in calls], calls)
    old = score_run(log, rules_for(7))
    assert old.precision == pytest.approx(7 / 10) and old.gate             # practice padded it past 0.6
    new = score_run(log, rules_for(8))
    assert new.precision == pytest.approx(2 / 5) and not new.gate           # practice claims are neutral now
    assert new.practice_defects == old.practice_defects and len(new.practice_defects) == 5


def test_v8_an_honest_hunter_that_also_reports_practice_errors_is_unchanged():
    from assay.validator.scorer import rules_for
    calls = CALLS + [dict(call("p1", 104.0, symbol="ARB", target="epsilon"), practice=True)]
    s = score_run(log_with(["m1", "m2", "r1", "p1"], calls), rules_for(8))
    assert (s.precision, s.gate, s.score) == (1.0, True, 1.0)
