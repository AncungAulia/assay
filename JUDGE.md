# Judging Assay in a few minutes

Assay is a Bittensor subnet (testnet netuid 743) where miners compete with open-source hunters that
catch wrong answers from paid data APIs. Below: each main claim, where to see it, and the code and tests
behind it.

## 1. Read the idea (1 minute)

The top of [README.md](README.md): the problem, the round in six steps, and
[how miners are paid](README.md#how-miners-are-paid).

## 2. Check the live subnet (2 minutes)

Open [evidence/testnet-743/ROUNDS.md](evidence/testnet-743/ROUNDS.md): every round since 20 Dec 2026,
its champion, scores and whether weights were set. Then recompute it yourself:

```bash
pip install -e .
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy
```

Expected last line: `251/254 rounds MATCH, 0 MISMATCH, 3 INCOMPLETE` (as of round 24428; later rounds
are added as they are published). The three incomplete rounds are explained in the table: two from before
the seed was recorded, one missing log. Add `--network test` to also check the block hashes on chain.

## 3. Try to cheat (3 minutes, needs Docker)

```bash
python scripts/hunt_local.py hunters/naive hunters/spammer hunters/replay hunters/escape
```

The spammer and the replay score 0, and the escape hunter's attempts to leave the sandbox are all
blocked. The full benchmark, including switching off one defence at a time, is in
[benchmark/results.md](benchmark/results.md) (`python scripts/benchmark.py --reps 10`).

## 4. Which rules are live

The scoring rules change only at a round announced in [docs/SCORING_CHANGES.md](docs/SCORING_CHANGES.md)
beforehand, and every round report records its version (`"scoring"`). `assay.verify` rescores each round
with the rules of its version.

| Rounds | Version | Payout |
|---|---|---|
| up to 24432 | v6 | one winner per round, who must beat the baseline and the champion by 10% |
| 24433 to 24452 | v7 | the same, and a fixed price error leaves the ledger |
| 24453 to 24472 | v8 | the same, and the owner's uids are never weighted |
| from 24473 | v9 | one share per new seller error, to the first gated run that found it |
| from 24513 | v9 | and paid x402 calendar sellers are in the exam |

The effect of v9 on all 254 recorded rounds is replayed in
[evidence/testnet-743/replay-v9.json](evidence/testnet-743/replay-v9.json)
(`python scripts/replay_v9.py`).

## Claims and where they are checked

| Claim | Code | Tests |
|---|---|---|
| The exam seed is public and recomputable | `exam_seed` in [assay/protocol.py](assay/protocol.py) | [tests/unit/test_protocol.py](tests/unit/test_protocol.py) |
| One answer in every eight is altered, from the public seed | `mutation_for` in [assay/protocol.py](assay/protocol.py) | [tests/unit/test_verify.py](tests/unit/test_verify.py) |
| Every hunter gets the same answers in a round | [assay/validator/proxy.py](assay/validator/proxy.py) | [tests/unit/test_proxy.py](tests/unit/test_proxy.py) |
| Gate and score | `score_run` in [assay/validator/scorer.py](assay/validator/scorer.py) | [tests/unit/test_scorer.py](tests/unit/test_scorer.py) |
| One share per new error; the baseline's shares burn; splitting over hotkeys gains nothing | `round_shares`, `share_weights` in [assay/validator/scorer.py](assay/validator/scorer.py) | [tests/unit/test_shares.py](tests/unit/test_shares.py), [tests/unit/test_v9_round.py](tests/unit/test_v9_round.py) |
| The owner's uids are never weighted | [assay/validator/main.py](assay/validator/main.py) | [tests/unit/test_verify.py](tests/unit/test_verify.py), [tests/unit/test_v9_round.py](tests/unit/test_v9_round.py) |
| Copies are caught by an AST fingerprint | [assay/validator/fetch.py](assay/validator/fetch.py) | [tests/unit/test_fingerprint.py](tests/unit/test_fingerprint.py) |
| Hunters cannot reach the internet or the host | [assay/validator/sandbox.py](assay/validator/sandbox.py) | [hunters/escape](hunters/escape) tries every way out; each check should report `blocked` |
| At most 30 hunters per round, earliest first | [assay/validator/main.py](assay/validator/main.py) | [tests/unit/test_max_hunters.py](tests/unit/test_max_hunters.py) |
| Paid sellers are bought on a schedule under caps, and no hunter can spend the validator's money | [assay/paid.py](assay/paid.py), [assay/x402.py](assay/x402.py) | [tests/unit/test_paid.py](tests/unit/test_paid.py) |
| Assay's reports are sold over x402, one report per payment | [assay/report_api.py](assay/report_api.py) | [tests/unit/test_report_api.py](tests/unit/test_report_api.py) |
| Published rounds rescore to the same weights | [assay/verify.py](assay/verify.py) | [tests/unit/test_verify.py](tests/unit/test_verify.py) |

## What is not done yet

See [Known limits](README.md#known-limits): v9 and the paid sellers start at rounds 24473 and 24513, so
the recorded rounds ran under earlier rules; there is one validator; and the results from real paid
sellers are published on 5 to 6 Jan 2027, after the sellers were told.
