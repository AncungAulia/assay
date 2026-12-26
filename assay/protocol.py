"""Assay wire formats shared by miners and validators.

A miner enters a round by publishing an on-chain channel commitment that points
at its hunter code:

    as1:<round>:<github owner>/<repo>@<40-hex commit sha>

The commit sha pins the exact code. Miners should publish it timelocked
(drand ``reveal_round`` at the end of the submission window) so other miners
cannot read and copy the pointer before the window closes.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

PREFIX = "as1"
MAX_COMMITMENT_BYTES = 512  # chain limit for a raw channel commitment

_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_REPO = r"[A-Za-z0-9._-]{1,100}"
_RE = re.compile(rf"^{PREFIX}:(?P<round>\d{{1,10}}):(?P<owner>{_OWNER})/(?P<repo>{_REPO})@(?P<sha>[0-9a-f]{{40}})$")


class CommitmentError(ValueError):
    """A commitment string that does not follow the as1 format."""


@dataclass(frozen=True)
class HunterRef:
    round: int
    owner: str
    repo: str
    sha: str

    @property
    def clone_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}.git"

    def encode(self) -> str:
        return format_commitment(self.round, self.owner, self.repo, self.sha)


def format_commitment(round_: int, owner: str, repo: str, sha: str) -> str:
    text = f"{PREFIX}:{int(round_)}:{owner}/{repo}@{sha.lower()}"
    parse_commitment(text)  # validate before anything goes on chain
    return text


def parse_commitment(text: str) -> HunterRef:
    if len(text.encode()) > MAX_COMMITMENT_BYTES:
        raise CommitmentError("commitment longer than 512 bytes")
    m = _RE.match(text.strip())
    if not m:
        raise CommitmentError(f"not an {PREFIX} commitment: {text[:80]!r}")
    if m["repo"] in (".", "..") or m["repo"].endswith(".git"):
        raise CommitmentError("bad repo name")
    return HunterRef(int(m["round"]), m["owner"], m["repo"], m["sha"])


def round_of_block(block: int, round_blocks: int) -> int:
    """Round number that a chain block falls in."""
    return int(block) // int(round_blocks)


def round_start_block(round_: int, round_blocks: int) -> int:
    """First chain block of a round."""
    return int(round_) * int(round_blocks)


def exam_seed(netuid: int, round_: int, start_block_hash: str) -> str:
    """Mutant seed for a round, derived from the hash of the round's first block.

    Nobody knows it before that block exists, the validator cannot pick it, and
    anyone can recompute it from the chain to check where the mutants were planted.
    Hunters committed at or after the round's first block wait for the next round,
    so no hunter can be written with the seed in hand.
    """
    return hashlib.sha256(f"assay-exam|{int(netuid)}|{int(round_)}|{start_block_hash.lower()}".encode()).hexdigest()


MUTANT_BLOCK = 8  # exactly one planted mutant in every block of 8 target calls


def mutation_for(seed: str, target_index: int, block: int = MUTANT_BLOCK) -> float | None:
    """Deterministic, stratified plan: the factor for the n-th target call of a run, or None.

    Exactly one call in every block of ``block`` target calls is mutated, at a
    secret seeded position, so every hunter faces the same density of planted
    errors (no luck from making few calls). Factors are 3-15% off in either
    direction, far outside the 0.5% tolerance, so a planted mutant is always
    unambiguously wrong.
    """
    pos = int.from_bytes(hashlib.sha256(f"{seed}|block|{target_index // block}".encode()).digest()[:8], "big") % block
    if target_index % block != pos:
        return None
    d = hashlib.sha256(f"{seed}|{target_index}".encode()).digest()
    size = 0.03 + 0.12 * (int.from_bytes(d[8:16], "big") / 2**64)
    return 1 + size if d[16] & 1 else 1 - size
