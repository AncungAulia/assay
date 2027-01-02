"""A sealed commitment's clock restarts when its payload changes (found in review, fixed with scoring v8)."""

import asyncio
from types import SimpleNamespace as NS

from assay.validator import main as m

CODE = "as1:10:o/r@" + "a" * 40


class Client:
    def __init__(self):
        self.c = None
        self.subnets = NS(metagraph=self.metagraph)

    async def metagraph(self, netuid, commitments=False):
        return NS(neurons=[NS(uid=9, hotkey="5ATT", coldkey="5COLD")])

    async def read(self, what, netuid, hotkey_ss58):
        return self.c


def _validator(tmp_path):
    v = object.__new__(m.Validator)
    v.s = NS(netuid=743)
    v.wallet = NS(hotkey=NS(ss58_address="5VAL"))
    v.state, v.first_seen, v.first_seen_path = tmp_path, {}, tmp_path / "first_seen.json"
    return v


def test_replacing_a_sealed_placeholder_restarts_its_clock(tmp_path):
    v, client = _validator(tmp_path), Client()
    client.c = NS(data=None, revealed=[], fields=[{"ciphertext": "placeholder"}])
    asyncio.run(v.read_submissions(client, 100))                             # early placeholder
    client.c = NS(data=None, revealed=[], fields=[{"ciphertext": "copy of the champion"}])
    asyncio.run(v.read_submissions(client, 500))                             # swapped in later
    client.c = NS(data=None, revealed=[{"data": CODE, "block": 700}], fields=[])
    subs = asyncio.run(v.read_submissions(client, 700))
    assert subs[9].first_seen == 500 and subs[9].coldkey == "5COLD"          # not 100


def test_an_unchanged_sealed_commitment_keeps_its_commit_block(tmp_path):
    v, client = _validator(tmp_path), Client()
    client.c = NS(data=None, revealed=[], fields=[{"ciphertext": "mine"}])
    asyncio.run(v.read_submissions(client, 100))
    asyncio.run(v.read_submissions(client, 300))
    client.c = NS(data=None, revealed=[{"data": CODE, "block": 700}], fields=[])
    assert asyncio.run(v.read_submissions(client, 700))[9].first_seen == 100
