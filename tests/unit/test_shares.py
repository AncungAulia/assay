"""Scoring v9 proposal: one share per new seller error, to the first gated run that found it."""

import pytest

from assay.validator.scorer import SHARE_WINDOW, Share, round_shares, share_weights

A, B, C = "coingecko/price?symbol=BTC", "nager/business_day?country=JP&date=2026-09-22", "rpc/balance?address=0x1"


def run(defects, gate=True):
    return {"score": {"gate": gate, "real_defects": list(defects)}}


def report(rnd=100, baseline=(), miners=None):
    ms = {}
    for uid, (first_seen, defects, *rest) in (miners or {}).items():
        ms[str(uid)] = {"status": "evaluated", "first_seen": first_seen, **run(defects, *(rest or [True]))}
    return {"round": rnd, "baseline": run(baseline), "miners": ms}


def holders(shares):
    return {s.key: s.holder for s in shares}


def test_a_new_error_is_one_share_for_the_first_committed_miner():
    r = report(miners={5: (900, [A]), 6: (800, [A, B])})
    assert holders(round_shares(r, known={})) == {A: 6, B: 6}      # uid 6 committed first


def test_what_the_free_baseline_finds_is_burned():
    r = report(baseline=[A], miners={5: (900, [A, B])})
    assert holders(round_shares(r, known={})) == {A: None, B: 5}


def test_a_known_error_earns_nothing():
    r = report(miners={5: (900, [A, B])})
    assert holders(round_shares(r, known={A: 90})) == {B: 5}


def test_owner_uids_hold_nothing_and_block_nobody():
    r = report(miners={1: (100, [A, C]), 5: (900, [A, B])})
    assert holders(round_shares(r, known={}, owner_uids={1})) == {A: 5, B: 5}   # C: only the owner saw it


def test_a_run_that_failed_the_gate_holds_nothing():
    r = report(miners={5: (100, [A], False), 6: (900, [A])})
    assert holders(round_shares(r, known={})) == {A: 6}


def test_duplicates_and_unevaluated_miners_are_ignored():
    r = report(miners={5: (900, [A])})
    r["miners"]["6"] = {"status": "duplicate code of uid 5", "first_seen": 1}
    assert holders(round_shares(r, known={})) == {A: 5}


def test_weights_are_shares_over_all_shares_paid_and_burned():
    shares = [Share(A, 100, None), Share(B, 100, 5), Share(C, 101, 6), Share("d", 101, 5)]
    assert share_weights(shares, 101) == {0: 0.25, 5: 0.5, 6: 0.25}


def test_a_share_earns_for_the_window_and_then_stops():
    shares = [Share(A, 100, 5)]
    assert share_weights(shares, 100 + SHARE_WINDOW - 1) == {5: 1.0}
    assert share_weights(shares, 100 + SHARE_WINDOW) == {0: 1.0}
    assert share_weights(shares, 99) == {0: 1.0}                 # no weight before the discovery


def test_no_shares_burns_everything():
    assert share_weights([], 100) == {0: 1.0}


def test_splitting_one_hunter_over_many_hotkeys_gains_nothing():
    one = report(miners={5: (100, [A, B])})
    split = report(miners={5: (100, [A, B]), 8: (101, [A, B]), 9: (102, [A, B])})
    assert holders(round_shares(one, {})) == holders(round_shares(split, {})) == {A: 5, B: 5}


@pytest.mark.parametrize("burned", [0, 3])
def test_weights_sum_to_one(burned):
    shares = [Share(f"b{i}", 100, None) for i in range(burned)] + [Share(A, 100, 5), Share(B, 100, 6)]
    assert sum(share_weights(shares, 100).values()) == pytest.approx(1.0)


MF = "openholidays/business_day?country=FR-MF,date="


def test_one_cause_is_one_share_split_between_its_dates():
    from assay.validator.scorer import share_group
    assert share_group(MF + "2026-05-27") == share_group(MF + "2027-05-28") == "openholidays/business_day?country=FR-MF"
    assert share_group(A) == A                                              # a price error keeps its symbol
    r = report(miners={6: (100, [MF + "2026-05-27", MF + "2026-05-28", MF + "2027-05-27", MF + "2027-05-28"])})
    shares = round_shares(r, known={})
    assert [s.worth for s in shares] == [0.25] * 4 and sum(s.worth for s in shares) == 1.0


def test_dates_of_one_cause_found_by_two_miners_split_the_share():
    r = report(miners={5: (100, [MF + "2026-05-27"]), 6: (200, [MF + "2026-05-28"])})
    assert {(s.holder, s.worth) for s in round_shares(r, known={})} == {(5, 0.5), (6, 0.5)}


def test_handing_in_one_date_per_round_gains_nothing():
    from assay.validator.scorer import share_group
    first = round_shares(report(rnd=100, miners={6: (100, [MF + "2026-05-27"])}), known={})
    later = round_shares(report(rnd=101, miners={6: (100, [MF + "2026-05-28"])}), known={MF + "2026-05-27": 100},
                         earning_groups={share_group(s.key) for s in first})
    assert [s.worth for s in first] == [1.0] and later == []
    assert share_weights(first + later, 101) == {6: 1.0}                    # the same weight as handing in all at once
