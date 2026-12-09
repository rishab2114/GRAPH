# E01 learner v1: result

*Run 9 December 2026 under the protocol committed before any code (`69f241b`, `docs/e01-scheduling.md`, "Learner v1").
The code was committed before the run (`learn_v1.py`). Raw output: `results/e01_learner_v1.json`; log:
`logs/e01_learner_v1.log`. Dataset gate: `results/e01_dataset_v1_validation.json` (ok, 1,760 rows).*

## Short answer: much better than v0, but no evidence it beats the best fixed rule

| Held-out families (152 certified-feasible, 168 certified-infeasible) | Coverage | Optimal share (all feasible) | Mean gap, common subset (n = 132) |
|---|---|---|---|
| **learned v1** (dispatch imitation + 2 DAgger rounds) | **0.974** | 0.625 | 0.033 |
| learned v0, refitted on v1 training | 0.947 | 0.513 | 0.041 |
| deadline rule | 0.967 | 0.632 | 0.028 |
| latest finish (best fixed rule on training) | 0.934 | 0.586 | 0.026 |
| most successors | 0.928 | 0.533 | 0.038 |
| random | 0.928 | 0.467 | 0.043 |

- **Primary comparison** (v1 minus latest finish, paired, bootstrap within family): **+0.039 [−0.039, +0.118]**. v1
  wins 22 instances and latest finish wins 16. The interval includes 0, so the pre-stated reading is **no evidence of a
  difference**. v1's coverage is not lower (0.974 vs 0.934), so the coverage condition is met; only the interval
  fails.
- **Secondary comparisons:**
  - v1 minus refitted v0: **+0.112 [+0.059, +0.164]**. v1 wins 19 instances and v0 wins 2.
  - v1 minus random: +0.158 [+0.079, +0.237].
- **Diagnostic (oracle-order ceiling):** the serial scheme driven by the certified optimal start order reaches the
  optimum on **152 of 152** held-out instances. So the greedy scheme is not the bottleneck; better choices exist and
  are reachable.
- **Sanity:** no policy returned a schedule on any certified-infeasible instance, and no invalid schedule was returned
  (every schedule was re-verified).

## What this shows

1. **The v0 diagnosis was right.** Changing the target from global start order to the decision made at each step,
   with the same data, gives +0.11 optimal share over v0 with an interval clear of 0. The failure was the learning
   target, as the v0 write-up suggested.
2. **It does not yet beat hand-written rules.** In distribution, v1 equals the best rule (0.734 vs 0.728 for latest
   finish). On held-out compositions the point estimate is ahead, but the interval includes 0. The deadline rule, which
   was not chosen because it was not best on training, scores 0.632 on test, level with v1. Picking the baseline on
   the test set would have changed the comparison; the pre-stated rule did not.
3. **The ceiling shows the room left:** 1.000 with an oracle order against 0.625 learned. A linear scorer over 15
   features is the obvious limit.

## A flaw in my own protocol (reported, not fixed after the fact)

Two of the four pre-registered dynamic features are no-ops. "Precedence-earliest start minus its minimum over the
ready set" differs from the precedence-earliest start by a constant within each step. The pairwise loss uses
differences between candidates at the same step, so that constant cancels. The fitted weights confirm it: each pair has
identical coefficients. The model therefore had 13 effective features, not 15. This does not bias the comparison (the
redundant columns add nothing), but the protocol should have caught it. A future learner should use features that are
genuinely relative to the state, such as the resource load at the candidate's feasible start, or the rank within the
ready set.

## Limits

Two held-out families, 152 feasible test instances, one fit, and one random-baseline seed. This is a feasibility signal
for the dispatch-imitation design, not a general claim.

## What would test the idea further (not run; each needs its own pre-registration)

- A non-linear scorer (gradient boosting or a small MLP) on the same states, with the ceiling as a reference.
- State-relative features in place of the two no-ops.
- More held-out splits (rotate which compositional families are held out) so the result does not rest on two families.
