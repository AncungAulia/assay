"""Every hunter we ship must survive sellers and references that fail, and still report what it found."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

HUNTERS = Path(__file__).resolve().parents[2] / "hunters"
MANIFEST = {"targets": {t: {"price": {"params": ["symbol"]}} for t in ("good", "bad", "down", "junk")},
            "references": {x: {"ticker": {"params": ["symbol"]}} for x in ("ex1", "ex2", "ex3")},
            "practice": [], "symbols": ["BTC", "ETH", "GONE"], "tolerance": 0.005, "max_calls": 200}


class FakeProxy(BaseHTTPRequestHandler):
    """good is right, bad is 5% high, down always fails, junk sends no price; ex2 is down; nobody knows GONE."""

    def answer(self, status, body, wrong=False):
        with self.server.lock:  # hunters may ask several questions at once
            self.server.n += 1
            call_id = f"c{self.server.n}"
            if wrong:
                self.server.bad.add(call_id)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("X-Assay-Call", call_id)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        parts, sym = u.path.split("/")[2:], parse_qs(u.query).get("symbol", [""])[0]
        if parts[0] == "manifest":
            return self.answer(200, MANIFEST)
        with self.server.lock:
            self.server.calls += 1
            over = self.server.calls > self.server.budget
        if over:
            return self.answer(429, {"detail": "budget"})
        who = parts[1]
        if sym == "GONE" or who in ("ex2", "down"):
            return self.answer(502 if who in ("ex2", "down") else 404, {"detail": "failed"})
        if parts[0] == "ref":
            return self.answer(200, {"last": 100.0, "low": 99.9, "high": 100.1})
        if who == "junk":
            return self.answer(200, {"error": "no data"})
        self.answer(200, {"symbol": sym, "price": 105.0 if who == "bad" else 100.0, "ts": None}, wrong=who == "bad")

    def do_POST(self):
        self.server.findings = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.answer(200, {"accepted": len(self.server.findings)})

    def log_message(self, *_):
        pass


def run(hunter, budget=200):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeProxy)
    srv.lock = threading.Lock()
    srv.n, srv.calls, srv.budget, srv.bad, srv.findings = 0, 0, budget, set(), None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        res = subprocess.run([sys.executable, "-I", str(HUNTERS / hunter / "hunt.py")], capture_output=True, text=True, timeout=60,
                             env={**os.environ, "ASSAY_PROXY": f"http://127.0.0.1:{srv.server_port}", "ASSAY_RUN": "r"})
    finally:
        srv.shutdown()
    return srv, res


@pytest.mark.parametrize("hunter", ["naive", "repeat", "repeat_copy", "facts", "blind"])
def test_failing_sellers_and_references_do_not_stop_a_hunter(hunter):
    srv, res = run(hunter)
    assert res.returncode == 0, res.stderr[-800:]
    claimed = {f["call_id"] for f in srv.findings or []}
    assert claimed and claimed <= srv.bad


@pytest.mark.parametrize("hunter", ["naive", "repeat", "repeat_copy", "facts", "blind"])
def test_running_out_of_budget_is_not_a_crash(hunter):
    srv, res = run(hunter, budget=14)
    assert res.returncode == 0, res.stderr[-800:]
    assert {f["call_id"] for f in srv.findings or []} <= srv.bad
