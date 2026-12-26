# What it costs to run

Measured on the testnet validator on 21 Dec 2026 (rounds 24187 to 24190, one baseline and three distinct hunters
per round), unless marked as an estimate.

| | Measured |
|---|---|
| Server | 2 CPUs, 4 GB RAM, Rp32,000 a month (about $2) |
| Memory in use | validator 53 MB, proxy 43 MB, seller gateway 44 MB |
| Rounds | 20 a day (360 blocks of 12 seconds) |
| Calls per hunter | 96 to 396 of the 400 allowed |
| Time per hunter | 1 to 53 seconds, stopped at 120 |
| Download per round | about 23 MB, nearly all free exchange quotes |
| State per round | 48 KB |

**Hunters per round.** They run one after another and a round lasts 72 minutes. If every hunter used its full
120 seconds, 35 would fit. More would need a second worker or a shorter limit.

**Miners** need no server. They publish a commit and pay the registration fee (0.0005 test TAO in December).

## Buying from paid sellers

The endpoints we checked cost $0.002 a call at the median and about $0.003 on average.

All hunters in a round get the same answers from one shared exam, so **ten miners cost the validator no more than
one, as long as the validator decides what is bought**. It must not buy whatever a hunter asks for: in these
rounds the hunters asked one free calendar about 153 separate dates per round. At $0.002 each, that would be
$0.31 a round, or $6 a day for a single seller.

So purchases should be a fixed basket, bought before the hunters start. One purchase of a year's holiday list
answers questions about all 365 days.

| Basket per round (estimate, $0.003 a purchase) | A day | A month |
|---|---|---|
| 2 purchases | $0.12 | $3.60 |
| 4 purchases | $0.24 | $7.20 |
| 10 purchases | $0.60 | $18 |
| 50 purchases | $3.00 | $90 |

Buying each basket once a day and reusing it for that day's 20 rounds divides these numbers by 20. The live
rounds do not buy anything yet; these purchases have been made separately so far (results published in January).
