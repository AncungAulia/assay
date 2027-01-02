"""Scoring v9 in the validator: shares are carried from the previous report and become the weights."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from assay.validator import main as m

OWNER = next(iter(m.OWNER_COLDKEYS))


def test_v9_round_pays_new_errors_as_shares_and_carries_the_old_ones(tmp_path, monkeypatch):
    (tmp_path / "rounds").mkdir()
    prev = {"round": 9, "scoring": 9, "known_defects": {}, "baseline": {"score": {"real_defects": []}}, "miners": {},
            "shares": [{"key": "earlier", "round": 9, "holder": 6, "worth": 1.0}]}
    (tmp_path / "rounds" / "9.json").write_text(json.dumps(prev))
    monkeypatch.setattr(m, "V9_FROM_ROUND", 1)

    v = object.__new__(m.Validator)
    v.s = SimpleNamespace(netuid=743, round_blocks=360, max_hunters=30, spec_version=9, evidence_dir="", world="live")
    v.state, v.wallet = tmp_path, None
    seen = {4: 10, 5: 20, 7: 30}   # uid 4 is the owner's hunter and committed first

    async def read_submissions(client, block):
        return {u: m.Submission(f"hk{u}", m.HunterRef(1, "o", f"r{u}", "a" * 40), b, OWNER if u == 4 else "")
                for u, b in seen.items()}

    found = {"baseline": ["free"], "uid4": ["free", "a", "b"], "uid5": ["a", "free"], "uid7": ["b", "c"]}

    def evaluate(label, path, exam, seed, known=None, rnd=None, scoring=6):
        return {"score": {"score": 1.0, "gate": True, "real_defects": found[label]}}

    async def nothing(*a, **k):
        return None

    set_calls = []

    async def set_weights(client, wallet, netuid, weights, **k):
        set_calls.append(weights)

    v.read_submissions, v.evaluate, v._admin, v._evidence = read_submissions, evaluate, (lambda *a: {}), nothing
    monkeypatch.setattr(m, "fetch", lambda ref, d: SimpleNamespace(fingerprint=ref.repo, path=Path("x")))
    monkeypatch.setattr(m, "set_weights", set_weights)

    class Client:
        async def block(self):
            return 10 * 360 + 5

        async def block_info(self, b):
            return SimpleNamespace(hash="0x" + "33" * 32)

    report = asyncio.run(v.run_round(Client()))
    assert report["scoring"] == 9 and report["owner_uids"] == [4]
    holders = {s["key"]: s["holder"] for s in report["shares"]}
    # free: the baseline found it -> burned; a: uid 5 (the owner's uid 4 is left out); b: uid 7; c: uid 7
    assert holders == {"earlier": 6, "free": None, "a": 5, "b": 7, "c": 7}
    assert report["weights"] == {0: 0.2, 5: 0.2, 6: 0.2, 7: 0.4}
    assert set_calls == [report["weights"]]
