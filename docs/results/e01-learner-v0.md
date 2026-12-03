# E01 learner v0: result

*Run 2 December 2026 under the denominators committed beforehand in `e254016` (`docs/e01-scheduling.md`, "Learner v0
denominators"). Raw output: `results/e01_learner_v0.json`. Dataset gate: `results/e01_dataset_validation.json` (ok).*

## Short answer: no. The learned rule is worse than the best fixed rule.

| Held-out families (77 certified-feasible, 83 certified-infeasible) | Coverage | Optimal share (all feasible) | Mean gap, common subset (n = 68) |
|---|---|---|---|
| learned v0 | 0.974 | 0.506 | 0.042 |
| deadline rule | 0.974 | **0.662** | 0.024 |
| latest finish (best fixed rule on training) | 0.935 | 0.610 | 0.022 |
| most successors | 0.909 | 0.545 | 0.033 |
| random | 0.948 | 0.481 | 0.043 |

**Primary comparison** (learned minus latest finish, paired, bootstrap within family): **−0.104 [−0.208, −0.013]**.
Learned wins 4 instances, latest finish wins 12. **Secondary** (learned minus random): +0.026 [−0.091, +0.143], no
evidence of a difference.

## What this shows

1. **The failure is not only compositional.** On its own training families the learned rule also trails the fixed rules
   (optimal share 0.675 vs 0.735 for latest finish). Imitating the *order of optimal start times* with a linear pairwise
   model does not give a good priority for a greedy serial scheme: the greedy scheme can only use the order, and a small
   misordering early compounds.
2. **Choosing the baseline on training mattered.** The deadline rule scored highest on the test families (0.662), but it
   was not chosen as the baseline because it was not best on training. Picking the baseline on the test set would have
   flattered nothing here, but it is the reason the rule exists.
3. **No schedule was returned on any certified-infeasible instance, and no invalid schedule was returned by any policy**
   (every schedule re-verified independently). The 83 infeasible test instances are a sanity check, not a detection
   result: a greedy failure proves nothing.

## Limits

Two held-out families, 77 feasible test instances, one seed and one learner. This is a feasibility signal for this
learner design, not a statement that learning cannot beat fixed rules for this problem class.

## What would test the idea properly (not yet run)

- A larger dataset (v1: seeds doubled to 40, 1,760 instances, built 2 December at the owner's request). v1 is a new
  dataset; the v0 result above stands and is not re-run on it.
- A learner whose target is what the greedy scheme consumes: rank tasks by the *decision made at each scheduling step*
  (imitation of the optimal schedule's dispatching choices, e.g. DAgger-style), rather than global start order.
- The same pre-fixed denominators and baseline-on-training rule.
