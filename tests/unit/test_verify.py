import json

from assay.protocol import exam_seed, mutation_for
from assay.validator.scorer import round_weights, score_run
from assay.verify import main, verify_round

QUOTES = {"ex1": 100.0, "ex2": 100.1, "ex3": 99.95}
NETUID, ROUND, HASH = 743, 24247, "0x" + "ab" * 32
SEED = exam_seed(NETUID, ROUND, HASH)


def run_calls(run: str, n: int = 16, wrong: tuple[int, ...] = (), seed: str = SEED) -> list[dict]:
    """n target calls; mutants exactly where the seed puts them; `wrong` calls are real seller defects."""
    calls = []
    for i in range(n):
        f = mutation_for(seed, i)
        price = 104.0 if i in wrong else 100.0
        mutant = None
        if f is not None:
            mutant, price = {"field": "price", "original": price, "factor": f}, round(price * f, 6)
        calls.append({"call_id": f"{run}-{i}", "index": i, "kind": "target", "target": "beta", "endpoint": "price",
                      "params": {"symbol": f"S{i}"}, "status": 200, "body": {"price": price},
                      "mutant": mutant, "oracle": {"quotes": QUOTES}, "practice": False})
    return calls


def write_log(d, run: str, calls: list[dict], findings: list[str]) -> dict:
    log = {"calls": calls, "findings": [{"call_id": c, "field": "price", "note": ""} for c in findings]}
    with (d / f"{run}.jsonl").open("w") as f:
        f.write(json.dumps({"type": "start", "miner": run}) + "\n")
        for c in calls:
            f.write(json.dumps({"type": "call", **c}) + "\n")
        f.write(json.dumps({"type": "findings", "findings": log["findings"]}) + "\n")
    return log


def make_round(d):
    """Baseline sees the mutants only; uid 4 also reports two real defects; uid 3 sprays."""
    base_calls, good_calls, spray_calls = run_calls("b"), run_calls("g", wrong=(1, 2)), run_calls("s")
    mut = lambda cs: [c["call_id"] for c in cs if c["mutant"]]  # noqa: E731
    logs = {
        "b": write_log(d, "b", base_calls, mut(base_calls)),
        "g": write_log(d, "g", good_calls, mut(good_calls) + ["g-1", "g-2"]),
        "s": write_log(d, "s", spray_calls, [c["call_id"] for c in spray_calls]),
    }
    sc = {k: score_run(v).score for k, v in logs.items()}
    weights = round_weights({3: sc["s"], 4: sc["g"]}, sc["b"], {3: 10, 4: 20})
    return {
        "round": ROUND, "exam": {"start_block": ROUND * 360, "start_block_hash": HASH, "seed": SEED},
        "baseline": {"run": "b", "score": {"score": sc["b"]}},
        "miners": {"2": {"status": "duplicate code of uid 4", "first_seen": 30},
                   "3": {"status": "evaluated", "run": "s", "first_seen": 10, "score": {"score": sc["s"]}},
                   "4": {"status": "evaluated", "run": "g", "first_seen": 20, "score": {"score": sc["g"]}}},
        "weights": {str(k): v for k, v in weights.items()},
    }


def test_honest_round_matches(tmp_path):
    report = make_round(tmp_path)
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MATCH", notes
    assert report["weights"] == {"4": 1.0}


def test_wrong_seed_is_caught(tmp_path):
    report = make_round(tmp_path)
    report["exam"]["start_block_hash"] = "0x" + "cd" * 32
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MISMATCH" and "seed" in notes[0]


def test_inflated_score_is_caught(tmp_path):
    report = make_round(tmp_path)
    report["miners"]["3"]["score"]["score"] = 5.0
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MISMATCH" and "uid3" in notes[-1]


def test_changed_weights_are_caught(tmp_path):
    report = make_round(tmp_path)
    report["weights"] = {"3": 1.0}
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MISMATCH" and "weights" in notes[-1]


def test_mutant_off_the_seed_is_caught(tmp_path):
    report = make_round(tmp_path)
    other = run_calls("g", wrong=(1, 2), seed="not-the-round-seed")  # mutants planted with another seed
    write_log(tmp_path, "g", other, [c["call_id"] for c in other if c["mutant"]])
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MISMATCH" and "seed did not produce" in notes[-1]


def test_cli_folder(tmp_path, capsys):
    rounds = tmp_path / "rounds"
    rounds.mkdir()
    (rounds / f"{ROUND}.json").write_text(json.dumps(make_round(tmp_path)))
    assert main([str(rounds), "--logs", str(tmp_path)]) == 0
    assert "1/1 rounds MATCH, 0 MISMATCH" in capsys.readouterr().out


def test_parallel_calls_logged_out_of_order_still_match(tmp_path):
    report = make_round(tmp_path)
    calls = run_calls("g", wrong=(1, 2))
    calls[0], calls[1] = calls[1], calls[0]  # two parallel requests logged in the other order
    calls[7], calls[8] = calls[8], calls[7]
    write_log(tmp_path, "g", calls, [c["call_id"] for c in calls if c["mutant"]] + ["g-1", "g-2"])
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MATCH", notes


def test_tampered_mutant_value_is_caught(tmp_path):
    report = make_round(tmp_path)
    calls = run_calls("g", wrong=(1, 2))
    m = next(c for c in calls if c["mutant"])
    m["body"]["price"] = 250.0  # served something other than original x factor
    write_log(tmp_path, "g", calls, [c["call_id"] for c in calls if c["mutant"]] + ["g-1", "g-2"])
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "MISMATCH" and "not original" in notes[-1]


def test_missing_log_is_incomplete_not_mismatch(tmp_path):
    report = make_round(tmp_path)
    (tmp_path / "s.jsonl").unlink()
    status, notes = verify_round(report, tmp_path, NETUID)
    assert status == "INCOMPLETE" and "not found" in notes[-1]


def test_reports_before_scoring_v3_are_rescored_with_the_old_precision(tmp_path):
    from assay.validator.scorer import Rules, score_run
    calls = [{"call_id": f"r{i}", "kind": "target", "status": 200, "target": "beta", "endpoint": "price",
              "params": {"symbol": "SOL"}, "body": {"price": 104.0}, "mutant": None,
              "oracle": {"quotes": {"ex1": 100.0, "ex2": 100.1, "ex3": 99.95}}} for i in range(3)]
    calls.append({**calls[0], "call_id": "ok", "params": {"symbol": "TAO"}, "body": {"price": 100.0}})
    log = {"calls": calls, "findings": [{"call_id": c["call_id"], "field": "price"} for c in calls]}
    assert score_run(log, Rules(distinct_precision=False)).precision == 0.75
    assert score_run(log).precision == 0.5


def test_v4_known_defects_must_follow_from_the_previous_round(tmp_path):
    from assay.verify import MISMATCH, verify_round
    prev = {"round": 5, "scoring": 4, "known_defects": {}, "baseline": {"score": {"real_defects": ["x"]}}, "miners": {}}
    report = {"round": 6, "scoring": 4, "known_defects": {}, "exam": {"seed": "s", "start_block_hash": "0x1", "start_block": 1}}
    import assay.verify as v
    orig = v.exam_seed
    v.exam_seed = lambda *a: "s"
    try:
        status, notes = verify_round(report, tmp_path, 743, prev)
    finally:
        v.exam_seed = orig
    assert status == MISMATCH and "do not follow" in notes[0]


def test_v7_clean_streaks_must_follow_from_the_previous_round(tmp_path):
    from assay.verify import MISMATCH, verify_round
    prev = {"round": 5, "scoring": 7, "known_defects": {"k": 1}, "clean_streaks": {"k": 3},
            "baseline": {"score": {"real_defects": [], "clean_keys": ["k"], "wrong_keys": []}}, "miners": {}}
    report = {"round": 6, "scoring": 7, "known_defects": {"k": 1}, "clean_streaks": {"k": 9},
              "exam": {"seed": "s", "start_block_hash": "0x1", "start_block": 1}}
    import assay.verify as v
    orig = v.exam_seed
    v.exam_seed = lambda *a: "s"
    try:
        status, notes = verify_round(report, tmp_path, 743, prev)
    finally:
        v.exam_seed = orig
    assert status == MISMATCH and "clean streaks" in notes[0] and "'k': 4" in notes[0]


def test_v8_owner_uids_are_scored_but_never_weighted(tmp_path):
    from assay.validator.scorer import round_weights
    scores = {4: 2.0, 6: 1.5}
    owner = {4}
    assert round_weights(scores, 1.0) == {4: 1.0}                           # before v8 the owner's hunter won
    assert round_weights({u: s for u, s in scores.items() if u not in owner}, 1.0) == {6: 1.0}
