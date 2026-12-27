# Incentive CI for Assay

A small, **non-blocking** check that runs Assay's own scoring (`assay.validator.scorer:score_run`) against a
handful of scripted "hunters" and reports what each one would be paid. It exists to catch one kind of
regression early: a commit that makes a tested cheat pay again.

It is built on [`incentive-ci`](https://pypi.org/project/incentive-ci/) and scaffolded with:

```
incentive-ci init --scorer assay.validator.scorer:score_run
```

## What it checks

- Honest work is paid; garbage, a miner that stops, and a late joiner are not paid above the field.
- **The precision-padding cheat (SCORING_CHANGES v3 / issue #1).** A hunter that reports every answer as
  wrong and pads its claims with one genuine seller error asked over and over used to clear the precision
  gate with mostly-false claims. `test_precision_pad_sprayer_is_gated_out` asserts that this run earns
  **nothing** since scoring v3, where precision counts each seller error once. The test goes red
  on any commit that reopens the hole.

The tests build proxy logs in-process (the exact shape `score_run` reads, as in `tests/unit/test_scorer.py`):
no proxy, no network, no subprocess. They import and run only this repository's own `score_run`.

**Scope.** This suite wires the function Assay named for the check, `score_run` (per-run grading: the recall
and precision gates, and `value`). The cross-miner winner-take-all / standing-champion rule lives in
`round_weights`, and copy-resistance is an AST fingerprint over hunter source — both out of scope here.

## Run it locally

```
pip install "incentive-ci==0.4.8"
incentive-ci run tests/incentives                      # whom does the scoring pay?
incentive-ci mutants tests/incentives                  # which scoring rules does no test guard?
incentive-ci run tests/incentives --mutate scorer:equal_pay   # positive control: must FAIL
```

Without `incentive-ci` installed, a plain `pytest` skips this folder.

## In CI

`.github/workflows/incentive-ci.yml` runs it on every pull request and on push to `main`/`master`. It is
**non-blocking** (`continue-on-error: true`), uses a **read-only** token (`permissions: contents: read`),
uses **no secrets**, and pins the tool version. The earnings report is uploaded as a build artifact.

## How to remove it

Delete `.github/workflows/incentive-ci.yml` and the `tests/incentives/` directory. Nothing else depends on it.
