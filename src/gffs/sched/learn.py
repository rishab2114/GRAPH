"""E01 learner v0: a priority rule for the serial schedule-generation scheme, learned by imitating certified optimal
schedules (pairwise ranking of task features). Evaluated on held-out composition families against fixed rules.

    python -m gffs.sched.learn        # -> results/e01_learner_v0.json
"""
from __future__ import annotations

import json
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from gffs.sched.heuristic import serial_sgs
from gffs.sched.spec import compile_spec

FEATURES = ["duration", "demand_share", "n_succ", "n_pred", "tail", "head", "slack", "release", "has_deadline",
            "deadline_slack", "calendar_overlap"]


def task_features(inst) -> pd.DataFrame:
    t = inst.by_id()
    g = nx.DiGraph(); g.add_nodes_from(t); g.add_edges_from(inst.precedence)
    order = list(nx.topological_sort(g))
    head, tail = {}, {}
    for k in order:
        head[k] = max([t[k].release] + [head[p] + t[p].duration for p in g.predecessors(k)])
    for k in reversed(order):
        tail[k] = t[k].duration + max([tail[s] for s in g.successors(k)], default=0)
    cap = inst.capacity
    cal = inst.calendar
    rows = {}
    for k in t:
        lf = t[k].deadline if t[k].deadline is not None else inst.horizon
        overlap = sum(max(0, min(e, head[k] + t[k].duration + 5) - max(s, head[k])) for s, e, _ in cal)
        rows[k] = [t[k].duration, t[k].demand / cap, len(nx.descendants(g, k)), len(nx.ancestors(g, k)), tail[k], head[k],
                   inst.horizon - head[k] - tail[k], t[k].release, int(t[k].deadline is not None),
                   (lf - head[k] - t[k].duration) if t[k].deadline is not None else inst.horizon, overlap]
    return pd.DataFrame.from_dict(rows, orient="index", columns=FEATURES)


def pairwise_examples(inst, starts: dict) -> tuple[np.ndarray, np.ndarray]:
    """For each ordered pair with different optimal starts: x = phi(a) - phi(b), y = 1 if a starts first."""
    f = task_features(inst)
    X, y = [], []
    ids = list(starts)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if starts[a] == starts[b]:
                continue
            d = (f.loc[a] - f.loc[b]).to_numpy(float)
            first = int(starts[a] < starts[b])
            X += [d, -d]; y += [first, 1 - first]
    return np.array(X).reshape(-1, len(FEATURES)), np.array(y)


def fit_priority(Xs, ys) -> np.ndarray:
    X, y = np.vstack(Xs), np.concatenate(ys)
    mu, sd = np.zeros(X.shape[1]), X.std(0) + 1e-9               # pairwise differences are centred by construction
    m = LogisticRegression(max_iter=2000, fit_intercept=False).fit(X / sd, y)
    return m.coef_[0] / sd


def policy_schedule(inst, w: np.ndarray):
    f = task_features(inst)
    score = dict(zip(f.index, f.to_numpy(float) @ w))
    return serial_sgs(inst, priority=lambda k: -score[k])         # highest learned "starts first" score is scheduled first


RULES = {
    "deadline_rule": None,                                          # serial_sgs default: earliest deadline, then longest
    "latest_finish": lambda inst, f: (lambda k: f.loc[k, "head"] + f.loc[k, "slack"]),
    "most_successors": lambda inst, f: (lambda k: -f.loc[k, "n_succ"]),
    "random": None,
}


def outcomes(rows, make_priority) -> list[dict]:
    """Per instance: what the policy returned, checked by the independent verifier (never trusted on its own)."""
    from gffs.sched.verify import verify
    out = []
    for r in rows:
        inst = compile_spec(r["spec"]); tgt = r["target"]
        st = make_priority(inst)
        o = {"key": (r["family"], r["template"], r["seed"]), "label": tgt["status"], "found": st is not None}
        if st is not None:
            bad = verify(inst, st)
            o["valid"] = not bad
            o["makespan"] = max(st[t.id] + t.duration for t in inst.tasks)
        if tgt["status"] == "optimal":
            o["optimum"] = tgt["makespan"]
        out.append(o)
    return out


def summarise(per_policy: dict[str, list[dict]]) -> dict:
    """Denominators fixed in docs/e01-scheduling.md ("Learner v0 denominators", committed before any learner score):
    - coverage and optimal share over ALL certified-feasible instances (a policy that finds nothing scores 0 there);
    - mean relative gap only on the COMMON subset where every policy returned a valid schedule;
    - on certified-infeasible instances a greedy policy can only report "no schedule found"; it proves nothing, so the
      count is reported as a sanity check (any schedule returned there is a verifier or label error), not as detection."""
    feas_keys = {o["key"] for o in next(iter(per_policy.values())) if o["label"] == "optimal"}
    common = set(feas_keys)
    for outs in per_policy.values():
        common &= {o["key"] for o in outs if o["label"] == "optimal" and o.get("valid")}
    res = {}
    for name, outs in per_policy.items():
        feas = [o for o in outs if o["label"] == "optimal"]; inf = [o for o in outs if o["label"] == "infeasible"]
        valid = [o for o in feas if o.get("valid")]
        gaps = [(o["makespan"] - o["optimum"]) / o["optimum"] for o in feas if o["key"] in common]
        res[name] = {"n_certified_feasible": len(feas), "coverage": len(valid) / len(feas) if feas else None,
                     "optimal_share_all_feasible": sum(o["makespan"] == o["optimum"] for o in valid) / len(feas) if feas else None,
                     "no_schedule_found_on_feasible": sum(not o["found"] for o in feas),
                     "invalid_schedules_returned": sum(o["found"] and not o.get("valid") for o in outs),
                     "n_common_subset": len(common),
                     "mean_gap_common_subset": float(np.mean(gaps)) if gaps else None,
                     "median_gap_common_subset": float(np.median(gaps)) if gaps else None,
                     "n_certified_infeasible": len(inf),
                     "no_schedule_found_on_infeasible": sum(not o["found"] for o in inf),
                     "schedule_returned_on_certified_infeasible": sum(o["found"] for o in inf)}
    return res


def paired_difference(a: list[dict], b: list[dict], boots: int = 2000, seed: int = 0) -> dict:
    """Primary comparison: optimal share (over all certified-feasible) of policy a minus policy b, paired by instance;
    95% bootstrap interval resampling instances within each family (families are the split unit)."""
    fa = {o["key"]: o for o in a if o["label"] == "optimal"}; fb = {o["key"]: o for o in b if o["label"] == "optimal"}
    keys = sorted(fa)
    hit = lambda o: float(bool(o.get("valid")) and o["makespan"] == o["optimum"])
    d = np.array([hit(fa[k]) - hit(fb[k]) for k in keys]); fam = np.array([k[0] for k in keys])
    rng = np.random.default_rng(seed); groups = [np.flatnonzero(fam == f) for f in np.unique(fam)]
    draws = [np.concatenate([g[rng.integers(0, len(g), len(g))] for g in groups]) for _ in range(boots)]
    bs = np.array([d[i].mean() for i in draws])
    return {"diff": float(d.mean()), "ci95": [float(x) for x in np.percentile(bs, [2.5, 97.5])], "n": len(keys),
            "a_only": int((d > 0).sum()), "b_only": int((d < 0).sum())}


def evaluate_rule(rows, make_priority) -> dict:
    """Single-policy view (kept for callers); the comparison uses summarise() over all policies at once."""
    return summarise({"p": outcomes(rows, make_priority)})["p"]


def main() -> dict:
    from gffs.sched.dataset import OUT, held_out_families
    rows = [json.loads(l) for l in OUT.read_text().splitlines()]
    test_f = held_out_families()
    train = [r for r in rows if r["family"] not in test_f and r["target"]["status"] == "optimal"]
    test = [r for r in rows if r["family"] in test_f and r["target"]["status"] in ("optimal", "infeasible")]
    Xs, ys = zip(*[pairwise_examples(compile_spec(r["spec"]), r["target"]["starts"]) for r in train])
    w = fit_priority(list(Xs), list(ys))
    rng = np.random.default_rng(0)
    policies = {
        "learned_v0": lambda inst: policy_schedule(inst, w),
        "deadline_rule": lambda inst: serial_sgs(inst),
        "latest_finish": lambda inst: (lambda f: serial_sgs(inst, priority=lambda k: f.loc[k, "head"] + f.loc[k, "slack"]))(task_features(inst)),
        "most_successors": lambda inst: (lambda f: serial_sgs(inst, priority=lambda k: -f.loc[k, "n_succ"]))(task_features(inst)),
        "random": lambda inst: (lambda r_: serial_sgs(inst, priority=lambda k: r_[k]))({t.id: rng.random() for t in inst.tasks}),
    }
    train_eval = [r for r in rows if r["family"] not in test_f and r["target"]["status"] in ("optimal", "infeasible")]
    fixed = ["deadline_rule", "latest_finish", "most_successors"]
    tr_out = {k: outcomes(train_eval, p) for k, p in policies.items()}
    tr = summarise(tr_out)
    best = max(fixed, key=lambda k: (tr[k]["optimal_share_all_feasible"], k))        # chosen on TRAINING families only
    te_out = {k: outcomes(test, p) for k, p in policies.items()}
    out = {"split": {"held_out_families": sorted(test_f), "train_instances": len(train), "test_instances": len(test),
                     "train_families": sorted({r["family"] for r in train}), "family_overlap": len({r["family"] for r in train} & test_f)},
           "weights": dict(zip(FEATURES, map(float, w))),
           "best_fixed_rule_chosen_on_training": best,
           "primary_learned_minus_best_fixed": paired_difference(te_out["learned_v0"], te_out[best]),
           "secondary_learned_minus_random": paired_difference(te_out["learned_v0"], te_out["random"]),
           "test": summarise(te_out), "train_in_distribution": tr}
    Path("results/e01_learner_v0.json").write_text(json.dumps(out, indent=1))
    print("best fixed rule (chosen on training):", best, "| primary:", out["primary_learned_minus_best_fixed"])
    for part in ("test", "train_in_distribution"):
        print(part)
        for k, v in out[part].items():
            g = v["mean_gap_common_subset"]
            print(f"  {k:16s} coverage {v['coverage']:.3f}  optimal(all feasible) {v['optimal_share_all_feasible']:.3f}  "
                  f"gap(common n={v['n_common_subset']}) {None if g is None else round(g, 4)}  invalid {v['invalid_schedules_returned']}")
    return out


if __name__ == "__main__":
    main()
