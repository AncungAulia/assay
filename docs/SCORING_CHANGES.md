# Scoring changes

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
