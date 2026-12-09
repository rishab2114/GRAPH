"""E01 learner v1: step-wise imitation of dispatch decisions inside the serial schedule-generation scheme, with DAgger.
Protocol fixed in docs/e01-scheduling.md ("Learner v1", committed before this file).

    python -m gffs.sched.learn_v1        # -> results/e01_learner_v1.json
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from gffs.sched.heuristic import serial_sgs
from gffs.sched.learn import FEATURES, fit_priority, outcomes, paired_difference, pairwise_examples, policy_schedule, \
    summarise, task_features
from gffs.sched.spec import Instance, compile_spec

DYN = ["prec_est", "feasible_start", "prec_est_minus_min", "feasible_start_minus_min"]
ALL = FEATURES + DYN
DAGGER_ROUNDS = 2
OUT = Path("results/e01_learner_v1.json")


def _feasible_start(inst: Instance, t, k, est, usage):
    s = est
    while s + t[k].duration <= inst.horizon:
        if all(usage[u] + t[k].demand <= inst.cap(u) for u in range(s, s + t[k].duration)):
            return s
        s += 1
    return s


def dispatch_sgs(inst: Instance, choose, record=None) -> dict | None:
    """The serial scheme of heuristic.serial_sgs, but the next task is picked by choose(state) from the ready set.
    state = (ready ids sorted, feature matrix rows aligned with ready, starts so far). record(state) is called first."""
    t = inst.by_id()
    stat = task_features(inst)
    preds = {k: [a for a, b in inst.precedence if b == k] for k in t}
    lagp = {k: [(a, l) for a, b, l in inst.lags if b == k] for k in t}
    usage = [0] * (inst.horizon + 1)
    starts: dict[str, int] = {}
    while len(starts) < len(t):
        ready = sorted(k for k in t if k not in starts and all(p in starts for p in preds[k] + [a for a, _ in lagp[k]]))
        est = {k: max([t[k].release] + [starts[p] + t[p].duration for p in preds[k]] + [starts[a] + l for a, l in lagp[k]])
               for k in ready}
        fs = {k: _feasible_start(inst, t, k, est[k], usage) for k in ready}
        me, mf = min(est.values()), min(fs.values())
        F = np.array([list(stat.loc[k].to_numpy(float)) + [est[k], fs[k], est[k] - me, fs[k] - mf] for k in ready])
        state = (ready, F, dict(starts))
        if record is not None:
            record(state)
        k = choose(state)
        s = fs[k]
        if s + t[k].duration > inst.horizon or (t[k].deadline is not None and s + t[k].duration > t[k].deadline):
            return None
        for u in range(s, s + t[k].duration):
            usage[u] += t[k].demand
        starts[k] = s
    return starts


def expert_choice(opt_starts: dict):
    return lambda state: min(state[0], key=lambda k: (opt_starts[k], k))


def linear_choice(w: np.ndarray):
    return lambda state: state[0][int(np.argmax(state[1] @ w))] if len(state[0]) else None


def step_examples(state, label: str):
    ready, F, _ = state
    if len(ready) < 2:
        return []
    i = ready.index(label)
    return [F[i] - F[j] for j in range(len(ready)) if j != i]


def collect(rows, roll_policy):
    """Roll in with roll_policy (None = the expert itself); label every visited state with the expert rule."""
    X = []
    for r in rows:
        inst = compile_spec(r["spec"]); opt = r["target"]["starts"]; exp = expert_choice(opt)
        states = []
        dispatch_sgs(inst, roll_policy or exp, record=states.append)
        for s in states:
            X += step_examples(s, exp(s))
    return X


def fit_dispatch(X: list) -> np.ndarray:
    if not X:
        raise ValueError("no step with two or more ready tasks: nothing to learn from")
    D = np.array(X); D = np.vstack([D, -D]); y = np.r_[np.ones(len(X)), np.zeros(len(X))]
    sd = D.std(0) + 1e-9
    m = LogisticRegression(max_iter=5000, fit_intercept=False, C=1.0).fit(D / sd, y)
    return m.coef_[0] / sd


def train_v1(rows, rounds: int = DAGGER_ROUNDS) -> tuple[np.ndarray, list[int]]:
    X = collect(rows, None); sizes = [len(X)]
    w = fit_dispatch(X)
    for _ in range(rounds):
        X += collect(rows, linear_choice(w)); sizes.append(len(X))
        w = fit_dispatch(X)
    return w, sizes


def gate(path: Path) -> list[dict]:
    rep = json.loads(Path("results/e01_dataset_v1_validation.json").read_text())
    rows = [json.loads(l) for l in path.read_text().splitlines()]
    if not rep.get("ok") or rep.get("rows") != 1760 or len(rows) != 1760:
        raise RuntimeError("v1 dataset gate failed: validation report not ok or row count is not 1,760")
    return rows


def main() -> dict:
    from gffs.sched.dataset import OUT_V1, held_out_families
    rows = gate(OUT_V1)
    test_f = held_out_families()
    train = [r for r in rows if r["family"] not in test_f and r["target"]["status"] == "optimal"]
    train_eval = [r for r in rows if r["family"] not in test_f and r["target"]["status"] in ("optimal", "infeasible")]
    test = [r for r in rows if r["family"] in test_f and r["target"]["status"] in ("optimal", "infeasible")]
    w1, sizes = train_v1(train)                                           # fitted before any held-out row is scored
    Xs, ys = zip(*[pairwise_examples(compile_spec(r["spec"]), r["target"]["starts"]) for r in train])
    w0 = fit_priority(list(Xs), list(ys))
    rng = np.random.default_rng(0)
    pol = {
        "learned_v1": lambda inst: dispatch_sgs(inst, linear_choice(w1)),
        "learned_v0_refit": lambda inst: policy_schedule(inst, w0),
        "deadline_rule": lambda inst: serial_sgs(inst),
        "latest_finish": lambda inst: (lambda f: serial_sgs(inst, priority=lambda k: f.loc[k, "head"] + f.loc[k, "slack"]))(task_features(inst)),
        "most_successors": lambda inst: (lambda f: serial_sgs(inst, priority=lambda k: -f.loc[k, "n_succ"]))(task_features(inst)),
        "random": lambda inst: (lambda r_: serial_sgs(inst, priority=lambda k: r_[k]))({t.id: rng.random() for t in inst.tasks}),
    }
    fixed = ["deadline_rule", "latest_finish", "most_successors"]
    tr = summarise({k: outcomes(train_eval, p) for k, p in pol.items() if k != "random"})
    best = max(fixed, key=lambda k: (tr[k]["optimal_share_all_feasible"], k))
    rng = np.random.default_rng(0)                                        # random baseline restarts at seed 0 for test
    te_out = {k: outcomes(test, p) for k, p in pol.items()}
    oracle = []                                                           # diagnostic only: priority = certified start
    for r in test:
        if r["target"]["status"] != "optimal":
            continue
        inst = compile_spec(r["spec"]); opt = r["target"]["starts"]
        st = dispatch_sgs(inst, expert_choice(opt))
        from gffs.sched.verify import verify
        ok = st is not None and not verify(inst, st)
        oracle.append(bool(ok and max(st[x.id] + x.duration for x in inst.tasks) == r["target"]["makespan"]))
    out = {"protocol": "docs/e01-scheduling.md, 'Learner v1' (commit 69f241b, before this code)",
           "split": {"held_out_families": sorted(test_f), "train_certified_feasible": len(train),
                     "test_instances": len(test), "family_overlap": len({r["family"] for r in train} & test_f)},
           "dagger_dataset_sizes": sizes, "weights_v1": dict(zip(ALL, map(float, w1))),
           "best_fixed_rule_chosen_on_training": best,
           "primary_learned_v1_minus_best_fixed": paired_difference(te_out["learned_v1"], te_out[best]),
           "secondary_v1_minus_v0_refit": paired_difference(te_out["learned_v1"], te_out["learned_v0_refit"]),
           "secondary_v1_minus_random": paired_difference(te_out["learned_v1"], te_out["random"]),
           "diagnostic_oracle_order_optimal_share": {"share": float(np.mean(oracle)), "n": len(oracle)},
           "test": summarise(te_out), "train_in_distribution": tr}
    OUT.write_text(json.dumps(out, indent=1))
    print("best fixed (training):", best, "| primary:", out["primary_learned_v1_minus_best_fixed"])
    print("oracle-order ceiling:", out["diagnostic_oracle_order_optimal_share"])
    for part in ("test", "train_in_distribution"):
        print(part)
        for k, v in out[part].items():
            g = v["mean_gap_common_subset"]
            print(f"  {k:17s} coverage {v['coverage']:.3f}  optimal {v['optimal_share_all_feasible']:.3f}  "
                  f"gap(n={v['n_common_subset']}) {None if g is None else round(g, 4)}  invalid {v['invalid_schedules_returned']}")
    return out


if __name__ == "__main__":
    main()
