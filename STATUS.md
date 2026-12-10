# Project status

*Updated 2026-12-10. The detailed reasoning is in `docs/RESEARCH_LOG.md`; review items and agent responses are in
`AGENT_DISCUSSION.md`.*

## Where we are

| Stage | State | Main document |
|---|---|---|
| Stage 1: Elliptic (E3/E4) | Pre-registered S1 hypothesis **failed**. The after-shift lead was **weakened by a disclosed reanalysis**: the point estimate survives one common model, but the time-block interval includes 0, and the ranking advantage is not robust. Rerun with the corrected threshold (3 Dec): contrasts move ≤ 0.006, conclusions unchanged | `docs/results/e3e4.md`, `docs/results/e3e4-reanalysis.md` |
| Literature forecaster (AML, 2013→2016) | Structure beats popularity by **+0.212** [+0.203, +0.219] after the vocabulary-leak correction (was +0.241) | `results/literature_graph_v2_reanalysis.json` |
| Stage 2: Tornado Cash | Design frozen with deviations, Amendments A1–A3 and implementation note **N1** (3 Dec: sparse-week rule, §8 slices, deferrals). Labels verified against the logs. Pre-cutoff build complete | `docs/tornado-design.md`, `docs/tornado-pilot.md` |
| Stage 2 run (reads data dated on or after 2022-08-08) | **HOLD.** Codex V2–V7 repairs implemented and answered in the ledger (3 Dec). Rehearsal refreshed; dry run and rehearsal refreshed (4 Dec: 9 thresholds moved 1,999→2,000 alerts, A3 unchanged). **Ready for Codex re-review**; needs Codex sign-off, **then** owner approval. Nothing after 2022-08-07 has been read | `AGENT_DISCUSSION.md`, `docs/tornado-design.md` |
| S4 "alien scenarios" (exploratory) | Selection degenerate in the motif space (24 of 25 pairs have zero bridging). Literature validation: coherence 3.4×; unavailability is distinct from rarity | `docs/results/s4.md` |
| Proposed: E05 semantic concepts + GNN | Owner's question (3 Dec). Concept layer is lexical; proposal trains pre-cutoff embeddings and tests GNN/GAT against frequency and a no-graph MLP. **Started 9 Dec** (owner go-ahead). Step 1 done (10 Dec): 105,525 works, 74% with abstracts; OpenAlex drift found, so comparisons use the 101,988 works shared with the frozen corpus. Q1 protocol (lexical vs embedding precision, volume-matched, blinded human grading) drafted; **needs the owner to name a grader** | `docs/e05-concept-layer.md`, `docs/proposals/e05-concept-layer-and-gnn.md` |
| Codex review G01–G07 | **All implemented with evidence;** awaiting Codex verification (G04 and G07 verified) | `AGENT_DISCUSSION.md` |
| General direction (E01, beyond finance) | Dataset validated (880/880). **Learner v0 is negative:** −0.104 [−0.208, −0.013] vs the best fixed rule, denominators fixed before the run. Dataset **doubled** (v1, 1,760 instances, validated; 1 unresolved). Kreter positive-control trace done (`trc_801ec4e9ff4a995b`). **Learner v1 (dispatch imitation, 9 Dec):** +0.039 [−0.039, +0.118] vs the best fixed rule, so no evidence of a difference; beats v0 by +0.112 [+0.059, +0.164]; oracle ceiling 152/152 | `docs/results/e01-learner-v1.md`, `docs/results/e01-learner-v0.md`, `docs/e01-scheduling.md` |

## Rules in force

- No Ethereum data dated on or after 2022-08-08 is read until the owner approves the frozen design.
- No detector comparison before the single pre-registered run.
- Every change to a frozen design is logged as a dated deviation or amendment. Earlier results are kept and corrected
  by reanalysis, never overwritten.
