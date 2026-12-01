import numpy as np

from gffs.e3e4_reanalysis import cluster_recall, strict_threshold


def test_strict_threshold_never_exceeds_target_even_with_ties():
    s = np.array([0.0] * 90 + [0.5] * 6 + [0.9] * 4)          # ties at 0.5: ">= quantile" would flag 10%
    t, rate = strict_threshold(s, 0.05)
    assert t == 0.5 and rate == 0.04 and (s > t).mean() <= 0.05
    t, rate = strict_threshold(np.zeros(10), 0.05)            # all equal: flags nobody
    assert rate == 0.0


def test_cluster_recall_resamples_whole_instances_and_supports_both_weightings():
    flags = np.array([1, 1, 1, 1, 0, 0])                       # instance 0 has 4 nodes, instance 1 has 2
    inst = np.array([0, 0, 0, 0, 1, 1])
    assert cluster_recall(flags, inst, np.array([0, 1])) == 4 / 6                       # node-weighted
    assert cluster_recall(flags, inst, np.array([0, 1]), equal_instances=True) == 0.5   # instance-weighted
    assert cluster_recall(flags, inst, np.array([1, 1])) == 0.0                          # a draw of instance 1 twice


def test_strict_threshold_hits_exact_boundaries_with_integer_counts():
    # Codex V3 (2026-11-26): 1 - rank/n gave 0.010000000000000009 > 0.01, so tau=99 and 0 alerts on scores 0..99.
    t, rate = strict_threshold(np.arange(100, dtype=float), 0.01)
    assert t == 98.0 and rate == 0.01
    s = np.arange(200_000, dtype=float)
    t, rate = strict_threshold(s, 0.01)
    assert (s > t).sum() == 2000 and rate == 0.01
    # ties at the boundary: the realised rate must fall below target rather than exceed it
    tied = np.array([0.0] * 97 + [0.5] * 2 + [0.9])          # 1% allowed = 1 score above
    t, rate = strict_threshold(tied, 0.01)
    assert t == 0.5 and rate == 0.01
    tied2 = np.array([0.0] * 98 + [0.9] * 2)                  # two tied at the top: cannot flag exactly 1%
    t, rate = strict_threshold(tied2, 0.01)
    assert t == 0.9 and rate == 0.0
