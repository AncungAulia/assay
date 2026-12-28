> **Judging Assay?** Open [JUDGE.md](JUDGE.md) first. It lists what to open, what to run, and the code and tests behind each main claim.

<div align="center">

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/assay-mark-white.svg"><img src="docs/readme/assay-mark.svg" alt="Assay" width="104" height="104"></picture>

# Assay

### A Bittensor subnet that pays miners to catch wrong answers from data APIs.

AI agents now **buy data per call**: a price, whether a date is a business day, a wallet balance. Nobody checks the answers. On Assay, miners write small **open-source hunters** that ask data sellers questions, compare the answers with **official sources**, and report the wrong ones. The validator runs every hunter on **the same exam**, plants errors it knows about to measure them, and **pays the best hunter**.

<br>

![Bittensor](https://img.shields.io/badge/Bittensor-testnet%20netuid%20743-1F1F1F?style=for-the-badge)
![SDK](https://img.shields.io/badge/bittensor%20SDK-11.3.11-444444?style=for-the-badge)
![Rounds](https://img.shields.io/badge/testnet%20rounds-152%20in%20a%20row-8A5A00?style=for-the-badge)
![Verify](https://img.shields.io/badge/verify-149%20MATCH%20%C2%B7%200%20MISMATCH-2E7D32?style=for-the-badge)
![Tests](https://img.shields.io/badge/tests-156%20unit-2E7D32?style=for-the-badge)
![Licence](https://img.shields.io/badge/licence-MIT-2E7D32?style=for-the-badge)

<br>

### Live now

| | |
|---|---|
| **Guide for judges** | **[JUDGE.md](JUDGE.md)** |
| **Subnet** | Bittensor testnet, **netuid 743**. The validator has run every 360 blocks (about 72 minutes) since 20 Dec 2026 |
| **Every round, published** | **[evidence/testnet-743/ROUNDS.md](evidence/testnet-743/ROUNDS.md)**: rounds 24175 to 24326, no gaps, weights set in 151 of 152. Round reports and the proxy log of every run are in the same folder |
| **Check it yourself** | `python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy` rescores every run offline: **149 MATCH, 0 MISMATCH, 3 INCOMPLETE** |
| **Attack benchmark** | **[benchmark/results.md](benchmark/results.md)**: spammers, copies, replays and guessers score 0; switching off one defence at a time shows which attack it stops |
| **Write a hunter** | **[docs/HUNTER_GUIDE.md](docs/HUNTER_GUIDE.md)**: one Python file, standard library only, no GPU, no server |
| **Hunters on chain** | [assay-hunter-repeat](https://github.com/AncungAulia/assay-hunter-repeat) (honest), [assay-hunter-copycat](https://github.com/AncungAulia/assay-hunter-copycat) (renamed copy), [assay-hunter-spammer](https://github.com/AncungAulia/assay-hunter-spammer) (reports everything), [assay-hunter-m4](https://github.com/AncungAulia/assay-hunter-m4) (written from the public guide only, locked on chain before it was tested) |
| **Scoring changes** | **[docs/SCORING_CHANGES.md](docs/SCORING_CHANGES.md)**, with the round that prompted each one |
| **Running costs** | **[docs/COSTS.md](docs/COSTS.md)**: about $2 a month of server, measured |

<br>

**[The problem](#the-problem)** ·
**[How a round works](#how-a-round-works)** ·
**[Why cheating does not pay](#why-cheating-does-not-pay)** ·
**[Receipts](#receipts-check-them-yourself)** ·
**[Mine on netuid 743](#mine-on-netuid-743)** ·
**[Run locally](#run-locally)** ·
**[Known limits](#known-limits)** ·
**[What's next](#whats-next)**

Built for the **2026 Bittensor Global Hackathon**, Track 1 (Build a Subnet).

</div>

---

## The problem

Agents that pay per call (for example over x402) trust whatever comes back. A holiday list that forgets a substitute holiday, a balance read from a stale node, or a price minutes old all look exactly like correct answers. The buyer has no cheap way to tell, and the seller often does not know either.

Checking every answer by hand does not scale. Checking it with one fixed script does not keep up, because each seller fails in its own way. Assay turns the checking into a competition:

1. **Miners publish hunters, not answers.** A hunter is code, pinned to a git commit on chain, so anyone can read what it does.
2. **The validator controls the exam.** Every hunter sees the same seller answers in a round, inside a sandbox with no internet.
3. **Planted errors measure every hunter.** The validator alters one answer in every eight. A hunter that reports too little or too much is caught.
4. **Only new real errors earn.** The reward grows with the number of distinct wrong answers a hunter finds in third-party APIs. A known error pays for 24 rounds after anyone first found it, then nothing: the reward is for discovery, not for repeating the same find.

## How a round works

| Step | What happens | Code |
|---|---|---|
| 1. Seed | Each round starts every 360 blocks. The exam seed is `sha256("assay-exam" \| netuid \| round \| start block hash)`, so anyone can recompute it | [`assay/protocol.py`](assay/protocol.py) |
| 2. Fetch | The validator reads each miner's commitment and fetches that exact commit (5 MB max, no symlinks). Identical code is caught by an AST fingerprint; the earlier commitment keeps it | [`assay/validator/fetch.py`](assay/validator/fetch.py) |
| 3. Sandbox | Each hunter runs alone: no internet, read-only disk, 1 CPU, 512 MB, 120 seconds, all capabilities dropped, unprivileged user | [`assay/validator/sandbox.py`](assay/validator/sandbox.py) |
| 4. Exam | The proxy serves seller answers and official references. Answers are recorded once per round, and every hunter gets the same recordings. One answer in every eight is altered by 3 to 15% (a yes/no is flipped) | [`assay/validator/proxy.py`](assay/validator/proxy.py) |
| 5. Score | `recall × precision² × value`. Below 0.5 recall or 0.6 precision the score is 0. `value` counts distinct real errors in third-party APIs first found in the last 24 rounds | [`assay/validator/scorer.py`](assay/validator/scorer.py) |
| 6. Weights | Winner takes all, if it beats the naive baseline and the standing champion by more than 10%. Otherwise the miner share is burned | [`assay/validator/scorer.py`](assay/validator/scorer.py) |

At most 30 distinct hunters run per round, earliest commitment first, so a flood of new hotkeys cannot stretch a round past its 72 minutes.

## Why cheating does not pay

10 simulated rounds per attack, every hunter run in the real sandbox and scored by the validator's own scorer ([benchmark/results.md](benchmark/results.md)).

| Hunter | Score | vs baseline |
|---|---|---|
| Naive baseline (one call per seller and symbol) | 9.67 ± 1.88 | 1.00× |
| Good hunter (samples each seller several times) | 14.75 ± 1.47 | 1.53× |
| Renamed copy of the good hunter | 14.75 ± 1.47, committed later, so it never takes the crown | 1.53× |
| Spammer, spray, mutant guesser, replay, lazy | 0 | 0× |

Then one defence at a time is switched off, with the attacker committed first (the worst case):

| Defence switched off | Attack | Honest hunter wins | Attacker wins |
|---|---|---|---|
| None | all attacks | **100%** | **0%** |
| Precision gate | report everything | 10% | 90% |
| Per-run call ids | replay last round's findings | 22% | 78% |
| Burn | submit the baseline code | n/a | paid 100% |
| Shared exam | renamed copy | 78% | 21% |
| Shared exam and 10% margin | renamed copy | 62% | 37% |
| Recall gate | all attacks | 100% | 0% |

The recall gate changed no outcome in these runs: the other defences already stop these attacks. We keep it so that a hunter has to look at every answer it receives, not only the few it can check cheaply.

### Reviewed from outside

Swift Bot Labs checked the scorer during the hackathon and found one hole: a hunter could report everything as wrong and pad its claims by asking one known seller error again and again, which lifted precision over the gate. It was reported privately, fixed the same day (scoring v3), and confirmed fixed by them: **[issue #1](https://github.com/AncungAulia/assay/issues/1)**. Their attack is kept as [`hunters/padder`](hunters/padder). Their note that one miner was being paid round after round for the same two known errors led to scoring v4.

Loophole then ran their search on the v4 scorer in their own simulation and found two more: a claim could name a field other than the answer (a seller's timestamp was compared with the price band), and `ETH`, `Eth` and `eth` counted as three seller errors. Both were reported privately and fixed the same day (scoring v5). Their next search found one more, in v5 itself: an empty field was filled in after the duplicate check, so one claim could count twice. Fixed the same day too (scoring v6). None had been used on testnet. Every change and the round that prompted it: [docs/SCORING_CHANGES.md](docs/SCORING_CHANGES.md).

## Receipts: check them yourself

### On testnet (netuid 743)

From [ROUNDS.md](evidence/testnet-743/ROUNDS.md), generated from the validator's own reports:

- **152 rounds in a row** (24175 to 24326), weights set on chain in 151.
- Since scoring v2 (round 24187, only third-party errors are paid): **140 rounds**: champion uid 4 (ours) in 114, **uid 5, an outside miner, in 11**, and 15 burned. The paid errors are in a free public holiday list: Japan's 2026-09-22 national holiday and 2027-03-22 substitute holiday are missing, so a business-day check built on it calls both days working days. The list's maintainers have been told.
- The renamed copy (uid 2) was rejected by the AST fingerprint in **140 miner-rounds**. The spammer (uid 3) was stopped by the gate every time.
- An outside miner joined in round 24287 with its own open-source hunter, focused on Japan, and took the champion spot from our own hunter in round 24301 when scoring added new regions and a second calendar.
- From scoring v4 (26 Dec 2026) a known error pays for 24 rounds only. The two Japan errors stopped paying after round 24311, and since then rounds burn until a hunter finds a new error, as designed.

### Verify it yourself

```bash
pip install -e .
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy
# also checks every round's start block hash against testnet:
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy --network test
```

For each round it recomputes the exam seed, checks that every altered answer matches the public seed, rescores every run from its proxy log, checks that the known-error ledger follows from the previous round, and recomputes the weights. Exit code 1 means a MISMATCH.

## Mine on netuid 743

You need a testnet wallet and a public GitHub repo with `hunt.py` at its root. The validator runs your code; you run nothing.

1. Read [docs/HUNTER_GUIDE.md](docs/HUNTER_GUIDE.md). Start from [hunters/naive](hunters/naive) or [hunters/repeat](hunters/repeat).
2. Try it against the local sandbox (needs Docker): `python scripts/hunt_local.py path/to/your/hunter`.
3. Register a hotkey: `btcli subnet register --netuid 743 --network test`.
4. Push your hunter, then publish the commit:

```bash
BT_NETWORK=test NETUID=743 BT_WALLET=<name> BT_WALLET_HOTKEY=<hotkey> \
  python -m assay.miner.commit --repo <owner>/<repo> --sha <40-hex commit>
```

It runs from the next round. Your result appears in the round reports.

## Run locally

```bash
pip install -e .[dev]
pytest                                   # 156 unit tests
python scripts/hunt_local.py hunters/naive hunters/repeat     # sandbox only, no chain
scripts/localnet.sh && scripts/bootstrap_local.sh             # a local chain with the subnet and 3 miners
python scripts/benchmark.py --reps 10    # the attack benchmark
```

## Repository

| Path | What |
|---|---|
| [`assay/validator/`](assay/validator) | round loop, fetch, sandbox, proxy, scorer |
| [`assay/protocol.py`](assay/protocol.py) | commitments, rounds, exam seed, planted errors |
| [`assay/verify.py`](assay/verify.py) | offline round verifier |
| [`assay/targets/`](assay/targets) | simulated sellers, used for practice and tests |
| [`assay/live.py`](assay/live.py), [`assay/facts.py`](assay/facts.py) | real prices, official holiday lists, chain balances |
| [`assay/miner/`](assay/miner) | publish a hunter commitment |
| [`hunters/`](hunters) | example hunters and the attackers from the benchmark |
| [`evidence/testnet-743/`](evidence/testnet-743) | round reports, proxy logs, chain snapshots |
| [`docs/`](docs) | hunter guide, costs, scoring changes |

## Known limits

- **Every miner on netuid 743 so far is ours**: an honest hunter, a renamed copy, a spammer and the blind-written m4. We are looking for outside miners.
- **One validator** (ours). Agreement between several validators is untested.
- **Three kinds of data**: prices, business days, balances on Base.
- **Most testnet rounds now burn.** The live data has had only two real errors so far, and since scoring v4 a known error stops paying after 24 rounds. A quiet subnet pays nobody, by design.
- **Rounds use simulated sellers plus free public APIs.** Purchases from real paid sellers were made separately and reported to those sellers first; the results will be published here in January.
- **Testnet only.**

## What's next

1. **Outside miners** on netuid 743, and a second validator to compare results with.
2. **Paid sellers inside the rounds**: the validator buys a fixed basket before hunters start, so ten hunters cost no more than one ([docs/COSTS.md](docs/COSTS.md)).
3. **More kinds of data**, each with an official source to check against.
4. **A public feed of wrong answers**, so buyers can see which sellers to trust before they pay.

## Credits

Parts of `assay/core/` and the localnet scripts come from the hackathon's Track 1 starter kit (MIT), see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Licence

MIT, see [LICENSE](LICENSE).
