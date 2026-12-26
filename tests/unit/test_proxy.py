import pytest
from fastapi.testclient import TestClient

from assay.validator import proxy

ADMIN = "test-admin"


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(proxy, "ADMIN_TOKEN", ADMIN)
    monkeypatch.setattr(proxy, "LOG_DIR", tmp_path)
    monkeypatch.setattr(proxy, "RUNS", {})
    monkeypatch.setattr(proxy, "EXAMS", {})
    monkeypatch.setattr(proxy, "_fetch", lambda path, params: (200, {"symbol": params.get("symbol"), "price": 100.0, "last": 100.0, "path": path}))
    return TestClient(proxy.app)


def start(client, run="r1", seed="s", exam=None):
    r = client.post("/admin/runs", json={"run": run, "seed": seed, "exam": exam}, headers={"X-Admin-Token": ADMIN})
    assert r.status_code == 200


def test_requires_known_run(client):
    assert client.get("/v1/manifest").status_code == 401
    assert client.get("/v1/manifest", headers={"X-Assay-Run": "nope"}).status_code == 401


def test_admin_requires_token(client):
    assert client.post("/admin/runs", json={"run": "x", "seed": "s"}).status_code == 403
    assert client.post("/admin/runs", json={"run": "x", "seed": "s"}, headers={"X-Admin-Token": "wrong"}).status_code == 403


def test_call_is_logged(client):
    start(client)
    r = client.get("/v1/call/alpha/price?symbol=BTC", headers={"X-Assay-Run": "r1"})
    assert r.status_code == 200
    assert r.headers["X-Assay-Call"] == "r1-0"
    call = client.get("/admin/runs/r1", headers={"X-Admin-Token": ADMIN}).json()["calls"][0]
    assert call["params"] == {"symbol": "BTC"} and call["body"]["price"] == r.json()["price"]
    assert set(call["oracle"]["quotes"]) == {"ex1", "ex2", "ex3"}


def test_exactly_one_mutant_per_block_of_eight(client):
    start(client)
    h = {"X-Assay-Run": "r1"}
    prices = [client.get("/v1/call/beta/price?symbol=ETH", headers=h).json()["price"] for _ in range(24)]
    calls = client.get("/admin/runs/r1", headers={"X-Admin-Token": ADMIN}).json()["calls"]
    for block in range(3):
        planted = [c for c in calls[block * 8:(block + 1) * 8] if c["mutant"]]
        assert len(planted) == 1
        assert abs(planted[0]["body"]["price"] - 100.0) / 100.0 >= 0.03  # far outside tolerance
        assert planted[0]["mutant"]["original"] == 100.0
    assert sum(p != 100.0 for p in prices) == 3


def test_reference_calls_do_not_shift_the_mutant_plan(client):
    start(client)
    h = {"X-Assay-Run": "r1"}
    for _ in range(8):
        client.get("/v1/ref/ex1/ticker?symbol=BTC", headers=h)
        client.get("/v1/call/alpha/price?symbol=BTC", headers=h)
    calls = client.get("/admin/runs/r1", headers={"X-Admin-Token": ADMIN}).json()["calls"]
    assert sum(1 for c in calls if c["mutant"]) == 1 and all(c["mutant"] is None for c in calls if c["kind"] == "ref")


def test_references_never_mutated(client):
    start(client)
    r = client.get("/v1/ref/ex1/ticker?symbol=BTC", headers={"X-Assay-Run": "r1"})
    assert r.json()["price"] == 100.0


@pytest.mark.parametrize("url", [
    "/v1/call/alpha/price?symbol=BTC&url=http://evil",  # extra param
    "/v1/call/nope/price?symbol=BTC",  # unknown target
    "/v1/call/alpha/../../admin?symbol=BTC",
    "/v1/ref/evil.com/ticker?symbol=BTC",
])
def test_allowlist(client, url):
    start(client)
    assert client.get(url, headers={"X-Assay-Run": "r1"}).status_code in (400, 404)


def test_call_budget(client, monkeypatch):
    monkeypatch.setattr(proxy, "MAX_CALLS_PER_RUN", 2)
    start(client)
    h = {"X-Assay-Run": "r1"}
    assert client.get("/v1/call/alpha/price?symbol=BTC", headers=h).status_code == 200
    assert client.get("/v1/call/alpha/price?symbol=BTC", headers=h).status_code == 200
    assert client.get("/v1/call/alpha/price?symbol=BTC", headers=h).status_code == 429


def test_findings_are_sanitized_and_last_post_wins(client):
    start(client)
    h = {"X-Assay-Run": "r1"}
    client.post("/v1/findings", json=[{"call_id": "a"}], headers=h)
    client.post("/v1/findings", json=[{"call_id": "b" * 500, "field": "price", "note": "n"}, "junk"], headers=h)
    f = client.get("/admin/runs/r1", headers={"X-Admin-Token": ADMIN}).json()["findings"]
    assert len(f) == 1 and len(f[0]["call_id"]) == 64


def test_mutation_plan_is_deterministic_and_seed_dependent():
    a = [proxy.mutation_for("seed", i) for i in range(200)]
    assert a == [proxy.mutation_for("seed", i) for i in range(200)]
    assert a != [proxy.mutation_for("other", i) for i in range(200)]
    hits = [x for x in a if x is not None]
    assert len(hits) == 25  # 200 / 8
    assert all(0.03 <= abs(x - 1) <= 0.15 for x in hits)


def test_shared_exam_gives_identical_answers_and_mutants(client, monkeypatch):
    import itertools
    counter = itertools.count()
    # upstream that changes every time it is asked: only the tape can make two runs agree
    monkeypatch.setattr(proxy, "_fetch", lambda path, params: (200, {"price": 100.0 + next(counter), "last": 100.0}))
    start(client, run="a", exam="round-1")
    start(client, run="b", exam="round-1", seed="ignored: the exam already has a seed")
    seq = [("beta", "ETH"), ("alpha", "BTC"), ("beta", "ETH"), ("beta", "ETH")] * 5
    got = {}
    for r in ("a", "b"):
        got[r] = [client.get(f"/v1/call/{t}/price?symbol={s}", headers={"X-Assay-Run": r}).json()["price"] for t, s in seq]
    assert got["a"] == got["b"]
    logs = {r: client.get(f"/admin/runs/{r}", headers={"X-Admin-Token": ADMIN}).json() for r in ("a", "b")}
    assert [c["mutant"] is not None for c in logs["a"]["calls"]] == [c["mutant"] is not None for c in logs["b"]["calls"]]
    assert [c["oracle"] for c in logs["a"]["calls"]] == [c["oracle"] for c in logs["b"]["calls"]]


def test_repeated_asks_walk_the_tape_then_stick_at_the_last_sample(client, monkeypatch):
    import itertools
    counter = itertools.count()
    monkeypatch.setattr(proxy, "_fetch", lambda path, params: (200, {"price": float(next(counter)), "last": 1.0}))
    monkeypatch.setattr(proxy, "SAMPLES_PER_KEY", 3)
    monkeypatch.setattr(proxy, "mutation_for", lambda seed, i: None)
    start(client)
    h = {"X-Assay-Run": "r1"}
    prices = [client.get("/v1/call/alpha/price?symbol=BTC", headers=h).json()["price"] for _ in range(5)]
    assert prices[:3] == sorted(set(prices[:3])) and len(set(prices[:3])) == 3  # three distinct samples
    assert prices[3] == prices[4] == prices[2]  # then the last sample repeats


def test_drop_exam_frees_tape_and_runs(client):
    start(client, run="a", exam="e1")
    client.get("/v1/call/alpha/price?symbol=BTC", headers={"X-Assay-Run": "a"})
    assert client.delete("/admin/exams/e1", headers={"X-Admin-Token": ADMIN}).status_code == 200
    assert "e1" not in proxy.EXAMS and "a" not in proxy.RUNS


def test_replay_exam_serves_only_recorded_answers(client, monkeypatch):
    monkeypatch.setattr(proxy, "_fetch", lambda *a: pytest.fail("a replay must not fetch anything"))
    oracle = {"quotes": {"a": 100.0, "b": 100.0}, "t0": 1.0, "t": 1.0}
    r = client.post("/admin/replays", headers={"X-Admin-Token": ADMIN}, json={
        "exam": "x", "seed": "s", "symbols": ["ETH"], "references": {"a": {"ETH": [100.0]}, "b": {"ETH": [100.0]}},
        "answers": {"good": {"ETH": [[{"price": 100.0}, oracle], [{"price": 101.0}, oracle]]}, "zero": {"ETH": [[{"price": 0.0}, oracle]]}}})
    assert r.status_code == 200
    start(client, run="p", exam="x", seed="ignored")
    h = {"X-Assay-Run": "p"}
    assert set(client.get("/v1/manifest", headers=h).json()["targets"]) == {"good", "zero"}
    assert client.get("/v1/ref/a/ticker?symbol=ETH", headers=h).json()["last"] == 100.0
    for path in ("/v1/call/alpha/price?symbol=ETH", "/v1/ref/a/at?symbol=ETH&ts=1", "/v1/call/good/price?symbol=BTC"):
        assert client.get(path, headers=h).status_code == 404
    for _ in range(16):
        client.get("/v1/call/zero/price?symbol=ETH", headers=h)
        client.get("/v1/call/good/price?symbol=ETH", headers=h)
    calls = client.get("/admin/runs/p", headers={"X-Admin-Token": ADMIN}).json()["calls"]
    assert all(c["mutant"] is None and c["body"]["price"] == 0 for c in calls if c["target"] == "zero" and c["status"] == 200)
    good = [c["mutant"]["original"] if c["mutant"] else c["body"]["price"] for c in calls if c["target"] == "good" and c["status"] == 200]
    assert good == [100.0] + [101.0] * 15
