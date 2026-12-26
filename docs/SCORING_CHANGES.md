# Scoring changes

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
