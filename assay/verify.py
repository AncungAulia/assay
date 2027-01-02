"""Recompute a validator round from its published files and check it matches.

    python -m assay.verify ROUND.json --logs DIR [--netuid 743]
    python -m assay.verify DIR_OF_ROUNDS --logs DIR      (every round in the folder)
    python -m assay.verify DIR_OF_ROUNDS --logs DIR --network test   (also read each block hash from the chain)

For each round report (written by the validator to STATE_DIR/rounds/<round>.json)
and the proxy logs of its runs (STATE_DIR/proxy/<run>.jsonl, plain or .gz):

1. seed     the exam seed is sha256 of the netuid, round and the hash of the round's
            first block (`protocol.exam_seed`); anyone can look that hash up on chain
2. mutants  every planted error comes from the seed (see `check_mutants`)
3. scores   each run is rescored from its log with the validator's scorer
4. weights  the round's weights follow from those scores with the real weight rule

Prints MATCH, MISMATCH or INCOMPLETE (a needed file is missing) per round, with the reason.
Exit code 1 if any round mismatches.
Needs nothing but this repository and no keys. With --network it also reads each round's first block
hash from the chain, so the seed is tied to the chain and not only to the report.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
from pathlib import Path

from .protocol import exam_seed, mutation_for
from .validator.scorer import (ledger_after, round_shares, round_weights, rules_for, score_run, share_group, share_records,
                               share_weights, shares_after)


def read_log(logs: Path, run: str) -> dict | None:
    """Rebuild the run log ({calls, findings}) the validator scored, from the proxy's jsonl."""
    for p in (logs / f"{run}.jsonl", logs / f"{run}.jsonl.gz"):
        if p.exists():
            opener = gzip.open if p.suffix == ".gz" else open
            calls, findings = [], []
            with opener(p, "rt") as f:
                for line in f:
                    rec = json.loads(line)
                    if rec.get("type") == "call":
                        calls.append({k: v for k, v in rec.items() if k != "type"})
                    elif rec.get("type") == "findings":
                        findings = rec.get("findings") or []
            return {"calls": calls, "findings": findings}
    return None


def check_mutants(log: dict, seed: str) -> str | None:
    """Every planted error must come from the seed.

    The proxy plants on the n-th target call of a run (``protocol.mutation_for``). Hunters may call in
    parallel, so the log's order can differ slightly from that n; instead each planted price error is
    matched by its factor, which the seed alone determines (3-15%, to 16 digits): it must be the factor of
    one of this run's slots, each slot used once, and the served value must be original x factor.
    Planted yes/no flips carry no factor, so they are only counted: never more planted errors than slots.
    """
    targets = [c for c in log["calls"] if c.get("kind") == "target"]
    slots = {round(f, 15): j for j in range(len(targets)) if (f := mutation_for(seed, j)) is not None}
    used: set[int] = set()
    planted = 0
    for c in targets:
        m = c.get("mutant")
        if m is None:
            continue
        planted += 1
        f = m.get("factor")
        if f is None:
            continue
        j = slots.get(round(f, 15))
        if j is None or j in used:
            return f"call {c['call_id']} carries a planted factor {f} the seed did not produce for this run"
        used.add(j)
        served = (c.get("body") or {}).get(m.get("field"))
        if not isinstance(served, (int, float)) or not math.isclose(served, round(m["original"] * f, 6), rel_tol=1e-9):
            return f"call {c['call_id']} serves {served}, not original {m.get('original')} x {f}"
    if planted > len(slots):
        return f"{planted} planted errors but the seed picks only {len(slots)} slots"
    return None


MATCH, MISMATCH, INCOMPLETE = "MATCH", "MISMATCH", "INCOMPLETE"


def verify_round(report: dict, logs: Path, netuid: int, previous: dict | None = None) -> tuple[str, list[str]]:
    """MATCH, MISMATCH (recomputed something different) or INCOMPLETE (a file needed to check is missing)."""
    notes: list[str] = []
    ex = report.get("exam") or {}
    seed = ex.get("seed")
    if not seed or not ex.get("start_block_hash"):
        return INCOMPLETE, ["report has no exam seed or start block hash (written before reports recorded it)"]
    want = exam_seed(netuid, int(report["round"]), ex["start_block_hash"])
    if want != seed:
        return MISMATCH, [f"seed {seed[:12]}… is not sha256 of block {ex.get('start_block')} hash (expected {want[:12]}…)"]

    scoring = report.get("scoring", 2)
    known = None
    if scoring >= 4:
        known = report.get("known_defects") or {}
        if previous is not None:
            want, want_streaks = ledger_after(previous)
            if want != known:
                return MISMATCH, [f"known defects {known} do not follow from round {previous.get('round')} (expected {want})"]
            streaks = report.get("clean_streaks") or {}
            if scoring >= 7 and want_streaks != streaks:
                return MISMATCH, [f"clean streaks {streaks} do not follow from round {previous.get('round')} (expected {want_streaks})"]
        else:
            notes.append("known defects taken from the report (previous round not given)")
    runs = {"baseline": report.get("baseline") or {}}
    runs.update({f"uid{u}": m for u, m in (report.get("miners") or {}).items() if m.get("status") == "evaluated"})
    scores: dict[int, float] = {}
    baseline = None
    for label, entry in runs.items():
        log = read_log(logs, entry.get("run", ""))
        if log is None:
            return INCOMPLETE, [f"{label}: proxy log {entry.get('run')} not found"]
        bad = check_mutants(log, seed)
        if bad:
            return MISMATCH, [f"{label}: {bad}"]
        run = score_run(log, rules_for(scoring), known, int(report["round"]))
        got = run.score
        reported = (entry.get("score") or {}).get("score")
        if reported is None or not math.isclose(got, reported, rel_tol=1e-9, abs_tol=1e-12):
            return MISMATCH, [f"{label}: rescored {got} but the report says {reported}"]
        if scoring >= 9:  # shares follow from the gate and the errors found, so those must match too
            said = entry.get("score") or {}
            if bool(said.get("gate")) != run.gate or sorted(said.get("real_defects") or []) != sorted(run.real_defects):
                return MISMATCH, [f"{label}: rescored gate/errors {run.gate} {run.real_defects} differ from the report"]
        if label == "baseline":
            baseline = got
        else:
            scores[int(label[3:])] = got
        notes.append(f"{label}={got:g}")

    first_seen = {int(u): m.get("first_seen") if m.get("first_seen") is not None else 2**62
                  for u, m in (report.get("miners") or {}).items()}
    if scoring >= 8:  # the owner's hunters are scored but never weighted
        owner = {int(u) for u in report.get("owner_uids") or []}
        scores = {u: s for u, s in scores.items() if u not in owner}
    if scoring >= 9:
        rnd = int(report["round"])
        if previous is not None:
            carried = shares_after(previous, rnd)
        else:
            carried = shares_after({**report, "scoring": 9}, rnd)
            carried = [s for s in carried if s.round < rnd]
            notes.append("earlier shares taken from the report (previous round not given)")
        shares = carried + round_shares(report, known or {}, {int(u) for u in report.get("owner_uids") or []},
                                        {share_group(s.key) for s in carried})
        if share_records(shares) != (report.get("shares") or []):
            return MISMATCH, notes + [f"shares recomputed {share_records(shares)} but the report says {report.get('shares')}"]
        weights = share_weights(shares, rnd)
    else:
        weights = round_weights(scores, baseline or 0.0, {u: first_seen.get(u, 2**62) for u in scores})
    reported_w = {int(k): float(v) for k, v in (report.get("weights") or {}).items()}
    if weights != reported_w:
        return MISMATCH, notes + [f"weights recomputed {weights} but the report says {reported_w}"]
    notes.append(f"weights {weights}")
    return MATCH, notes


async def chain_hashes(network: str, blocks: list[int]) -> dict[int, str | None]:
    import bittensor as bt  # only needed for the optional chain check
    out: dict[int, str | None] = {}
    async with bt.Subtensor(network) as client:
        for b in blocks:
            info = await client.block_info(b)
            out[b] = info.hash.lower() if info is not None and info.hash else None
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("rounds", type=Path, help="a round report .json, or a folder of them")
    ap.add_argument("--logs", type=Path, required=True, help="folder with the proxy run logs (<run>.jsonl[.gz])")
    ap.add_argument("--netuid", type=int, default=743)
    ap.add_argument("--network", help="also check each round's block hash on this chain (e.g. test, finney)")
    a = ap.parse_args(argv)
    files = sorted(a.rounds.glob("*.json"), key=lambda p: (len(p.stem), p.stem)) if a.rounds.is_dir() else [a.rounds]
    reports = [json.loads(p.read_text()) for p in files]
    onchain: dict[int, str | None] = {}
    if a.network:
        import asyncio
        blocks = [r["exam"]["start_block"] for r in reports if (r.get("exam") or {}).get("start_block") is not None]
        onchain = asyncio.run(chain_hashes(a.network, blocks))
    count = {MATCH: 0, MISMATCH: 0, INCOMPLETE: 0}
    for i, report in enumerate(reports):
        status, notes = verify_round(report, a.logs, a.netuid, reports[i - 1] if i else None)
        ex = report.get("exam") or {}
        if a.network and status == MATCH:
            got = onchain.get(ex.get("start_block"))
            if got is None:
                status, notes = INCOMPLETE, notes + [f"block {ex.get('start_block')} not found on {a.network}"]
            elif got != str(ex.get("start_block_hash", "")).lower():
                status, notes = MISMATCH, notes + [f"block {ex['start_block']} hash on chain is {got[:12]}…, not the report's"]
            else:
                notes.append(f"block {ex['start_block']} hash matches {a.network}")
        count[status] += 1
        print(f"round {report.get('round')}: {status}  " + "; ".join(notes))
    print(f"{count[MATCH]}/{len(files)} rounds MATCH, {count[MISMATCH]} MISMATCH, {count[INCOMPLETE]} INCOMPLETE")
    return 1 if count[MISMATCH] else 0


if __name__ == "__main__":
    sys.exit(main())
