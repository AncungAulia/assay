"""Scoring v4: the validator carries the known-defect ledger from the previous saved round report."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from assay.validator import main as m


def test_round_report_carries_the_ledger_and_passes_it_to_scoring(tmp_path, monkeypatch):
    (tmp_path / "rounds").mkdir()
    prev = {"round": 9, "scoring": 4, "known_defects": {"old": 3},
            "baseline": {"score": {"real_defects": []}},
            "miners": {"4": {"status": "evaluated", "score": {"real_defects": ["old", "new"]}}}}
    (tmp_path / "rounds" / "9.json").write_text(json.dumps(prev))
    (tmp_path / "rounds" / "3.json").write_text("{}")  # older reports are ignored

    v = object.__new__(m.Validator)
    v.s = SimpleNamespace(netuid=743, round_blocks=360, max_hunters=30, spec_version=4, evidence_dir="", world="live")
    v.state, v.wallet = tmp_path, None
    seen = []

    async def read_submissions(client, block):
        return {}

    def evaluate(label, path, exam, seed, known=None, rnd=None, scoring=6):
        seen.append((label, known, rnd))
        return {"score": {"score": 0.0}}

    async def nothing(*a, **k):
        return None

    v.read_submissions, v.evaluate, v._admin, v._evidence = read_submissions, evaluate, (lambda *a: {}), nothing
    monkeypatch.setattr(m, "set_weights", nothing)
    v._save_report = lambda report: seen.append(("saved", report))

    class Client:
        async def block(self):
            return 10 * 360 + 5

        async def block_info(self, b):
            return SimpleNamespace(hash="0x" + "22" * 32)

    asyncio.run(v.run_round(Client()))
    assert seen[0] == ("baseline", {"old": 3, "new": 9}, 10)
    report = seen[-1][1]
    assert report["scoring"] >= 4 and report["known_defects"] == {"old": 3, "new": 9}
