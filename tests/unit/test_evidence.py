"""Evidence snapshots: what a judge reads must match the chain and the right round."""

import asyncio
import json
import os
from types import SimpleNamespace as NS

from assay.evidence import latest_round_report, snapshot

REPORT = {"round": 10, "block": 3600, "baseline": {"score": {"score": 0.0, "recall": 1.0, "precision": 1.0}},
          "miners": {"1": {"hotkey": "5M1", "status": "evaluated", "calls": 396,
                           "score": {"score": 0.0, "recall": 1.0, "precision": 1.0, "real_defects": [], "practice_defects": ["beta/price"]}},
                     "2": {"hotkey": "5M2", "status": "duplicate code of uid 1"},
                     "4": {"hotkey": "5M4", "status": "evaluated", "calls": 328, "stderr_tail": "not for judges",
                           "score": {"score": 2.0, "recall": 1.0, "precision": 1.0, "real_defects": ["nager/a", "nager/b"]}}},
          "weights": {"4": 1.0}, "weights_set": True, "weights_tx": {"extrinsic_id": "3610-0006", "block_hash": "0xabc"}}


def save(state, rnd, **change):
    (state / "rounds").mkdir(exist_ok=True)
    path = state / "rounds" / f"{rnd}.json"
    path.write_text(json.dumps({**REPORT, "round": rnd, **change}))
    return path


class Chain:
    network = "test"

    def __init__(self, pending=None):
        neuron = lambda uid, hk: NS(uid=uid, hotkey=hk, coldkey="5C", validator_permit=uid == 0, total_stake=1, incentive=0.0, dividends=0.0,
                                    emission=0, last_update=3600, block_at_registration=1)
        self.mg = NS(neurons=[neuron(0, "5V"), neuron(4, "5M4")], name="Assay", tempo=360, owner_hotkey="5V", num_uids=2)
        self.subnets, self.pending = NS(metagraph=self.metagraph), pending

    async def metagraph(self, netuid, commitments):
        return self.mg

    async def block(self):
        return 3611

    async def read(self, what, netuid, hotkey_ss58=None):
        if what == "channel_commitment":
            return NS(data="as1:10:o/r@" + "a" * 40, block=3000, fields=[], revealed=[]) if hotkey_ss58 == "5M4" else None
        return {0: {4: 1.0}} if what == "weights" else self.pending


def snap(state, out, **kw):
    return json.loads(asyncio.run(snapshot(Chain(**kw), 743, state, out, "5V", "t")).read_text())


def test_latest_round_is_the_highest_number_not_the_newest_file(tmp_path):
    save(tmp_path, 10)
    old = save(tmp_path, 9)  # written later, e.g. copied from the server
    os.utime(old, (2e9, 2e9))
    assert latest_round_report(tmp_path)["round"] == 10


def test_no_round_yet(tmp_path):
    assert latest_round_report(tmp_path) is None


def test_snapshot_holds_scores_real_errors_chain_weights_and_commitments(tmp_path):
    save(tmp_path, 10)
    d = snap(tmp_path, tmp_path / "ev")
    assert (d["block"], d["netuid"], d["weights"]) == (3611, 743, {"0": {"4": 1.0}})
    assert d["commitments"]["4"]["commit_block"] == 3000 and "0" not in d["commitments"]
    m = d["validator_round"]["miners"]
    assert m["4"]["score"] == 2.0 and m["4"]["real_defects"] == ["nager/a", "nager/b"]
    assert m["1"]["practice_defects"] == ["beta/price"] and m["2"] == {"hotkey": "5M2", "status": "duplicate code of uid 1"}
    assert "not for judges" not in json.dumps(d)


def test_index_gets_one_row_per_snapshot_under_one_header(tmp_path):
    save(tmp_path, 10)
    snap(tmp_path, tmp_path / "ev", pending={5: [{"hotkey": "5V", "commit_block": 3610, "reveal_round": 1, "reveals_at": None}]})
    save(tmp_path, 11, weights_set=False, weights_tx=None)
    snap(tmp_path, tmp_path / "ev")
    text = (tmp_path / "ev" / "INDEX.md").read_text()
    rows = [x for x in text.splitlines() if x.startswith("| [")]
    assert text.count("# Evidence log") == 1 and len(rows) == 2
    assert "3610-0006" in rows[0] and rows[0].endswith("| 1 |") and "not set" in rows[1]
