# Judging Assay in a few minutes

Assay is a Bittensor subnet (testnet netuid 743) where miners compete with open-source hunters that
catch wrong answers from data APIs. Below: each main claim, where to see it, and the code and tests
behind it.

## 1. Read the idea (1 minute)

The top of [README.md](README.md): the problem, and the round in six steps.

## 2. Check the live subnet (2 minutes)

Open [evidence/testnet-743/ROUNDS.md](evidence/testnet-743/ROUNDS.md): every round since 20 Dec 2026,
its champion, scores and whether weights were set. Then recompute it yourself:

```bash
pip install -e .
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy
```

Expected last line: `149/152 rounds MATCH, 0 MISMATCH, 3 INCOMPLETE`. The three incomplete rounds are
explained in the table (two from before the seed was recorded, one missing log). Add `--network test`
to also check the block hashes on chain.

## 3. Try to cheat (3 minutes, needs Docker)

```bash
python scripts/hunt_local.py hunters/naive hunters/spammer hunters/replay hunters/escape
```

The spammer and the replay score 0, and the escape hunter's attempts to leave the sandbox are all blocked. The full benchmark, including switching off one defence at a time,
is in [benchmark/results.md](benchmark/results.md) (`python scripts/benchmark.py --reps 10`).

## Claims and where they are checked

| Claim | Code | Tests |
|---|---|---|
| The exam seed is public and recomputable | `exam_seed` in [assay/protocol.py](assay/protocol.py) | [tests/unit/test_protocol.py](tests/unit/test_protocol.py) |
| One answer in every eight is altered, from the public seed | `mutation_for` in [assay/protocol.py](assay/protocol.py) | [tests/unit/test_verify.py](tests/unit/test_verify.py) |
| Every hunter gets the same answers in a round | [assay/validator/proxy.py](assay/validator/proxy.py) | [tests/unit/test_proxy.py](tests/unit/test_proxy.py) |
| Gate, score and winner-take-all with burn | [assay/validator/scorer.py](assay/validator/scorer.py) | [tests/unit/test_scorer.py](tests/unit/test_scorer.py) |
| Copies are caught by an AST fingerprint | [assay/validator/fetch.py](assay/validator/fetch.py) | [tests/unit/test_fingerprint.py](tests/unit/test_fingerprint.py) |
| Hunters cannot reach the internet or the host | [assay/validator/sandbox.py](assay/validator/sandbox.py) | [hunters/escape](hunters/escape) tries every way out; each check should report `blocked` |
| At most 30 hunters per round, earliest first | [assay/validator/main.py](assay/validator/main.py) | [tests/unit/test_max_hunters.py](tests/unit/test_max_hunters.py) |
| Published rounds rescore to the same weights | [assay/verify.py](assay/verify.py) | [tests/unit/test_verify.py](tests/unit/test_verify.py) |

## What is not done yet

See [Known limits](README.md#known-limits): all miners so far are ours, there is one validator, and the
results from real paid sellers are published in January, after the sellers were told.
