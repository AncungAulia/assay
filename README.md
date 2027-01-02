> **Judging Assay?** Open [JUDGE.md](JUDGE.md) first. It lists what to open, what to run, and the code and tests behind each main claim.

<div align="center">

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/assay-mark-white.svg"><img src="docs/readme/assay-mark.svg" alt="Assay" width="104" height="104"></picture>

# Assay

### A Bittensor subnet that pays miners to catch wrong answers from paid data APIs.

AI agents now **buy data per call**, over x402: a price, whether a date is a business day, a wallet balance. Nobody checks the answers. On Assay, miners write small **open-source hunters** that ask data sellers questions, compare the answers with **official sources**, and report the wrong ones. The validator runs every hunter on **the same exam**, plants errors it knows about to measure them, and pays **one share for every new real error**, to the first hunter that found it.

<br>

![Bittensor](https://img.shields.io/badge/Bittensor-testnet%20netuid%20743-1F1F1F?style=for-the-badge)
![SDK](https://img.shields.io/badge/bittensor%20SDK-11.3.11-444444?style=for-the-badge)
![Rounds](https://img.shields.io/badge/testnet%20rounds-254%20in%20a%20row-8A5A00?style=for-the-badge)
![Verify](https://img.shields.io/badge/verify-251%20MATCH%2C%200%20MISMATCH-2E7D32?style=for-the-badge)
![Tests](https://img.shields.io/badge/tests-218%20unit-2E7D32?style=for-the-badge)
![Licence](https://img.shields.io/badge/licence-MIT-2E7D32?style=for-the-badge)

<br>

### Live now

| | |
|---|---|
| **Guide for judges** | **[JUDGE.md](JUDGE.md)** |
| **Subnet** | Bittensor testnet, **netuid 743**. The validator has run every 360 blocks (about 72 minutes) since 20 Dec 2026 |
| **Every round, published** | **[evidence/testnet-743/ROUNDS.md](evidence/testnet-743/ROUNDS.md)**: rounds 24175 to 24428, no gaps, weights set in 253 of 254. Round reports and the proxy log of every run are in the same folder |
| **Check it yourself** | `python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy` rescores every run offline: **251 MATCH, 0 MISMATCH, 3 INCOMPLETE** |
| **Outside miners** | **Three**, each with its own open-source hunter written from the public guide (uids 5, 6 and 7). One of them was the first to find four errors in Saint-Martin's holiday list, before any hunter of ours |
| **Attack benchmark** | **[benchmark/results.md](benchmark/results.md)**: spammers, copies, replays and guessers score 0; switching off one defence at a time shows which attack it stops |
| **Write a hunter** | **[docs/HUNTER_GUIDE.md](docs/HUNTER_GUIDE.md)**: one Python file, standard library only, no GPU, no server |
| **Scoring changes** | **[docs/SCORING_CHANGES.md](docs/SCORING_CHANGES.md)**: each version, the round it starts, what prompted it and its effect replayed on past rounds |
| **Assay sells its reports** | A paid API ([`assay/report_api.py`](assay/report_api.py)) sells each seller's audit over x402 for 0.01 USDC. First sale on Base Sepolia: [`0xdb5ed35b…5da42`](https://sepolia.basescan.org/tx/0xdb5ed35bef18e7a952ff9b46865aefae70bc44afd0cb468e4cde4e6b1ae5da42). It opens at **assay402.xyz** when the seller report is published (5 to 6 Jan 2027) |
| **Running costs** | **[docs/COSTS.md](docs/COSTS.md)**: about $2 a month of server, measured |

<br>

**[The problem](#the-problem)** ·
**[How a round works](#how-a-round-works)** ·
**[How miners are paid](#how-miners-are-paid)** ·
**[Why cheating does not pay](#why-cheating-does-not-pay)** ·
**[Receipts](#receipts-check-them-yourself)** ·
**[Why a subnet](#why-a-subnet-and-not-a-script)** ·
**[Money](#where-the-money-comes-from)** ·
**[Mine](#mine-on-netuid-743)** ·
**[Known limits](#known-limits)**

Built for the **2026 Bittensor Global Hackathon**, Track 1 (Build a Subnet).

</div>

---

## The problem

Agents that pay per call (for example over x402) trust whatever comes back. A holiday list that forgets a substitute holiday, a balance read from a stale node, or a price minutes old all look exactly like correct answers. The buyer has no cheap way to tell, and the seller often does not know either.

In December 2026 we bought answers from real x402 sellers on Base, about $1 in all, and checked them against official sources. Several were wrong in ways an agent would act on, and three sellers fixed their APIs after we told them. The full results are published on 5 to 6 Jan 2027, after every seller had time to respond.

Assay turns this checking into a competition:

1. **Miners publish hunters, not answers.** A hunter is code, pinned to a git commit on chain, so anyone can read what it does.
2. **The validator controls the exam.** Every hunter sees the same seller answers in a round, inside a sandbox with no internet.
3. **Planted errors measure every hunter.** The validator alters one answer in every eight. A hunter that reports too little or too much is caught.
4. **Only new real errors earn.** Each error that nobody had found yet is one share, for the first hunter that found it. What a free scan finds is not paid.

## How a round works

| Step | What happens | Code |
|---|---|---|
| 1. Seed | Each round starts every 360 blocks. The exam seed is `sha256("assay-exam" \| netuid \| round \| start block hash)`, so anyone can recompute it | [`assay/protocol.py`](assay/protocol.py) |
| 2. Fetch | The validator reads each miner's commitment and fetches that exact commit (5 MB max, no symlinks). Identical code is caught by an AST fingerprint; the earlier commitment keeps it | [`assay/validator/fetch.py`](assay/validator/fetch.py) |
| 3. Sandbox | Each hunter runs alone: no internet, read-only disk, 1 CPU, 512 MB, 120 seconds, all capabilities dropped, unprivileged user | [`assay/validator/sandbox.py`](assay/validator/sandbox.py) |
| 4. Exam | The proxy serves seller answers and official references. Answers are recorded once per round, and every hunter gets the same recordings. One answer in every eight is altered by 3 to 15% (a yes/no is flipped) | [`assay/validator/proxy.py`](assay/validator/proxy.py) |
| 5. Gate | A hunter must catch at least half of the planted errors (recall 0.5) and be right in at least 60% of its claims (precision 0.6). Below that it holds nothing | [`assay/validator/scorer.py`](assay/validator/scorer.py) |
| 6. Shares and weights | Each real seller error not yet in the ledger of known errors is one share, for the first gated run that found it: the naive baseline first, then miners by commitment block. Weight = a miner's shares over all shares of the last 24 rounds | [`assay/validator/scorer.py`](assay/validator/scorer.py) |

At most 30 distinct hunters run per round, earliest commitment first, so a flood of new hotkeys cannot stretch a round past its 72 minutes.

## How miners are paid

From round 24473 (scoring v9, announced 2 Jan 2027):

- **A new error is one share.** The ledger lists every known seller error and the round it was first found. An error not in it is a discovery.
- **The first finder holds it.** Runs are taken in order: the naive baseline, then miners by the block of their first-seen commitment. A later copy of the same finding gets nothing.
- **The free scan earns nothing.** A share the baseline takes is burned, so a miner is paid only for what a free tool does not find.
- **The owner's hunters are left out.** Uids on the owner's coldkeys are scored but never weighted, and never block an outside miner.
- **One cause, one share.** Errors of one seller, endpoint and region on different dates form one group, worth one share per 24 rounds. A seller that misses one holiday in two years pays once, and handing in one date per round gains nothing.
- **Weight = shares over all shares, paid and burned, in the last 24 rounds** (about 29 hours). With no shares in that window, everything is burned.

Running one hunter on many hotkeys gains nothing (each error has one share), and repeating a known error earns nothing. Before v9 the round went to one winner who had to beat the baseline by 10%. Replaying all 254 recorded rounds with v9 gives the same 48 paying rounds as the old rule: on today's data the limit is how few errors there are to find, not the payout shape. That is why paid sellers enter the exam next ([replay](evidence/testnet-743/replay-v9.json), [`scripts/replay_v9.py`](scripts/replay_v9.py)).

**Paid x402 sellers enter the exam from round 24513.** Once a day the validator buys each paid calendar seller's holiday list for a year, under hard caps ($0.01 a call, $0.25 a day, $3 in all), and answers every hunter from that purchase. Each answer names the payment on chain. The wallet key stays on the validator host, and the cost is fixed by the schedule, so no hunter can spend the validator's money ([`assay/paid.py`](assay/paid.py)). The naive baseline checks prices only, so errors in these sellers are for miners to find.

## Why cheating does not pay

10 simulated rounds per attack, every hunter run in the real sandbox and scored by the validator's own scorer ([benchmark/results.md](benchmark/results.md), run on 24 Dec 2026 under the winner-take-all rule; the gates and fingerprint it measures are unchanged in v9).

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

Outside reviewers attacked the scorer during the hackathon, and every hole they found was fixed the same day:

- A hunter could report everything as wrong and pad its claims by asking one known seller error again and again (scoring v3, confirmed fixed by the reviewer in **[issue #1](https://github.com/AncungAulia/assay/issues/1)**). Their attack is kept as [`hunters/padder`](hunters/padder).
- A claim could name a field other than the answer, and `ETH`, `Eth` and `eth` counted as three errors (v5). An empty field was filled in after the duplicate check, so one claim could count twice (v6).
- An outside miner suggested that a fixed price error should leave the ledger ([issue #3](https://github.com/AncungAulia/assay/issues/3), v7). An independent review found that a sealed commitment could be backdated and that our own practice sellers could pad precision (v8).

None of these holes had been used on testnet. Every change, with the round that prompted it: [docs/SCORING_CHANGES.md](docs/SCORING_CHANGES.md).

## Receipts: check them yourself

### On testnet (netuid 743)

From [ROUNDS.md](evidence/testnet-743/ROUNDS.md), generated from the validator's own reports:

- **254 rounds in a row** (24175 to 24428), weights set on chain in 253.
- **Three outside miners** joined from rounds 24287, 24353 and 24411. The first (uid 5) took the champion spot from our own hunter in round 24301 with Japan's two missing holidays (2026-09-22 and 2027-03-22), which our blind-test hunter had found first. The second (uid 6) was the first hunter to find four errors in Saint-Martin's holiday list (May 2026 and 2027), in round 24353.
- The renamed copy (uid 2) was rejected by the AST fingerprint in **242 miner-rounds**. Miners were stopped by the recall/precision gate in **262 miner-rounds**, the spammer (uid 3) every time.
- From scoring v4 a known error pays for 24 rounds only, so rounds burn until a hunter finds a new error: 93 of 242 rounds since v2 burned.

### Verify it yourself

```bash
pip install -e .
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy
# also checks every round's start block hash against testnet:
python -m assay.verify evidence/testnet-743/rounds --logs evidence/testnet-743/proxy --network test
```

For each round it recomputes the exam seed, checks that every altered answer matches the public seed, rescores every run from its proxy log, checks that the known-error ledger (and from v9 the shares) follows from the previous round, and recomputes the weights. Exit code 1 means a MISMATCH.

## Why a subnet and not a script

A fixed script checks the questions it was written for. The hard part is knowing **where to look**: which seller, which endpoint, which region, which date. Each seller fails in its own way (a missing substitute holiday, a stale node, a decimal bug), and every question to a paid seller costs money.

Today the exam is small: three kinds of data and a few dozen sellers, so the validator could almost enumerate it. That is visible in the numbers: most new errors so far were price errors that the free baseline also finds. As the catalog grows to hundreds of paid sellers, asking everything stops being affordable, and the search is what miners are paid for. The next step makes that explicit: **miners nominate** the seller and question they suspect, and the validator buys only what is nominated to check it (see [What's next](#whats-next)).

## Where the money comes from

| | |
|---|---|
| **Buyers** | Agents and agent builders that pay x402 sellers per call, and the marketplaces that list those sellers |
| **Product** | An audit per seller: every answer bought, how it was judged, the official value, the payment on chain and the hash of the answer. Sold over x402 for 0.01 USDC ([`assay/report_api.py`](assay/report_api.py)), demo on Base Sepolia |
| **Sellers** | Sellers get a private report before anything is published. Three fixed their APIs after our December report |
| **Costs** | About $2 a month of server ([docs/COSTS.md](docs/COSTS.md)) and about $0.11 a day for the paid answers in the exam |
| **The loop** | Report sales pay for buying answers to test; tested answers make the reports worth buying. Emissions pay the miners for the search |

Buyers, pricing, channels, traction and the road to mainnet: **[docs/GTM.md](docs/GTM.md)**.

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
pytest                                   # 218 unit tests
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
| [`assay/paid.py`](assay/paid.py) | paid x402 sellers in the exam: daily purchase under caps |
| [`assay/x402.py`](assay/x402.py), [`assay/report_api.py`](assay/report_api.py) | buying over x402 with spending caps; selling Assay's reports |
| [`assay/miner/`](assay/miner) | publish a hunter commitment |
| [`hunters/`](hunters) | example hunters and the attackers from the benchmark |
| [`evidence/testnet-743/`](evidence/testnet-743) | round reports, proxy logs, chain snapshots, the v9 replay |
| [`docs/`](docs) | hunter guide, costs, scoring changes |

## Known limits

- **v9 and the paid sellers are new.** v9 pays from round 24473 and paid sellers enter at round 24513; the recorded rounds so far ran under earlier versions. Their rounds will be published here like the others.
- **Few errors to find so far.** 33 new errors in 254 rounds, 27 of them price errors the free baseline found first. Paid sellers and more kinds of data are the fix.
- **The owner is excluded by its coldkeys.** An owner could still mine from a new coldkey, as on any subnet; the owner's own hunters are public.
- **One validator** (ours). Agreement between several validators is untested.
- **Three kinds of data**: prices, business days, balances on Base.
- **Testnet only.**

## What's next

1. **Miners nominate what to check.** A miner names a seller and question it suspects; the validator buys only nominated answers and pays the first finder. The search moves to miners, and the cost stays fixed.
2. **Sponsored audits.** A seller or buyer can fund an audit of one API by burning subnet tokens. The finder's reward is capped below the amount burned, so funding an audit of your own API and "finding" its errors always loses money.
3. **A public feed of wrong answers and a trust badge** for sellers whose APIs were tested for a long time without an error.
4. **Mainnet**, after a second validator and at least one paying buyer of the reports.

## Credits

Parts of `assay/core/` and the localnet scripts come from the hackathon's Track 1 starter kit (MIT), see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Licence

MIT, see [LICENSE](LICENSE).
