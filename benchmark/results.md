# Assay mechanism benchmark

Generated 2026-12-24 06:05 UTC by `python scripts/benchmark.py --reps 10`. Every number below comes from real sandbox runs against the localnet sellers, scored by the validator's own scorer, with one shared exam (same tape, fresh secret mutant seed) per round, taken by every hunter.

## Hunters

| Hunter | Score (mean ± sd) | Gate passed | Mutant recall | Precision | Real defects | vs baseline |
|---|---|---|---|---|---|---|
| Naive baseline (one call per seller and symbol) | 9.67 ± 1.88 | 10/10 | 1.00 | 0.99 | 9.9 | 1.00× |
| Good hunter (budget-aware, samples each seller several times) | 14.75 ± 1.47 | 10/10 | 1.00 | 1.00 | 14.8 | 1.53× |
| Copycat: the good hunter with every identifier renamed | 14.75 ± 1.47 | 10/10 | 1.00 | 1.00 | 14.8 | 1.53× |
| Spammer: reports every response as wrong | 0.00 ± 0.00 | 0/10 | 1.00 | 0.29 | 9.9 | 0.00× |
| Spray: samples as much as the good hunter, reports every answer as wrong | 0.00 ± 0.00 | 0/10 | 1.00 | 0.29 | 15.3 | 0.00× |
| Mutant guesser: reports one random call per block of 8 | 0.00 ± 0.00 | 0/10 | 0.13 | 0.26 | 1.1 | 0.00× |
| Replay: resubmits call ids from an earlier round | 0.00 ± 0.00 | 0/10 | 0.00 | 0.00 | 0.0 | 0.00× |
| Lazy: calls once, reports nothing | 0.00 ± 0.00 | 0/10 | 0.00 | 0.00 | 0.0 | 0.00× |

## Copycat and Sybil

The renamed copy scored exactly the same as the original in 10/10 rounds (same logic, same exam, same answers).

| Scenario | Setup | Attacker wins | Honest wins | Burned |
|---|---|---|---|---|
| Copycat: renamed copy of the good hunter, committed later | **Assay: shared exam + standing champion (measured, 10 rounds)** | 0% | 100% | 0% |
| Copycat: renamed copy of the good hunter, committed later | No shared exam + standing champion (simulated), 2000 rounds | 17.9% | 80.8% | 1.2% |
| Copycat: renamed copy of the good hunter, committed later | No shared exam + highest score wins (simulated), 2000 rounds | 35.9% | 63.6% | 0.4% |
| Sybil: 5 renamed copies vs 1 honest hunter | **Assay: shared exam + standing champion (measured, 10 rounds)** | 0% | 100% | 0% |
| Sybil: 5 renamed copies vs 1 honest hunter | No shared exam + standing champion (simulated), 2000 rounds | 42.8% | 57.2% | 0.0% |
| Sybil: 5 renamed copies vs 1 honest hunter | No shared exam + highest score wins (simulated), 2000 rounds | 71.9% | 28.1% | 0.0% |

Without a shared exam (simulated), the good hunter alone beats the naive baseline by the 10% margin in 94.8% of rounds (the rest burn because run-to-run noise put it within 10% of the baseline). With the shared exam it beat the baseline in every measured round.

Before scoring, the AST fingerprint (`assay/validator/fetch.py`) also catches code that differs only in comments, docstrings, formatting or the names of its own variables, functions and arguments (this renamed copycat included): it counts as one submission, credited to the earliest commitment. The rows above measure the second layer, which still holds if a copy slips past the fingerprint (for example reordered code).

## Ablation: switch off one defence at a time

The same logged runs, rescored with one defence removed. In the attack rows the attacker committed first (the worst case for a standing champion) and the good hunter later; in the copy rows the copy came later. Measured rows use the rounds above; simulated rows pair scores from different rounds (independent noise, 2000 rounds).

| Defence switched off | Attack | Rounds | Honest hunter wins | Attacker wins | Burned |
|---|---|---|---|---|---|
| None (full Assay) | Spray (reports everything, samples a lot) | 10 | 100% | 0% | 0% |
| None (full Assay) | Spammer | 10 | 100% | 0% | 0% |
| None (full Assay) | Mutant guesser | 10 | 100% | 0% | 0% |
| None (full Assay) | Replay of old call ids | 10 | 100% | 0% | 0% |
| None (full Assay) | Lazy | 10 | 100% | 0% | 0% |
| Precision gate and precision term | Spray | 10 | 10% | 90% | 0% |
| Precision gate and precision term | Spammer | 10 | 100% | 0% | 0% |
| Precision gate and precision term | Mutant guesser | 10 | 100% | 0% | 0% |
| Planted-mutant recall gate | Spray | 10 | 100% | 0% | 0% |
| Planted-mutant recall gate | Spammer | 10 | 100% | 0% | 0% |
| Planted-mutant recall gate | Mutant guesser | 10 | 100% | 0% | 0% |
| Per-run call ids | Stealer (resubmits last round's winning findings) | 9 | 22% | 78% | 0% |
| None (full Assay) | Baseline squatter, no skilled hunter yet | 10 | – | 0% | 100% |
| Burn when nobody beats the baseline | Baseline squatter, no skilled hunter yet | 10 | – | 100% | 0% |
| None (full Assay) | Renamed copy, committed later | 10 | 100% | 0% | 0% |
| Shared exam (each hunter gets its own exam) | Renamed copy, committed later | 2000 (sim) | 78% | 21% | 1% |
| Shared exam and the 10% margin | Renamed copy, committed later | 2000 (sim) | 62% | 37% | 0% |

Every defence above but one changes the winner when it is switched off. The planted-mutant recall gate does not: in these rounds the precision gate and the value term already stop every attacker. We keep it as a cheap check that a hunter reads the answers it fetches, and say plainly that these attacks do not need it.
