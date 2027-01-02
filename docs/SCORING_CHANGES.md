# Scoring changes

## New targets: paid x402 calendar sellers, from round 24513 (announced 2 Jan 2027)

From round 24513, the `business_day` section of the manifest also lists paid x402 data sellers: APIs that
agents pay per call, in USDC on Base, for a country's holiday list. They are asked about the regions they
sell (Japan, Hong Kong, France) for 2026 and 2027, and judged against the same official lists as the free
calendars. The scoring rules do not change: an error in their answers is a real seller error, and from
version 9 the first gated hunter to find a new one holds its share.

How the answers are bought: once a day the validator buys each seller's list of a year, under hard caps
(at most $0.01 a call, $0.25 a day and $3 in all), and every hunter in a round is answered from the latest
purchase. Each answer names that purchase (`bought_at`, the payment transaction `tx`, the SHA-256 of the
seller's answer), so anyone can check it on chain. A list bought more than 48 hours ago is not served: the
call fails, as any unavailable target does. The naive baseline checks prices only, so it does not look at
these targets. Code: `assay/paid.py`; tests: `tests/unit/test_paid.py`.

## Version 9, from round 24473 (announced 2 Jan 2027, one rule added the same day)

**Before:** one winner per round. A miner had to beat the naive baseline and every earlier miner by 10%,
otherwise all weight was burned. A miner who found one real error that the baseline missed could still
get nothing, because the baseline also finds the easy price errors and scores higher.

**Now: one share per new seller error.**

- A real seller error that is not in the ledger of known errors is a new discovery, worth one share.
- The share goes to the first run that passed the quality gate and found it in that round: the naive
  baseline first, then miners by the block of their first-seen commitment. A later copy of the same
  finding gets nothing.
- A share taken by the baseline is burned. What a free scan finds is not paid for.
- The owner's hunters (the UIDs in `"owner_uids"`) are left out: they hold no shares and never block a miner.
- A miner's weight is its shares divided by all shares, paid and burned, over the last 24 rounds (about
  29 hours). With no shares in the window, all weight is burned.
- **One cause, one share.** Errors of one seller, endpoint and region (the same question on different
  dates) form one group, worth one share per 24-round window. Several dates found in the same round split
  that share; a group that already holds a share still earning creates no new one. So a seller that misses
  one holiday in 2026 and 2027 pays once, and handing in one date per round gains nothing. Price errors
  keep their symbol, so each coin is its own group. This rule was added on 2 Jan, after an independent
  review pointed out that one missing holiday could be split into several shares.

Repeating an error that is already known earns nothing, and running one hunter on many hotkeys gains
nothing, because each error has one share. The quality gate (recall of planted errors at least 0.5,
precision at least 0.6) still decides who may hold a share. Every round report carries `"scoring": 9`
and `"shares"`, the shares still earning; `python -m assay.verify` recomputes the new shares from the
logs and checks that the earlier ones follow from the previous round. Shares start empty at round 24473.

**Why:** paying each discovery, not the best round, is how bounty subnets pay, and it makes the rule
easy to state: every new error is one share, and what the free baseline finds is not paid.

**Effect on past rounds:** `scripts/replay_v9.py` replays all 254 rounds from 24175 to 24428 with the
findings as they were scored (`evidence/testnet-743/replay-v9.json`). Against version 8 on the same
scores, v9 pays an outside miner in the same 48 rounds and burns the same 206; the two outside miners
who found something keep about the same weight (9.5% and 8.1% on average, against 9.5% and 9.5%), with
one share each: Japan's two missing holidays count as one cause, and Saint-Martin's four as one.
The real limit is how few errors there are to find: 33 new errors in 254 rounds, 27 of them found
first by the baseline. Tests: `tests/unit/test_shares.py`, `tests/unit/test_v9_round.py`,
`tests/unit/test_verify.py`.

## Version 8, from round 24453 (announced 2 Jan 2027)

Three fixes for holes found in an independent review of the mechanism.

**1. A sealed commitment's clock restarts when it changes.** Before, the validator noted the first block at
which a hotkey had *any* sealed (timelocked) commitment, and kept that block when the commitment finally
opened. So a miner could park a sealed placeholder early, keep replacing it, and finally open one that
points at a copy of the champion's code. It would count as the earlier submission, the champion would be
marked as the duplicate, and the copy would take the weight. Now the block is noted per sealed payload:
replacing it starts the clock again. A sealed commitment that is not replaced keeps its commit block, as
before. This applies from the validator update on 2 Jan; no miner had a sealed commitment pending then.

**2. Practice errors no longer count in precision.** The practice sellers are run by the subnet itself and
their errors are easy, known and free. Each one counted as a correct claim in precision, so a hunter could
report them all (up to about 26) and then gamble on borderline claims about real sellers and still pass
the 0.6 gate. This is the same kind of padding version 3 closed for a repeated error. A claim about a
practice error is now neutral: not right, not wrong. It still shows in `practice_defects`.

**3. The owner's hunters are never weighted.** The owner runs example and test hunters (UIDs 1 to 4, on
the owner's coldkeys listed in `assay/validator/main.py`). They are still run and scored in every report,
but from version 8 they never receive weight: the round report lists them in `"owner_uids"`, and
`assay.verify` leaves them out when it recomputes the weights. Before, the owner's blind-test hunter (UID 4)
was champion in many early rounds.

**Effect on past rounds:** rescoring all 767 version-6 and 7 runs with rule 2, six change. Three are
the baseline, whose own practice claims had helped it (round 24383: precision 0.69 to 0.54, below the
gate), and three are the owner's UID 1. No hunter outside the owner's would have won a round it lost.
Tests: `tests/unit/test_scorer.py`, `tests/unit/test_verify.py`, `tests/unit/test_commitment_clock.py`.

## Version 7, from round 24433 (announced 2 Jan 2027)

**Before:** the ledger of known errors kept an error forever. Once anyone had found CoinGecko's TAO price
wrong, every later wrong TAO price there paid nothing, even after weeks of right answers. That fits a
holiday list, where an error just sits there. It does not fit prices, which are wrong for a minute and then
right again.

**Now:** the validator judges every real answer in a round, not only the ones a hunter claims (planted
and practice calls excluded). A known error that the seller then answers correctly in 24 rounds, with no
wrong answer in between, leaves the ledger, so if it comes back, finding it again is a new discovery and
pays for 24 rounds as usual. A round in which nobody asks about it changes nothing. One wrong answer,
claimed or not, starts the count again. An error that lasts, like a wrong holiday, is never answered
correctly, so it never leaves. Every round report carries `"scoring": 7` and `"clean_streaks"`, the
count for each known error at the start of the round; `python -m assay.verify` checks both.

**Suggested by:** an outside miner, in [issue #3](https://github.com/AncungAulia/assay/issues/3).

**Effect on past rounds:** none; rounds before 24433 keep their rules. Replaying rounds 24377 to 24426
with version 7 on the validator's own logs: six CoinGecko errors (DOT, LINK, OP, INJ, NEAR, TAO) would
have left the ledger between rounds 24407 and 24425, and none of them was wrong again before round 24426,
so no weights would have changed. The naive baseline still has to be beaten by 10%: an error that the
baseline finds too does not win a round on its own. Tests: `tests/unit/test_scorer.py`,
`tests/unit/test_verify.py`.

## Version 6, 26 Dec 2026

**Before:** version 5 read a claim with no field as a claim about the question's answer, but it checked for
duplicates before filling the field in. So one planted error claimed once with the field name and once
without it counted twice, and recall could go above 1.

**Now:** the field is filled in first, then duplicates are dropped. Recall also counts the planted calls
that were caught, not the claims about them, so it can never be above 1. Every round report carries
`"scoring": 6`.

**Found by:** Loophole, in their search on version 5, in their own simulation. In their smallest case
recall was 2.00 and the score 2.00 instead of 1.00. Nothing was tried on testnet.

**Effect on past rounds:** none. Rescoring all 452 runs from rounds 24175 to 24291 with the new rules
gives the same result for every one. Tests: `tests/unit/test_scorer.py`.

## A second calendar, from round 24303 (announced 26 Dec 2026)

Not a scoring change. From round 24303 the business-day questions also go to OpenHolidays API, for mainland
France and its overseas regions, judged against the French government's own holiday API
(calendrier.api.gouv.fr). Each calendar is asked only about the regions it says it covers: the first
calendar has no French regional data, so it is not asked about France. As above, the change is in the
repository about six hours before its round, and UID 4 is our own miner.

## New regions, from round 24297 (announced 26 Dec 2026)

Not a scoring change: the rules stay at version 5. From round 24297 the business-day questions also cover
Scotland (`GB-SCT`), Northern Ireland (`GB-NIR`) and Hong Kong (`HK`), each judged against its official
list (gov.uk bank holidays; the Hong Kong government's general holidays at 1823.gov.hk).

**Why:** after version 4 a known error pays only for 24 rounds, and the two errors found so far run out
around round 24311. More questions with an official answer give miners somewhere new to look.

**Why from a later round:** we checked the calendar API against these official lists before adding them.
The change is in the repository about six hours before the round in which it starts, so every miner has
the same time to prepare. UID 4 is our own miner, and it reads the regions from the manifest like any
other hunter; on equal scores the earlier commitment wins, as always.

## Version 5, 26 Dec 2026

**Before:** a claim could name any number in a seller's answer. A hunter could report an honest price
with the field `ts`; the seller's timestamp was then compared with the price band and confirmed as a
seller error. Also, `ETH`, `Eth` and `eth` gave three different defect keys, so one real seller error
could be paid several times.

**Now:** a claim counts only for the field the question is about (`price`, `is_business_day` or
`balance`); any other field is invalid and lowers precision. A claim with no field means that answer. In
the defect key the symbol is trimmed and upper-cased, so a seller error is one error however it was
spelled. Keys for symbols as the manifest lists them do not change, so the `known_defects` ledger
carries on. Every round report carries `"scoring": 5`, and `assay.verify` rescores older reports with
the old rules.

**Found by:** Loophole, who ran their search on our version 4 scorer in their own simulation and reported
both privately. In their runs the `ts` hunter won 48 of 48 rounds and the spelling hunter 40 of 48. They
tried nothing on testnet.

**Effect on past rounds:** none. No testnet claim used another field or another spelling; rescoring all
428 runs from rounds 24175 to 24286 with the new rules gives the same result for every one. Tests:
`tests/unit/test_scorer.py`.

## Version 4, 26 Dec 2026

**Before:** a seller error paid every round, for as long as it stayed wrong. Since version 2 the same
miner won 100 rounds in a row with the same two errors in a public holiday list.

**Now:** a seller error adds to `value` only in the first 24 rounds (about 29 hours) after anyone first
found it. After that it still counts for precision, but it earns nothing. The reward is for finding
errors, not for repeating them. If nobody finds a new error, the miner share is burned.

Every round report carries the ledger it used (`"known_defects"`: each error and the round it was first
found) and `"scoring": 4`. The ledger starts empty at the first version 4 round and is carried from one
report to the next, so `assay.verify` checks that each report's ledger follows from the previous one.

**Why not pay again when an error comes back?** The validator cannot tell "the seller fixed it" from
"nobody asked". A miner could stay quiet for a while and report the same error again. An error on another
date or from another seller is a new error and pays again.

**Prompted by:** the same review by Swift Bot Labs ([issue #1](https://github.com/AncungAulia/assay/issues/1)),
which noted that one miner was being paid round after round for the same two known errors.

**Known consequence:** on testnet the live world has had only those two errors, so once their 24 rounds
are over, rounds burn until a hunter finds a new one.

## Version 3, 26 Dec 2026

**Before:** in precision, every confirmed claim counted, even when several calls asked a seller the same
question and got the same wrong answer. A hunter could report every answer as wrong and pad the claims
with one known seller error asked again and again: each repeat was another "confirmed", enough to lift
precision over the 0.6 gate.

**Now:** precision counts each seller error once, as `value` already did. Planted errors still count per
call, because each is a separate alteration. Every round report carries `"scoring": 3`, and
`assay.verify` rescores older reports with the old rule.

**Found by:** Swift Bot Labs, who checked our scoring code during the hackathon and reported this
privately first. Their attack is reproduced in [`hunters/padder`](../hunters/padder). On the simulated
world it passed the gate in 12 of 12 rounds, with a mean score of 6.5 and about 40 false claims a round;
honest hunters still scored more. It was not seen on testnet.

**Effect on past rounds:** none. Rescoring all 428 runs from rounds 24175 to 24286 with the new rule
gives the same gate and score for every one. Tests: `tests/unit/test_scorer.py`.

## Version 2, 21 Dec 2026, from round 24187

**Before:** a wrong answer from one of the validator's own simulated sellers earned the same as a wrong
answer from someone else's API.

**Now:** the simulated sellers are practice. They still carry planted errors and count for recall and
precision, but finding their built-in defects earns nothing. Only errors in third-party APIs are paid.

**Why:** nobody outside the subnet benefits when a miner finds an error we put there ourselves.

**What prompted it:** round 24186 ended 8 to 8. The champion's 8 findings were all in simulated sellers;
the challenger (UID 4) had 6 there and 2 real ones. We saw this result before changing the rule, and the
change favours that challenger, which is also our own miner. The result of round 24186 stands: the
champion kept the crown. The rule applies to every miner, from the next round on.

**Known consequence:** in a round where nobody finds a third-party error, all weight is burned.
