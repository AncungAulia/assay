"""Summarise the validator's published rounds and verify each one.

    python scripts/rounds_summary.py [evidence/testnet-743]

Reads <dir>/rounds/*.json and <dir>/proxy/*.jsonl.gz, runs `assay.verify` on every
round (offline), and writes <dir>/ROUNDS.md.
"""

from __future__ import annotations

import collections
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from assay.verify import MATCH, MISMATCH, INCOMPLETE, verify_round  # noqa: E402

SCORING_V2 = 24187  # docs/SCORING_CHANGES.md


def main() -> None:
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "evidence" / "testnet-743"
    reports = sorted((json.loads(p.read_text()) for p in (base / "rounds").glob("*.json")), key=lambda r: int(r["round"]))
    if not reports:
        raise SystemExit("no rounds")
    nums = [int(r["round"]) for r in reports]
    gaps = [(a, b) for a, b in zip(nums, nums[1:]) if b != a + 1]
    status = collections.Counter()
    rows = []
    for r in reports:
        st, notes = verify_round(r, base / "proxy", 743)
        status[st] += 1
        w = r.get("weights") or {}
        champ = max(w, key=w.get) if w else "?"
        base_s = ((r.get("baseline") or {}).get("score") or {}).get("score")
        miners = r.get("miners") or {}
        cs = ((miners.get(champ) or {}).get("score") or {})
        rows.append((int(r["round"]), r.get("block"), champ, base_s, cs.get("score"), bool(r.get("weights_set")), st,
                     notes[-1] if st != MATCH else ""))
    v2 = [r for r in reports if int(r["round"]) >= SCORING_V2]
    champs = collections.Counter(str(max((r.get("weights") or {"?": 1}), key=(r.get("weights") or {"?": 1}).get)) for r in v2)
    found = collections.Counter()
    dup = gated = 0
    for r in v2:
        for u, m in (r.get("miners") or {}).items():
            sc = m.get("score") or {}
            if str((r.get("weights") or {}).get(u)) == "1.0":
                found.update(sc.get("real_defects") or [])
            dup += str(m.get("status", "")).startswith("duplicate code")
            gated += m.get("status") == "evaluated" and not sc.get("gate")

    L = [
        "# Testnet rounds (netuid 743)",
        "",
        f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} by `python scripts/rounds_summary.py` from the "
        "validator's own round reports (`rounds/`) and the proxy logs of every run (`proxy/`).",
        "",
        "Check any of it yourself, offline, with only this repository:",
        "",
        "```",
        "python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy",
        "python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy --network test   # also checks block hashes on chain",
        "```",
        "",
        "## Summary",
        "",
        f"- Rounds {nums[0]} to {nums[-1]} ({len(nums)} rounds, about 72 minutes each), "
        + ("no gaps." if not gaps else f"gaps: {gaps}."),
        f"- Weights set on chain in {sum(1 for x in rows if x[5])} of {len(rows)} rounds.",
        f"- Recomputed from the published files: **{status[MATCH]} MATCH, {status[MISMATCH]} MISMATCH, {status[INCOMPLETE]} INCOMPLETE** "
        "(incomplete = a file needed for the check is missing; see the table).",
        f"- Since scoring v2 (round {SCORING_V2}, only third-party errors are paid): {len(v2)} rounds, champion "
        + ", ".join(("burned (no miner earned a score)" if u == "0" else f"uid {u}") + f" in {n}" for u, n in champs.most_common()) + ".",
        f"- Third-party errors the champion reported in those rounds: "
        + ", ".join(f"`{k}` ({n} rounds)" for k, n in found.most_common()) + ".",
        f"- Code-copy rejections by the AST fingerprint: {dup} miner-rounds. Miners stopped by the recall/precision gate: {gated} miner-rounds.",
        "- Miners: uid 1 to 4 are run by the subnet owner (an honest hunter, a renamed copy, a spammer and the blind-test hunter). "
        "uid 5, 6 and 7 are outside miners, each with its own open-source hunter written from the public guide "
        "(from rounds 24287, 24353 and 24411). From scoring v8 (round 24453) the owner's uids are scored but never weighted.",
        "",
        "## Every round",
        "",
        "| Round | Block | Champion uid | Baseline score | Champion score | Weights set | Verify | Note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for rnd, blk, ch, b, c, ws, st, note in rows:
        fmt = lambda x: "–" if x is None else f"{x:g}"  # noqa: E731
        L.append(f"| {rnd} | {blk} | {ch} | {fmt(b)} | {fmt(c) if ch != '0' else 'burned'} | {'yes' if ws else 'no'} | {st} | {note} |")
    (base / "ROUNDS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:22]))


if __name__ == "__main__":
    main()
