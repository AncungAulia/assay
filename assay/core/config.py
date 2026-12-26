"""Settings loaded from environment variables (and a local .env file, if present).

Adapted from the Track 1 starter kit (MIT, see LICENSE.starter-kit). Assay miners
do not run servers, so the HTTP/axon settings were removed and round, sandbox
and proxy settings were added.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # real env vars always win; ENV_FILE picks the file (.env.local for localnet)
    from dotenv import load_dotenv

    load_dotenv(Path.cwd() / os.environ.get("ENV_FILE", ".env"), override=False)
except ImportError:  # pragma: no cover
    pass


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


def _float(name: str, default: float) -> float:
    return float(_env(name, str(default)))


@dataclass
class Settings:
    # chain
    network: str = field(default_factory=lambda: _env("BT_NETWORK", "local"))
    netuid: int = field(default_factory=lambda: _int("NETUID", 2))
    # wallet (hotkey signs weights; the miner coldkey signs commitments)
    wallet_name: str = field(default_factory=lambda: _env("BT_WALLET", "default"))
    wallet_hotkey: str = field(default_factory=lambda: _env("BT_WALLET_HOTKEY", "default"))
    wallet_path: str = field(
        default_factory=lambda: _env("BT_WALLET_PATH", str(Path.home() / ".bittensor" / "wallets"))
    )
    # rounds: one round = ROUND_BLOCKS chain blocks (360 = one tempo on testnet, ~72 min)
    round_blocks: int = field(default_factory=lambda: _int("ROUND_BLOCKS", 360))
    # validator loop
    ema_alpha: float = field(default_factory=lambda: _float("EMA_ALPHA", 0.1))
    metagraph_refresh_seconds: float = field(default_factory=lambda: _float("METAGRAPH_REFRESH_SECONDS", 60.0))
    state_dir: str = field(default_factory=lambda: _env("STATE_DIR", ".state"))
    # "sim": deterministic fake market (tests, benchmark); "live": real prices + real third-party APIs
    world: str = field(default_factory=lambda: _env("WORLD", "sim"))
    # where per-round chain snapshots go (committed as evidence); empty = off
    evidence_dir: str = field(default_factory=lambda: _env("EVIDENCE_DIR", ""))
    # sandbox limits for one hunter run
    sandbox_image: str = field(default_factory=lambda: _env("SANDBOX_IMAGE", "python:3.12-slim"))
    sandbox_cpus: float = field(default_factory=lambda: _float("SANDBOX_CPUS", 1.0))
    sandbox_memory: str = field(default_factory=lambda: _env("SANDBOX_MEMORY", "512m"))
    sandbox_timeout_s: int = field(default_factory=lambda: _int("SANDBOX_TIMEOUT_S", 120))
    # most distinct hunters run per round, earliest commitment first (hunters run one after another)
    max_hunters: int = field(default_factory=lambda: _int("MAX_HUNTERS", 30))
    # validator proxy that hunters must use to reach targets
    proxy_host: str = field(default_factory=lambda: _env("PROXY_HOST", "0.0.0.0"))
    proxy_port: int = field(default_factory=lambda: _int("PROXY_PORT", 8800))
    # bump when validator logic changes
    spec_version: int = field(default_factory=lambda: _int("SPEC_VERSION", 4))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))


def load_settings(**overrides) -> Settings:
    settings = Settings()
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings
