"""Bring up the sandbox stack and run hunters against it (no chain needed).

    python scripts/hunt_local.py hunters/naive hunters/escape
    WORLD=live python scripts/hunt_local.py hunters/repeat     # real prices + real third-party APIs
"""
import json
import secrets
import sys
import time
import urllib.request

from assay.core.config import load_settings
from assay.core.log import setup_logging
from assay.validator import sandbox
from assay.validator.scorer import score_run

ADMIN = secrets.token_hex(16)
EXAM = secrets.token_hex(8)  # one exam for all hunters of this run, as in a live round


def admin(method, path, data=None):
    req = urllib.request.Request(f"http://127.0.0.1:{sandbox.ADMIN_PORT}{path}", method=method,
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"X-Admin-Token": ADMIN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main(dirs):
    setup_logging()
    settings = load_settings(sandbox_timeout_s=60)
    sandbox.up(ADMIN, state_dir=settings.state_dir, world=settings.world)
    for _ in range(30):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{sandbox.ADMIN_PORT}/health", timeout=2)
            break
        except OSError:
            time.sleep(1)
    for d in dirs:
        run = secrets.token_hex(12)
        admin("POST", "/admin/runs", {"run": run, "miner": d, "exam": EXAM, "seed": EXAM})
        t0 = time.time()
        res = sandbox.run_hunter(d, run, settings)
        log = admin("GET", f"/admin/runs/{run}")
        mutants = [c for c in log["calls"] if c["mutant"]]
        print(f"\n=== {d}  exit={res.exit_code}  {time.time() - t0:.1f}s  calls={len(log['calls'])}  "
              f"mutants planted={len(mutants)}  findings={len(log['findings'])}")
        if log["calls"]:
            sc = score_run(log)
            print(f"    score={sc.score:.3f}  gate={sc.gate}  recall={sc.caught}/{sc.planted}  precision={sc.precision:.2f}  "
                  f"confirmed={sc.confirmed} false={sc.false} disputed={sc.disputed} invalid={sc.invalid}")
            print(f"    real defects: {sc.real_defects}")
            for f in sc.findings:
                print(f"      {f.verdict.value:9s} {'PLANTED ' if f.planted else ''}{f.call_id[-6:]}  {f.detail}")
        print(res.stdout.strip()[-3000:])
        if res.stderr.strip():
            print("stderr:", res.stderr.strip()[-1500:])


if __name__ == "__main__":
    main(sys.argv[1:] or ["hunters/naive"])
