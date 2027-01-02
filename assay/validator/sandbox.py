"""Run untrusted hunter code in a locked-down Docker container.

Layout (all on the validator machine):

    assay-up   (bridge)    assay-targets  <->  assay-proxy
    assay-sbx  (internal)                      assay-proxy  <->  hunter containers

``assay-sbx`` is created with ``--internal``: no route to the internet, the host
or other networks. The proxy is the only other member, so a hunter can reach
nothing but the proxy's hunter API. The proxy admin API is published to the
host on 127.0.0.1 only and needs a secret token.

Hunter container limits: read-only root, small tmpfs, all capabilities dropped,
no-new-privileges, unprivileged uid, pids/cpu/memory caps, wall-clock timeout,
output truncated. The hunter repo is mounted read-only at /hunter and started
with ``python -I /hunter/hunt.py``.
"""

from __future__ import annotations

import logging
import os
import secrets
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..core.config import Settings

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
# SANDBOX_STACK / SANDBOX_ADMIN_PORT let a second stack (e.g. a test) run next to the live validator
STACK = os.environ.get("SANDBOX_STACK", "assay")
NET_UP, NET_SBX = f"{STACK}-up", f"{STACK}-sbx"
RUNTIME_IMAGE = "assay-runtime"
PROXY_NAME, TARGETS_NAME = f"{STACK}-proxy", f"{STACK}-targets"
PROXY_URL_IN_SANDBOX = f"http://{PROXY_NAME}:8800"
ADMIN_PORT = int(os.environ.get("SANDBOX_ADMIN_PORT", "8801"))
MAX_OUTPUT = 64 * 1024


def _docker(*args: str, check: bool = True, timeout: float | None = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=timeout)


def _exists(kind: str, name: str) -> bool:
    return _docker(kind, "inspect", name, check=False).returncode == 0


def up(admin_token: str, state_dir: str = ".state", world: str = "sim") -> None:
    """Build the runtime image and start targets + proxy (idempotent: restarts them).

    world="live" serves real market data (assay/live.py); only the targets
    container reaches the internet, hunters stay on the internal network.
    """
    _docker("build", "-q", "-t", RUNTIME_IMAGE, "-f", str(REPO_ROOT / "docker/runtime.Dockerfile"), str(REPO_ROOT / "docker"), timeout=600)
    if not _exists("network", NET_UP):
        _docker("network", "create", NET_UP)
    if not _exists("network", NET_SBX):
        _docker("network", "create", "--internal", NET_SBX)
    for name in (PROXY_NAME, TARGETS_NAME):
        _docker("rm", "-f", name, check=False)
    common = ["-d", "--restart", "unless-stopped", "-v", f"{REPO_ROOT}:/app:ro", "-w", "/app"]
    paid = os.environ.get("PAID_CACHE_DIR")  # paid sellers' purchases (assay/paid.py): read-only, no key in here
    if paid and Path(paid).is_dir():
        common += ["-v", f"{Path(paid).resolve()}:/paid:ro", "-e", "PAID_CACHE_DIR=/paid"]
    _docker("run", "--name", TARGETS_NAME, "--network", NET_UP, *common, "-e", f"WORLD={world}",
            RUNTIME_IMAGE, "python", "-m", "uvicorn", "assay.targets.app:app", "--host", "0.0.0.0", "--port", "9000")
    log_dir = (Path(state_dir) / "proxy").resolve()
    log_dir.mkdir(parents=True, exist_ok=True)
    _docker("run", "--name", PROXY_NAME, "--network", NET_UP, *common,
            "-v", f"{log_dir}:/state", "-e", "PROXY_LOG_DIR=/state",
            "-e", f"ADMIN_TOKEN={admin_token}", "-e", f"UPSTREAM_BASE=http://{TARGETS_NAME}:9000", "-e", f"WORLD={world}",
            "-p", f"127.0.0.1:{ADMIN_PORT}:8800",
            RUNTIME_IMAGE, "python", "-m", "uvicorn", "assay.validator.proxy:app", "--host", "0.0.0.0", "--port", "8800")
    _docker("network", "connect", NET_SBX, PROXY_NAME)
    log.info("sandbox stack up (%s world): targets + proxy (admin on 127.0.0.1:%s)", world, ADMIN_PORT)


def down() -> None:
    for name in (PROXY_NAME, TARGETS_NAME):
        _docker("rm", "-f", name, check=False)


@dataclass
class HuntResult:
    run: str
    exit_code: int | None  # None = killed on timeout
    stdout: str
    stderr: str


def run_hunter(hunter_dir: str | Path, run_token: str, settings: Settings) -> HuntResult:
    """Run one hunter to completion (or timeout) inside the sandbox."""
    hunter_dir = Path(hunter_dir).resolve()
    if not (hunter_dir / "hunt.py").is_file():
        raise FileNotFoundError(f"{hunter_dir}/hunt.py not found")
    name = f"assay-hunt-{secrets.token_hex(6)}"
    cmd = [
        "run", "--rm", "--name", name,
        "--network", NET_SBX,
        "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        "--pids-limit", "128",
        "--cpus", str(settings.sandbox_cpus),
        "--memory", settings.sandbox_memory, "--memory-swap", settings.sandbox_memory,
        "--ulimit", "nofile=256:256",
        "-e", f"ASSAY_PROXY={PROXY_URL_IN_SANDBOX}", "-e", f"ASSAY_RUN={run_token}",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-v", f"{hunter_dir}:/hunter:ro", "-w", "/hunter",
        settings.sandbox_image, "python", "-I", "/hunter/hunt.py",
    ]
    try:
        cp = _docker(*cmd, check=False, timeout=settings.sandbox_timeout_s)
        code, out, err = cp.returncode, cp.stdout, cp.stderr
    except subprocess.TimeoutExpired as exc:
        _docker("rm", "-f", name, check=False)
        code = None
        out = (exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = "killed: timeout"
    return HuntResult(run_token, code, out[-MAX_OUTPUT:], err[-MAX_OUTPUT:])
