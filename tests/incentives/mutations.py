"""Careless commits to Assay's scoring that this suite should catch. Run: incentive-ci mutants tests/incentives

Each entry is (file, the code as it is now, the code after the commit). The file is relative to ROOT in
adapter.py (the repo root), and the old code must appear in it exactly once. The tests run once per entry with
that change made in memory; your files are not touched. "SURVIVED" means such a commit would pass the checks.
Scaffolded by `incentive-ci init --scorer` (incentive-ci 0.4.7); this file is read as text, so plain strings only.
"""

MUTATIONS = {
    # Revert the v3 precision fix (reopen the known padding hole). test_precision_pad_sprayer_is_gated_out catches it.
    "no_distinct_precision": ("assay/validator/scorer.py", "distinct_precision: bool = True", "distinct_precision: bool = False"),
    # Drop the precision gate entirely: sprayers would pass. The precision tests catch it.
    "no_precision_gate": ("assay/validator/scorer.py", "min_precision: float = 0.6", "min_precision: float = 0.0"),
    # Drop the recall gate: a miner that misses planted mutants would pass. test_garbage_earns_almost_nothing catches it.
    "no_recall_gate": ("assay/validator/scorer.py", "min_recall: float = 0.5", "min_recall: float = 0.0"),
}
