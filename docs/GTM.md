# Go to market

What Assay sells, to whom, how it reaches them, and what has to be true before mainnet. Plans are
marked as plans; everything else links to evidence in this repository.

## Who pays

| Buyer | Their problem | What they buy |
|---|---|---|
| **Agent builders** that pay x402 sellers per call | An agent acts on whatever a seller returns. A wrong holiday or a stale balance looks exactly like a right one | Before choosing a seller: its audit. While running: the feed of wrong answers, to stop using a seller that starts failing |
| **x402 marketplaces and directories** | They list hundreds of sellers and cannot tell good from bad | Audits of the sellers they list, to rank them or mark the tested ones |
| **Sellers** | They often do not know their API is wrong until a customer complains | A private report before anything is published (free today), and later a sponsored audit and a badge for an API that stayed right |

## What is sold, and at what price

| Product | Price | Status |
|---|---|---|
| **Seller audit** over x402: every answer bought, how it was judged, the official value, the payment on chain and the hash of the answer | 0.01 USDC per seller | Built and tested ([`assay/report_api.py`](../assay/report_api.py)); first sale on Base Sepolia ([tx](https://sepolia.basescan.org/tx/0xdb5ed35bef18e7a952ff9b46865aefae70bc44afd0cb468e4cde4e6b1ae5da42)). Opens at assay402.xyz with the report on 5 to 6 Jan 2027 |
| **Feed of wrong answers**: each new error the subnet confirms, with its evidence | Plan: a monthly x402 subscription | Plan. The data already exists in every round report (`shares`, `known_defects`) |
| **Sponsored audit** of one API, funded by burning subnet tokens; the finder's reward is capped below the amount burned | Set by the sponsor | Plan (see [What's next](../README.md#whats-next)) |

## Why anyone would trust it

- Every round and every score can be recomputed offline from published files (`python -m assay.verify`).
- Every answer in an audit names the payment on chain and the SHA-256 of what the seller returned.
- Sellers see the findings first. In December 2026 we bought about $1 of answers from real x402 sellers on
  Base, found wrong ones, told the sellers privately, and three of them fixed their APIs before anything
  was published.

## How it reaches them

1. **Through the sellers.** Every audited seller gets a private report first. The December round showed
   that sellers answer and fix; a seller whose API stays right has a reason to point its buyers to the audit.
2. **Where x402 sellers are listed.** The audits are public pages and a paid API, so a directory or an agent
   framework can link or call them without a partnership.
3. **The Bittensor community.** Miners are the supply side: three outside miners joined netuid 743 from the
   public guide alone.

## Traction so far

| | |
|---|---|
| Real answers bought from x402 sellers | About $1 on Base, December 2026 |
| Sellers who fixed their API after our report | Three |
| Testnet rounds run and published | 254 in a row, 251 rescored to the same result |
| Outside miners | Three, each with its own hunter |
| Paying customers of the audits | **None yet.** The API opens with the report |

## Road to mainnet (plan)

| When | Step | Done when |
|---|---|---|
| January 2027 | Paid sellers in the exam (from round 24513), audits on sale | Rounds with paid sellers published and verified |
| February 2027 | Miners nominate what to check; a second validator | Two validators agree on published rounds |
| After that | Mainnet registration | At least one buyer paying for audits, and the subnet's costs covered by sales plus emissions |

Costs today: about $2 a month of server ([COSTS.md](COSTS.md)) and about $0.11 a day for the paid answers
in the exam, under caps of $0.25 a day and $3 in all.
