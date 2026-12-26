"""Fetch a miner's hunter code at exactly the committed sha.

Only the pinned commit is fetched (``git fetch --depth 1 origin <sha>``), into
a cache keyed by sha. Checks: the commit really is that sha, ``hunt.py`` exists,
the checkout stays under a size limit, no symlinks (a symlink could point the
read-only mount at validator files). The tree hash is returned so byte-identical
code submitted by different miners can be detected.

``HUNTER_GIT_BASE`` (default https://github.com) lets localnet tests point at
local bare repos: file:///path/to/git -> file:///path/to/git/<owner>/<repo>.git
"""

from __future__ import annotations

import ast
import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..protocol import HunterRef

MAX_BYTES = 5 * 1024 * 1024
GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class FetchedHunter:
    ref: HunterRef
    path: Path
    tree: str  # git tree hash: identical code -> identical tree
    fingerprint: str  # AST hash: ignores comments, docstrings and formatting


def _git(cwd: Path, *args: str, timeout: float = 60) -> str:
    cp = subprocess.run(["git", "-c", "core.symlinks=false", "-c", "protocol.allow=never",
                         "-c", "protocol.https.allow=always", "-c", "protocol.file.allow=always", *args],
                        cwd=cwd, env=GIT_ENV, capture_output=True, text=True, timeout=timeout)
    if cp.returncode != 0:
        raise FetchError(f"git {args[0]} failed: {cp.stderr.strip()[:200]}")
    return cp.stdout.strip()


def repo_url(ref: HunterRef) -> str:
    base = os.environ.get("HUNTER_GIT_BASE", "https://github.com").rstrip("/")
    return f"{base}/{ref.owner}/{ref.repo}.git"


def fetch(ref: HunterRef, cache_dir: str | Path) -> FetchedHunter:
    dest = Path(cache_dir).resolve() / ref.sha
    if not (dest / ".assay-ok").exists():
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        try:
            _git(dest, "init", "-q")
            _git(dest, "fetch", "-q", "--depth", "1", "--no-tags", repo_url(ref), ref.sha, timeout=120)
            _git(dest, "checkout", "-q", "FETCH_HEAD")
            got = _git(dest, "rev-parse", "HEAD")
            if got != ref.sha:
                raise FetchError(f"fetched {got}, expected {ref.sha}")
            _check_tree(dest)
        except Exception:
            shutil.rmtree(dest, ignore_errors=True)
            raise
        (dest / ".assay-ok").write_text(ref.sha)
    return FetchedHunter(ref, dest, _git(dest, "rev-parse", "HEAD^{tree}"), code_fingerprint(dest))


def code_fingerprint(root: Path) -> str:
    """Hash of the hunter's Python code with cosmetic differences removed.

    Ignored: whitespace, comments, docstrings, and the names the hunter picks for
    its own variables, functions, classes, arguments and attributes (they are
    renamed to v0, v1, ... in order of first use). Names it imports or gets from
    builtins keep their real names, so different logic still hashes differently.
    Reordered code is NOT caught here; the shared exam and the standing-champion
    rule (earlier commitment wins a tie) cover that.
    """
    h = hashlib.sha256()
    for p in sorted(root.rglob("*.py")):
        if ".git" in p.relative_to(root).parts:
            continue
        try:
            tree = ast.parse(p.read_text(errors="replace"))
        except SyntaxError:
            h.update(p.read_bytes())
            continue
        _strip_docstrings(tree)
        _canonical_names(tree)
        h.update(str(p.relative_to(root)).encode() + b"\0" + ast.dump(tree, include_attributes=False).encode())
    return h.hexdigest()


def _strip_docstrings(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]


def _bound_names(tree: ast.AST) -> set[str]:
    """Names the code itself defines (not imports or builtins)."""
    bound: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            bound.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(n.name)
        elif isinstance(n, ast.arg):
            bound.add(n.arg)
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store):
            bound.add(n.attr)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            bound.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            bound.update(n.names)
        elif isinstance(n, ast.alias) and n.asname:
            bound.add(n.asname)  # `import json as j`: the local alias is the hunter's own name
    for n in ast.walk(tree):  # imported names keep their identity
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                if a.asname is None:
                    bound.discard(a.name.split(".")[0])
    return bound


def _canonical_names(tree: ast.AST) -> None:
    bound = _bound_names(tree)
    mapping: dict[str, str] = {}

    def canon(name: str) -> str:
        if name not in bound:
            return name
        if name not in mapping:
            mapping[name] = f"v{len(mapping)}"
        return mapping[name]

    own_kwargs: set[int] = set()  # keyword nodes passed to the hunter's own functions
    for n in _walk_in_order(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in bound:
            own_kwargs.update(id(k) for k in n.keywords)
        if isinstance(n, ast.Name):
            n.id = canon(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            n.name = canon(n.name)
        elif isinstance(n, ast.arg):
            n.arg = canon(n.arg)
        elif isinstance(n, ast.Attribute):
            n.attr = canon(n.attr)
        elif isinstance(n, ast.keyword) and n.arg and id(n) in own_kwargs:  # library kwargs keep names
            n.arg = canon(n.arg)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            n.name = canon(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            n.names = [canon(x) for x in n.names]
        elif isinstance(n, ast.alias) and n.asname:
            n.asname = canon(n.asname)


def _walk_in_order(node: ast.AST):
    """Depth-first, source order (ast.walk is breadth-first)."""
    yield node
    for child in ast.iter_child_nodes(node):
        yield from _walk_in_order(child)


def _check_tree(root: Path) -> None:
    if not (root / "hunt.py").is_file():
        raise FetchError("hunt.py missing at repo root")
    total = 0
    for p in root.rglob("*"):
        if ".git" in p.relative_to(root).parts:
            continue
        if p.is_symlink():
            raise FetchError(f"symlink not allowed: {p.relative_to(root)}")
        if p.is_file():
            total += p.stat().st_size
            if total > MAX_BYTES:
                raise FetchError("hunter repo larger than 5 MB")
