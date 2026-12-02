"""E01 evaluator denominators (Codex P2): coverage and optimal share over ALL certified-feasible instances; gap only on
the common subset every policy solved; greedy failures on infeasible instances are 'no schedule found', not detection."""
from gffs.sched.learn import summarise


def o(key, label, found, makespan=None, optimum=None, valid=True):
    d = {"key": key, "label": label, "found": found}
    if found:
        d.update(valid=valid, makespan=makespan)
    if label == "optimal":
        d["optimum"] = optimum
    return d


def test_denominators():
    a = [o(1, "optimal", True, 10, 10), o(2, "optimal", True, 12, 10), o(3, "optimal", False, optimum=10), o(4, "infeasible", False)]
    b = [o(1, "optimal", True, 11, 10), o(2, "optimal", True, 10, 10), o(3, "optimal", True, 10, 10), o(4, "infeasible", True, 9, valid=False)]
    r = summarise({"a": a, "b": b})
    assert r["a"]["n_certified_feasible"] == 3 and abs(r["a"]["coverage"] - 2 / 3) < 1e-12
    assert abs(r["a"]["optimal_share_all_feasible"] - 1 / 3) < 1e-12          # 1 of 3, not 1 of the 2 it found
    assert abs(r["b"]["optimal_share_all_feasible"] - 2 / 3) < 1e-12
    assert r["a"]["n_common_subset"] == 2 == r["b"]["n_common_subset"]          # instance 3 excluded: a found nothing
    assert abs(r["a"]["mean_gap_common_subset"] - 0.1) < 1e-12 and abs(r["b"]["mean_gap_common_subset"] - 0.05) < 1e-12
    assert r["a"]["no_schedule_found_on_infeasible"] == 1 and r["b"]["schedule_returned_on_certified_infeasible"] == 1
    assert r["b"]["invalid_schedules_returned"] == 1 and r["a"]["no_schedule_found_on_feasible"] == 1


def test_invalid_schedule_does_not_count_as_coverage():
    a = [o(1, "optimal", True, 10, 10, valid=False)]
    r = summarise({"a": a})["a"]
    assert r["coverage"] == 0 and r["optimal_share_all_feasible"] == 0 and r["n_common_subset"] == 0


def test_paired_difference_counts_misses_as_zero_and_pairs_by_instance():
    from gffs.sched.learn import paired_difference
    a = [o(("f1", "t", i), "optimal", True, 10, 10) for i in range(4)] + [o(("f2", "t", 0), "optimal", False, optimum=5)]
    b = [o(("f1", "t", i), "optimal", True, 10 + (i % 2), 10) for i in range(4)] + [o(("f2", "t", 0), "optimal", True, 5, 5)]
    r = paired_difference(a, b, boots=200)
    assert r["n"] == 5 and abs(r["diff"] - (2 - 1) / 5) < 1e-12 and r["a_only"] == 2 and r["b_only"] == 1
