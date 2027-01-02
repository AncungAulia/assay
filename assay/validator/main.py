"""Assay validator loop.

    python -m assay.validator.main            # runs forever, one evaluation per round
    python -m assay.validator.main --once     # evaluate the current round now, set weights, exit

Each round:
 1. read every miner's channel commitment (plaintext or revealed timelock) and
    remember the first block we saw it (credit for the earliest submission);
 2. fetch each hunter at its pinned sha; identical code (same git tree) is run
    once and credited to the earliest submitter only;
 3. run the naive baseline hunter and every eligible miner hunter in the sandbox
    on one shared exam. Its mutant seed comes from the hash of the round's first
    block (`protocol.exam_seed`), so anyone can recompute it; hunters first seen
    at or after that block wait for the next round;
 4. score from the proxy log, pick the winner (or burn), set weights on chain;
 5. write the round report to STATE_DIR/rounds/<round>.json.

A restarted validator does not re-run a round it already finished: it resumes
from the saved report (and keeps retrying the weights if the chain refused them).

When the chain connection drops, the validator opens a new one and goes on where
it was; a round cut off halfway is run again from the start.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import secrets
import time
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

import bittensor as bt

from ..core.chain import load_wallet
from ..core.config import Settings, load_settings
from ..core.log import setup_logging
from ..core.weights import set_weights
from ..evidence import snapshot
from ..protocol import CommitmentError, HunterRef, exam_seed, parse_commitment, round_of_block, round_start_block
from . import sandbox
from .fetch import FetchError, fetch
from .scorer import (ledger_after, round_shares, round_weights, rules_for, score_run, share_group, share_records,
                     share_weights, shares_after)

log = logging.getLogger("assay.validator")
ROUND_ATTEMPTS = 3  # give up on a round after this many failures
CHAIN_TIMEOUT = 120  # seconds; a silent connection counts as a lost one
BASELINE_DIR = Path(__file__).resolve().parents[2] / "hunters" / "naive"
SCORING_VERSION = 9  # written into every round report; assay.verify picks the matching rules
# Each version starts at a round announced in the repository beforehand (docs/SCORING_CHANGES.md).
V7_FROM_ROUND = int(os.environ.get("ASSAY_V7_FROM_ROUND", "0")) or None
V8_FROM_ROUND = int(os.environ.get("ASSAY_V8_FROM_ROUND", "0")) or None
V9_FROM_ROUND = int(os.environ.get("ASSAY_V9_FROM_ROUND", "0")) or None
# Scoring v8: the subnet owner's coldkeys. Their UIDs (the owner's own example and test hunters) are still
# run and scored, but never receive weight, so the owner cannot pay itself (docs/SCORING_CHANGES.md).
OWNER_COLDKEYS = frozenset({
    "5GnVzi6Ssuj4fpz2kyc85eZgdsJEKEWWi9vexaXFxb6jXCFE",  # subnet owner (UID 0)
    "5EEydZCq6Zvpr4pwnYz53Z93djF1QiZAAvxUrr1eibcjP7JQ",  # owner's example hunters (UIDs 1-4)
})


def scoring_for_round(rnd: int) -> int:
    if V9_FROM_ROUND is not None and rnd >= V9_FROM_ROUND:
        return 9
    if V8_FROM_ROUND is not None and rnd >= V8_FROM_ROUND:
        return 8
    if V7_FROM_ROUND is not None and rnd >= V7_FROM_ROUND:
        return 7
    return 6


@dataclass
class Submission:
    hotkey: str
    ref: HunterRef | None
    first_seen: int | None
    coldkey: str = ""


class Validator:
    def __init__(self, settings: Settings):
        self.s = settings
        self.wallet = load_wallet(settings)
        self.state = Path(settings.state_dir)
        self.state.mkdir(parents=True, exist_ok=True)
        self.first_seen_path = self.state / "first_seen.json"
        self.first_seen: dict[str, int] = json.loads(self.first_seen_path.read_text()) if self.first_seen_path.exists() else {}
        self.admin_token = secrets.token_hex(16)
        self.resumed = False  # these four survive a reconnect
        self.last_round: int | None = None
        self.pending: dict | None = None  # finished round whose weights are not on chain yet
        self.failures: dict[int, int] = {}

    # --- chain ----------------------------------------------------------------
    async def read_submissions(self, client: bt.Subtensor, block: int) -> dict[int, Submission]:
        """Every miner's current hunter commitment, with the first block we saw it."""
        mg = await client.subnets.metagraph(netuid=self.s.netuid, commitments=False)
        out: dict[int, Submission] = {}
        for n in mg.neurons:
            if n.uid == 0 or n.hotkey == self.wallet.hotkey.ss58_address:
                continue
            c = await client.read("channel_commitment", netuid=self.s.netuid, hotkey_ss58=n.hotkey)
            pending_prefix = f"{n.hotkey}|pending"
            text, seen = None, None
            if c is not None and c.data:  # plaintext: the chain keeps the commit block
                text, seen = c.data, c.block
            elif c is not None and c.revealed:  # opened timelock: chain only keeps the reveal block
                last = c.revealed[-1]
                text, seen = last.get("data"), int(last.get("block") or block)
            elif c is not None and c.fields:  # still encrypted: note when we first saw *this* payload
                # Keyed by the payload itself: replacing a sealed commitment restarts its clock, so an old
                # sealed placeholder cannot lend its early block to code written later (found in review).
                blob = hashlib.sha256(json.dumps(c.fields, default=str, sort_keys=True).encode()).hexdigest()[:16]
                pending_key = f"{pending_prefix}|{blob}"
                for k in [k for k in self.first_seen if k.startswith(pending_prefix) and k != pending_key]:
                    del self.first_seen[k]
                self.first_seen.setdefault(pending_key, block)
            ref = None
            if text:
                try:
                    ref = parse_commitment(text)
                except CommitmentError as exc:
                    log.info("uid %s: ignoring commitment (%s)", n.uid, exc)
            if ref is not None:
                key = f"{n.hotkey}|{ref.encode()}"
                pending = [self.first_seen.pop(k) for k in [k for k in self.first_seen if k.startswith(pending_prefix)]]
                earliest = min([seen, *pending])
                self.first_seen[key] = min(self.first_seen.get(key, earliest), earliest)
                seen = self.first_seen[key]
            out[n.uid] = Submission(n.hotkey, ref, seen if ref else None, getattr(n, "coldkey", "") or "")
        self.first_seen_path.write_text(json.dumps(self.first_seen))
        return out

    # --- proxy ----------------------------------------------------------------
    def _admin(self, method: str, path: str, data: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"http://127.0.0.1:{sandbox.ADMIN_PORT}{path}", method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"X-Admin-Token": self.admin_token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)

    def _wait_proxy(self) -> None:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{sandbox.ADMIN_PORT}/health", timeout=2)
                return
            except OSError:
                time.sleep(1)
        raise RuntimeError("proxy did not come up")

    def evaluate(self, label: str, hunter_dir: Path, exam: str, seed: str,
                 known: dict[str, int] | None = None, rnd: int | None = None, scoring: int = 6) -> dict:
        run = secrets.token_hex(12)
        self._admin("POST", "/admin/runs", {"run": run, "miner": label, "exam": exam, "seed": seed, "round": rnd})
        res = sandbox.run_hunter(hunter_dir, run, self.s)
        runlog = self._admin("GET", f"/admin/runs/{run}")
        sc = score_run(runlog, rules_for(scoring), known, rnd)
        log.info("%-10s exit=%s calls=%d score=%.3f recall=%d/%d precision=%.2f real=%s",
                 label, res.exit_code, len(runlog["calls"]), sc.score, sc.caught, sc.planted, sc.precision, sc.real_defects)
        summary = asdict(sc)
        summary["findings"] = [{**asdict(f), "verdict": f.verdict.value} for f in sc.findings]
        return {"run": run, "exit_code": res.exit_code, "calls": len(runlog["calls"]),
                "stderr_tail": res.stderr[-500:], "score": summary}

    # --- round ----------------------------------------------------------------
    async def run_round(self, client: bt.Subtensor) -> dict:
        block = await client.block()
        rnd = round_of_block(block, self.s.round_blocks)
        subs = await self.read_submissions(client, block)
        seen_block = {uid: sub.first_seen for uid, sub in subs.items() if sub.first_seen is not None}
        scoring = scoring_for_round(rnd)
        report: dict = {"round": rnd, "block": block, "world": self.s.world, "scoring": scoring,
                        "baseline": None, "miners": {}, "weights": None}

        # Hunters and downloads run in a thread: blocking the event loop stops the websocket's keepalive.
        # one shared exam per round: same tape, same public mutant seed for the baseline and every miner
        start = round_start_block(rnd, self.s.round_blocks)
        info = await client.block_info(start)
        if info is None or not info.hash:
            raise RuntimeError(f"no hash for round start block {start}")
        seed = exam_seed(self.s.netuid, rnd, info.hash)
        exam = f"round-{rnd}-{secrets.token_hex(4)}"
        report["exam"] = {"start_block": start, "start_block_hash": info.hash, "seed": seed}
        previous = self._previous_report(rnd)
        known, streaks = ledger_after(previous)
        report["known_defects"] = known
        if scoring >= 7:
            report["clean_streaks"] = streaks
        report["baseline"] = await asyncio.to_thread(self.evaluate, "baseline", BASELINE_DIR, exam, seed, known, rnd, scoring)
        baseline_score = report["baseline"]["score"]["score"]

        # fetch and dedupe identical code (earliest submitter keeps it)
        by_tree: dict[str, int] = {}
        fetched = {}
        for uid, sub in sorted(subs.items(), key=lambda kv: (seen_block.get(kv[0], 2**62), kv[0])):
            ref = sub.ref
            entry = {"hotkey": sub.hotkey, "commitment": ref.encode() if ref else None, "first_seen": seen_block.get(uid)}
            report["miners"][uid] = entry
            if ref is None:
                entry["status"] = "no valid commitment"
                continue
            if len(fetched) >= self.s.max_hunters:
                entry["status"] = f"over the limit of {self.s.max_hunters} hunters per round (earliest commitments run first)"
                continue
            if seen_block.get(uid, 2**62) >= start:
                entry["status"] = f"first seen at block {seen_block.get(uid)}, after this round's seed block {start}: waits for next round"
                continue
            try:
                fh = await asyncio.to_thread(fetch, ref, self.state / "hunters")
            except (FetchError, OSError, TimeoutError) as exc:
                entry["status"] = f"fetch failed: {exc}"
                continue
            if fh.fingerprint in by_tree:
                entry["status"] = f"duplicate code of uid {by_tree[fh.fingerprint]}"
                continue
            by_tree[fh.fingerprint] = uid
            fetched[uid] = fh

        scores: dict[int, float] = {}
        for uid, fh in fetched.items():
            result = await asyncio.to_thread(self.evaluate, f"uid{uid}", fh.path, exam, seed, known, rnd, scoring)
            report["miners"][uid].update(status="evaluated", **result)
            scores[uid] = result["score"]["score"]

        self._admin("DELETE", f"/admin/exams/{exam}")
        if scoring >= 8:  # the owner's hunters are scored in the report but never weighted
            report["owner_uids"] = sorted(u for u, sub in subs.items() if sub.coldkey in OWNER_COLDKEYS)
            scores = {u: sc for u, sc in scores.items() if u not in report["owner_uids"]}
        if scoring >= 9:  # one share per new seller error, weights from the shares of the last 24 rounds
            carried = shares_after(previous, rnd)
            shares = carried + round_shares(report, known, set(report["owner_uids"]), {share_group(s.key) for s in carried})
            report["shares"] = share_records(shares)
            weights = share_weights(shares, rnd)
        else:
            weights = round_weights(scores, baseline_score, {u: seen_block.get(u, 2**62) for u in scores})
        report["weights"] = weights
        tx = await set_weights(client, self.wallet, self.s.netuid, weights, version_key=self.s.spec_version)
        report["weights_set"], report["weights_tx"] = tx is not None, tx
        self._save_report(report)
        log.info("round %s: baseline=%.3f scores=%s -> weights=%s (set=%s)", rnd, baseline_score, scores, weights, tx is not None)
        await self._evidence(client, f"round {rnd} evaluated")
        return report

    def _previous_report(self, rnd: int) -> dict | None:
        """The latest saved round report before `rnd` (the known-defect ledger is carried from it)."""
        earlier = [int(p.stem) for p in (self.state / "rounds").glob("*.json") if p.stem.isdigit() and int(p.stem) < rnd]
        if not earlier:
            return None
        try:
            return json.loads((self.state / "rounds" / f"{max(earlier)}.json").read_text())
        except (OSError, ValueError):
            return None

    def _save_report(self, report: dict) -> None:
        out = self.state / "rounds"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{report['round']}.json").write_text(json.dumps(report, indent=1, default=str))

    async def _evidence(self, client: bt.Subtensor, note: str) -> None:
        if not self.s.evidence_dir:
            return
        try:
            await snapshot(client, self.s.netuid, self.state, self.s.evidence_dir, self.wallet.hotkey.ss58_address, note)
        except Exception:  # evidence must never stop the validator
            log.exception("evidence snapshot failed")

    async def run(self, once: bool) -> None:
        sandbox.up(self.admin_token, self.s.state_dir, self.s.world)
        self._wait_proxy()
        delay = 5
        while True:
            started = time.monotonic()
            try:
                async with bt.Subtensor(self.s.network) as client:
                    await self._session(client, once)
                return
            except Exception as exc:
                if once:
                    raise
                delay = 5 if time.monotonic() - started > 300 else min(delay * 2, 60)
                log.warning("chain session ended (%s: %s); reconnecting in %ds", type(exc).__name__, exc, delay)
                await asyncio.sleep(delay)

    async def _session(self, client: bt.Subtensor, once: bool) -> None:
        """Work on one chain connection. Raises when it breaks; run() then opens a new one."""
        async def current_round() -> int:
            return round_of_block(await asyncio.wait_for(client.block(), CHAIN_TIMEOUT), self.s.round_blocks)

        if once:
            await self.run_round(client)
            return
        if not self.resumed:
            self.last_round, self.pending = resume(self.state / "rounds", await current_round())
            self.resumed = True
            if self.last_round is not None:
                log.info("round %s already evaluated before restart; %s", self.last_round,
                         "retrying its weights" if self.pending else "waiting for the next round")
        tick = 0
        while True:
            rnd = await current_round()
            if rnd != self.last_round:
                self.pending = None
                try:
                    report = await self.run_round(client)
                except Exception:
                    self.failures[rnd] = self.failures.get(rnd, 0) + 1
                    log.exception("round %s failed (attempt %d of %d)", rnd, self.failures[rnd], ROUND_ATTEMPTS)
                    if self.failures[rnd] >= ROUND_ATTEMPTS:
                        self.last_round = rnd
                    raise  # start again on a fresh connection
                self.last_round = rnd
                if not report.get("weights_set") and report.get("weights"):
                    self.pending = report
            elif self.pending is not None and tick % 5 == 0:
                tx = await set_weights(client, self.wallet, self.s.netuid, self.pending["weights"], version_key=self.s.spec_version)
                if tx is not None:
                    self.pending["weights_set"], self.pending["weights_tx"] = True, tx
                    self._save_report(self.pending)
                    log.info("round %s: pending weights %s set on retry", rnd, self.pending["weights"])
                    await self._evidence(client, f"round {rnd} weights set on retry")
                    self.pending = None
            tick += 1
            await asyncio.sleep(12)


def resume(rounds_dir: Path, rnd: int) -> tuple[int | None, dict | None]:
    """After a restart: (round to treat as done, report whose weights still need setting)."""
    path = Path(rounds_dir) / f"{rnd}.json"
    if not path.exists():
        return None, None
    try:
        report = json.loads(path.read_text())
    except (OSError, ValueError):
        return None, None
    if report.get("weights_set") or not report.get("weights"):
        return rnd, None
    report["weights"] = {int(k): float(v) for k, v in report["weights"].items()}  # JSON keys are strings
    return rnd, report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    settings = load_settings()
    setup_logging(settings.log_level)
    asyncio.run(Validator(settings).run(args.once))


if __name__ == "__main__":
    main()
