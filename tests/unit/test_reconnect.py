"""The validator must survive a lost chain connection without skipping a round."""

import asyncio
from types import SimpleNamespace

import pytest

from assay.validator import main as m


class Stop(BaseException):
    pass


@pytest.fixture
def validator(tmp_path, monkeypatch):
    """`script`: what client.block() returns or raises, in order; the loop stops when it runs out."""
    v = object.__new__(m.Validator)
    v.s = SimpleNamespace(network="test", netuid=743, round_blocks=360, state_dir=str(tmp_path), world="live", spec_version=2, evidence_dir="")
    v.state, v.wallet, v.admin_token = tmp_path, None, "t"
    v.resumed, v.last_round, v.pending, v.failures = False, None, None, {}
    v.script, v.sessions, v.ran, v.outcomes = [], 0, [], []

    class Client:
        async def __aenter__(self):
            v.sessions += 1
            return self

        async def __aexit__(self, *_):
            return False

        async def block(self):
            if not v.script:
                raise Stop
            x = v.script.pop(0)
            if isinstance(x, Exception):
                raise x
            return x

    async def run_round(client):
        v.ran.append(v.sessions)
        x = v.outcomes.pop(0) if v.outcomes else {"round": 1, "weights": {4: 1.0}, "weights_set": True}
        if isinstance(x, Exception):
            raise x
        return x

    async def no_sleep(_):
        return None

    v.run_round = run_round
    v._wait_proxy = lambda: None
    monkeypatch.setattr(m.sandbox, "up", lambda *a: None)
    monkeypatch.setattr(m.bt, "Subtensor", lambda network: Client())
    monkeypatch.setattr(m.asyncio, "sleep", no_sleep)
    return v


def go(v):
    with pytest.raises(Stop):
        asyncio.run(v.run(False))


def test_lost_connection_between_rounds_reconnects_without_rerunning(validator):
    validator.script = [360, 360, ConnectionError("gone"), 361, 362]
    go(validator)
    assert (validator.sessions, validator.ran) == (2, [1])


def test_round_cut_off_halfway_is_run_again_on_a_new_connection(validator):
    validator.script = [360, 360, 361, 362]
    validator.outcomes = [ConnectionError("gone")]
    go(validator)
    assert (validator.sessions, validator.ran, validator.last_round) == (2, [1, 2], 1)


def test_round_that_keeps_failing_is_given_up_but_the_next_one_runs(validator):
    validator.script = [360, 360, 360, 360, 361, 720, 721]
    validator.outcomes = [ValueError("bad")] * 3
    go(validator)
    assert len(validator.ran) == 4 and validator.last_round == 2


def test_unset_weights_are_retried_after_a_reconnect(validator, monkeypatch):
    validator.script = [360, 360, ConnectionError("gone"), 361]
    validator.outcomes = [{"round": 1, "weights": {4: 1.0}, "weights_set": False}]
    sent = []

    async def set_weights(client, wallet, netuid, weights, version_key):
        sent.append(weights)
        return {"extrinsic_id": "1-1"}

    monkeypatch.setattr(m, "set_weights", set_weights)
    go(validator)
    assert sent == [{4: 1.0}] and validator.pending is None and (validator.state / "rounds" / "1.json").exists()
