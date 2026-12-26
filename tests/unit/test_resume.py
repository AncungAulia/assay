import json

from assay.validator.main import resume


def write(d, rnd, **report):
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{rnd}.json").write_text(json.dumps({"round": rnd, **report}))


def test_fresh_round_runs(tmp_path):
    assert resume(tmp_path / "rounds", 10) == (None, None)


def test_finished_round_is_not_rerun(tmp_path):
    write(tmp_path, 10, weights={"1": 1.0}, weights_set=True)
    assert resume(tmp_path, 10) == (10, None)


def test_refused_weights_are_retried_not_reevaluated(tmp_path):
    write(tmp_path, 10, weights={"1": 1.0}, weights_set=False)
    last, pending = resume(tmp_path, 10)
    assert last == 10 and pending["weights"] == {1: 1.0}  # uids back to int for set_weights


def test_older_round_report_does_not_block_a_new_round(tmp_path):
    write(tmp_path, 9, weights={"1": 1.0}, weights_set=True)
    assert resume(tmp_path, 10) == (None, None)


def test_corrupt_report_is_ignored(tmp_path):
    tmp_path.joinpath("10.json").write_text("{not json")
    assert resume(tmp_path, 10) == (None, None)
