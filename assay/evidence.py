"""On-chain evidence snapshots for a running subnet.

Each snapshot is one JSON file with what a judge needs to check a round without
trusting our logs: the block, every neuron (permit, stake, incentive, emission),
the weight matrix as the chain stores it, weight commits still waiting on
drand, each miner's commitment, and the validator's own report for the latest
round (scores, statuses, the weights it set and the extrinsic id). A row is also
appended to INDEX.md in the same folder.

    python -m assay.evidence --out evidence/testnet-743      # uses BT_NETWORK / NETUID / STATE_DIR

The validator calls `snapshot()` after every round when EVIDENCE_DIR is set.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import bittensor as bt

log = logging.getLogger("assay.evidence")

INDEX_HEADER = (
    "# Evidence log\n\n"
    "One row per snapshot. Full data in the JSON file named in the first column.\n\n"
    "| Snapshot | Block | Round | Validator weights (this round) | Weights tx | On-chain weights (validator row) | Pending commits |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _plain(x: Any) -> Any:
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    return str(x)


def _commitment(c: Any) -> dict | None:
    if c is None:
        return None
    return {
        "plaintext": c.data or None,
        "commit_block": c.block or None,
        "sealed": len(c.fields or []),  # timelocked payloads not yet opened (ciphertext omitted)
        "revealed": _plain(c.revealed or []),
    }


def latest_round_report(state_dir: str | Path) -> dict | None:
    rounds = sorted((p for p in Path(state_dir, "rounds").glob("*.json") if p.stem.isdigit()), key=lambda p: int(p.stem))
    if not rounds:
        return None
    r = json.loads(rounds[-1].read_text())
    miners = {}
    for uid, m in (r.get("miners") or {}).items():
        sc = m.get("score") or {}
        miners[uid] = {k: v for k, v in {
            "hotkey": m.get("hotkey"), "commitment": m.get("commitment"), "first_seen": m.get("first_seen"),
            "status": m.get("status"), "score": sc.get("score"), "recall": sc.get("recall"),
            "precision": sc.get("precision"), "calls": m.get("calls"),
            "real_defects": sc.get("real_defects"), "practice_defects": sc.get("practice_defects"),
        }.items() if v is not None}
    base = (r.get("baseline") or {}).get("score") or {}
    return {
        "round": r.get("round"), "block": r.get("block"),
        "baseline": {"score": base.get("score"), "recall": base.get("recall"), "precision": base.get("precision")},
        "miners": miners, "weights": r.get("weights"),
        "weights_set": r.get("weights_set"), "weights_tx": r.get("weights_tx"),
    }


async def snapshot(client: bt.Subtensor, netuid: int, state_dir: str | Path, out_dir: str | Path,
                   validator_hotkey: str | None = None, note: str = "") -> Path:
    block = await client.block()
    mg = await client.subnets.metagraph(netuid=netuid, commitments=False)
    neurons = []
    commitments = {}
    for n in mg.neurons:
        neurons.append({
            "uid": n.uid, "hotkey": n.hotkey, "coldkey": n.coldkey, "validator_permit": n.validator_permit,
            "total_stake": str(n.total_stake), "incentive": n.incentive, "dividends": n.dividends,
            "emission": str(n.emission), "last_update": n.last_update, "registered_at": n.block_at_registration,
        })
        c = await client.read("channel_commitment", netuid=netuid, hotkey_ss58=n.hotkey)
        if c is not None:
            commitments[str(n.uid)] = _commitment(c)
    weights = _plain(await client.read("weights", netuid=netuid))
    pending = []
    raw_pending = await client.read("timelocked_weight_commits", netuid=netuid)
    for epoch, entries in (raw_pending or {}).items() if isinstance(raw_pending, dict) else []:
        for e in entries or []:
            e = e if isinstance(e, dict) else getattr(e, "__dict__", {})
            pending.append({"epoch": epoch, **{k: _plain(e.get(k)) for k in ("hotkey", "commit_block", "reveal_round", "reveals_at")}})

    now = datetime.now(timezone.utc)
    data = {
        "captured_at": now.isoformat(timespec="seconds"), "network": str(client.network), "netuid": netuid,
        "block": block, "note": note,
        "subnet": {"name": mg.name, "tempo": mg.tempo, "owner_hotkey": mg.owner_hotkey, "num_uids": mg.num_uids},
        "neurons": neurons, "weights": weights, "pending_weight_commits": pending, "commitments": commitments,
        "validator_round": latest_round_report(state_dir),
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = f"{now.strftime('%Y%m%dT%H%M%SZ')}-b{block}.json"
    (out / name).write_text(json.dumps(data, indent=1, default=str) + "\n")

    vr = data["validator_round"] or {}
    vuid = next((str(n["uid"]) for n in neurons if n["hotkey"] == validator_hotkey), None)
    row = weights.get(vuid) if vuid is not None and isinstance(weights, dict) else None
    tx = (vr.get("weights_tx") or {}).get("extrinsic_id") or ("not set" if vr else "")
    index = out / "INDEX.md"
    if not index.exists():
        index.write_text(INDEX_HEADER)
    with index.open("a") as f:
        f.write(f"| [{name}]({name}) | {block} | {vr.get('round', '')} | `{json.dumps(vr.get('weights'))}` | {tx} "
                f"| `{json.dumps(row)}` | {len(pending)} |\n")
    log.info("evidence snapshot %s", out / name)
    return out / name


def main() -> None:
    from .core.chain import load_wallet
    from .core.config import load_settings
    from .core.log import setup_logging

    s = load_settings()
    setup_logging(s.log_level)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=s.evidence_dir or f"evidence/{s.network}-{s.netuid}")
    p.add_argument("--note", default="manual snapshot")
    args = p.parse_args()
    try:
        vhk = load_wallet(s).hotkey.ss58_address
    except Exception:
        vhk = None

    async def run() -> None:
        async with bt.Subtensor(s.network) as client:
            print(await snapshot(client, s.netuid, s.state_dir, args.out, vhk, args.note))

    asyncio.run(run())


if __name__ == "__main__":
    main()
