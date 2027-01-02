"""Replay the scoring v9 proposal (one share per new seller error) over every recorded round.

    python scripts/replay_v9.py                 # table on stdout, JSON in evidence/testnet-743/replay-v9.json

It uses only what each round report already holds: the runs' gates and real seller errors as scored at
the time, and the ledger of known errors at the round's start. So it shows who v9 would have paid for
the same findings, next to the weights that were really set. Nothing is sent to the chain.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from assay.validator.scorer import (SHARE_WINDOW, round_defects, round_shares, round_weights, share_group,  # noqa: E402
                                   share_weights)

ROUNDS = ROOT / "evidence" / "testnet-743" / "rounds"
OUT = ROOT / "evidence" / "testnet-743" / "replay-v9.json"
# Uids 0-4 belong to the subnet owner (owner hotkey and the four reference hunters, coldkeys in
# assay/validator/main.py OWNER_COLDKEYS). Uids 5, 6 and 7 are outside miners.
OWNER_UIDS = {0, 1, 2, 3, 4}


def v8_weights(r: dict) -> dict[int, float]:
    """What v8 would have set for the same scores: winner-take-all over the baseline, owner uids left out."""
    scores, first = {}, {}
    for u, m in (r.get("miners") or {}).items():
        if m.get("status") == "evaluated" and int(u) not in OWNER_UIDS:
            scores[int(u)], first[int(u)] = (m.get("score") or {}).get("score", 0.0), m.get("first_seen") or 2**62
    return round_weights(scores, ((r.get("baseline") or {}).get("score") or {}).get("score", 0.0), first)


def load() -> list[dict]:
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in ROUNDS.glob("*.json") if p.stem.isdigit()]
    return sorted(reports, key=lambda r: r["round"])


def main() -> None:
    reports = load()
    shares, rows = [], []
    cumulative: set[str] = set()
    for r in reports:
        known = r["known_defects"] if "known_defects" in r else cumulative  # before v4 there was no ledger
        earning = {share_group(s.key) for s in shares if r["round"] - SHARE_WINDOW < s.round}
        new = round_shares(r, known, OWNER_UIDS, earning)
        shares += new
        cumulative |= round_defects(r)
        v9 = share_weights(shares, r["round"])
        real = {int(u): w for u, w in (r.get("weights") or {}).items()}
        rows.append({"round": r["round"], "scoring": r.get("scoring", 2),
                     "new_shares": [{"key": s.key, "holder": s.holder, "worth": s.worth} for s in new],
                     "weights_set": real, "weights_v8": v8_weights(r), "weights_v9": v9})

    def burned(w: dict) -> bool:
        return set(w) <= {0}

    def avg(key: str) -> dict[int, float]:
        total: Counter = Counter()
        for row in rows:
            total.update(row[key])
        return {u: round(v / len(rows), 4) for u, v in sorted(total.items())}

    holders = Counter()
    for s in shares:
        holders["burned" if s.holder is None else f"uid {s.holder}"] += round(s.worth, 4)
    summary = {
        "rounds": len(rows), "first": rows[0]["round"], "last": rows[-1]["round"], "window": SHARE_WINDOW,
        "owner_uids": sorted(OWNER_UIDS), "shares": dict(holders),
        "rounds_fully_burned": {k: sum(burned(x[f"weights_{k}"]) for x in rows) for k in ("set", "v8", "v9")},
        "rounds_paying_an_outside_miner": {k: sum(not burned(x[f"weights_{k}"]) for x in rows) for k in ("v8", "v9")},
        "average_weight": {k: avg(f"weights_{k}") for k in ("set", "v8", "v9")},
    }
    OUT.write_text(json.dumps({"summary": summary, "rounds": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=1))
    print("\nrounds where v9 creates a share for an outside miner:")
    for row in rows:
        paid = [s for s in row["new_shares"] if s["holder"] is not None]
        if paid:
            print(f"  {row['round']}: " + ", ".join(f"uid {s['holder']} {s['key']}" for s in paid))


if __name__ == "__main__":
    main()
