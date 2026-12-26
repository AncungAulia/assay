"""Publish (or read back) a miner's hunter commitment.

    python -m assay.miner.commit --repo owner/name --sha <40-hex> [--reveal-in 20]
    python -m assay.miner.commit --show

Signed by the miner wallet from BT_WALLET / BT_WALLET_HOTKEY / BT_WALLET_PATH.
With --reveal-in N the commitment is drand-timelocked and opens N drand rounds
(~3 s each) from now; 0 publishes plaintext.
"""

from __future__ import annotations

import argparse
import asyncio
import logging

import bittensor as bt

from ..core.chain import load_wallet
from ..core.config import load_settings
from ..core.log import setup_logging
from ..protocol import format_commitment, round_of_block

log = logging.getLogger("assay.miner")


async def publish(repo: str, sha: str, reveal_in: int) -> int:
    settings = load_settings()
    wallet = load_wallet(settings)
    owner, name = repo.split("/", 1)
    async with bt.Subtensor(settings.network) as client:
        block = await client.block()
        text = format_commitment(round_of_block(block, settings.round_blocks), owner, name, sha)
        reveal_round = None
        if reveal_in > 0:
            import bittensor_core as core

            reveal_round = core.get_latest_round() + reveal_in
        intent = bt.SetChannelCommitment(netuid=settings.netuid, data=text, reveal_round=reveal_round)
        result = await client.execute(intent, wallet)
        if not result.success:
            log.error("commitment rejected: %s", result.message)
            return 1
        log.info("published %s (%s) at block %s", text, "timelocked" if reveal_round else "plaintext", block)
        return 0


async def show() -> int:
    settings = load_settings()
    wallet = load_wallet(settings)
    async with bt.Subtensor(settings.network) as client:
        c = await client.read("channel_commitment", netuid=settings.netuid, hotkey_ss58=wallet.hotkey.ss58_address)
        print(c)
    return 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", help="GitHub owner/name of the hunter repo")
    p.add_argument("--sha", help="40-hex commit sha to pin")
    p.add_argument("--reveal-in", type=int, default=20, help="drand rounds until reveal; 0 = plaintext")
    p.add_argument("--show", action="store_true", help="print this hotkey's current commitment")
    args = p.parse_args()
    setup_logging(load_settings().log_level)
    if args.show:
        raise SystemExit(asyncio.run(show()))
    if not (args.repo and args.sha and "/" in args.repo):
        p.error("--repo owner/name and --sha are required")
    raise SystemExit(asyncio.run(publish(args.repo, args.sha, args.reveal_in)))


if __name__ == "__main__":
    main()
