"""At most `max_hunters` distinct hunters run in a round, earliest commitment first."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

from assay.validator import main as m


def test_hunters_over_the_limit_wait_and_earliest_run_first(tmp_path, monkeypatch):
    v = object.__new__(m.Validator)
    v.s = SimpleNamespace(netuid=743, round_blocks=360, max_hunters=2, spec_version=2, evidence_dir="", world="live")
    v.state, v.wallet = tmp_path, None

    # uid 5 committed first, then 3, then 4; all before the round's seed block
    seen = {5: 10, 3: 20, 4: 30}

    async def read_submissions(client, block):
        return {u: m.Submission(f"hk{u}", m.HunterRef(1, "o", f"r{u}", "a" * 40), b) for u, b in seen.items()}

    ran = []

    def evaluate(label, path, exam, seed, known=None, rnd=None, scoring=6):
        ran.append(label)
        return {"score": {"score": 1.0}}

    v.read_submissions = read_submissions
    v.evaluate = evaluate
    v._admin = lambda *a: {}

    async def no_evidence(*a):
        return None

    v._evidence = no_evidence

    monkeypatch.setattr(m, "fetch", lambda ref, d: SimpleNamespace(fingerprint=ref.repo, path=Path("x")))
    monkeypatch.setattr(m, "round_weights", lambda scores, base, seen: {})

    async def set_weights(*a, **k):
        return None

    monkeypatch.setattr(m, "set_weights", set_weights)

    class Client:
        async def block(self):
            return 400

        async def block_info(self, b):
            return SimpleNamespace(hash="0x" + "11" * 32)

    report = asyncio.run(v.run_round(Client()))
    assert ran == ["baseline", "uid5", "uid3"]
    assert "over the limit of 2" in report["miners"][4]["status"]
