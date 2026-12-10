# E05: semantic concept layer, progress and protocols

*Proposal: `docs/proposals/e05-concept-layer-and-gnn.md`. Started 9 December 2026 on the owner's go-ahead.*

## Step 1: text corpus (done 10 December 2026)

`python -m gffs.e05.corpus_text fetch`, with the same filter as the v2 tag corpus (the test checks this) and the
cutoff 2016-12-31. Report: `results/e05_corpus_text.json`; log: `logs/e05_corpus_fetch.log`.

| | Count |
|---|---|
| Works fetched (December 2026) | 105,525 (no duplicates, none undated or after the cutoff) |
| With an abstract | 78,391 (74%; 69% in 2000, 77–79% from 2005 on) |
| Shared with the frozen v2 tag corpus (fetched in November) | **101,988** |
| Only in the tag corpus / only in the new pull | 3,545 / 3,537 |
| Shared works whose publication year changed | 416 |

**The same query a few weeks apart did not return the same works.** OpenAlex merges, splits and re-dates records. To
avoid confusing corpus drift with a method effect, every E05 comparison uses only the **101,988 shared works**, dated
by the **frozen v2 tag corpus** year (the year the existing forecaster used). The new pull supplies text only.

**Leak rule for every later step:** an embedding used for a forecasting split with graph year G is trained only on
texts whose (frozen) year is ≤ G.

## Q1 protocol: is semantic assignment more precise than keyword matching? (draft, 10 December 2026)

This is fixed before any embedding is trained. Nothing here is forecasting.

- **Concepts:** the 14 frozen v1 target concepts (`config/aml_vocabulary.toml`), unchanged.
- **Works:** shared works with an abstract, using their frozen year.
- **Method L (lexical, current):** the work's title or abstract contains a frozen synonym (case-insensitive phrase
  match on our own text, since OpenAlex's stemmed search cannot be re-run on fixed text). Its count per concept is
  reported next to the v1 OpenAlex counts, so the change in matcher is visible.
- **Method E (embedding):**
  - word2vec is trained on the shared abstracts and titles with year ≤ 2016, with fixed settings (skip-gram, dimension
    200, window 5, minimum count 5, 5 epochs, seed 0, one worker so the result is deterministic).
  - A work vector is the TF-IDF-weighted mean of its token vectors.
  - A concept vector is the mean of the token vectors of its frozen definition and synonyms.
  - **Volume matching:** for each concept, E assigns its top-k works by cosine similarity, where k = L's count for that
    concept. The two methods then make the same number of assignments, so precision is compared at equal volume and
    neither can look better by being stricter. Concepts with fewer than 20 lexical matches are reported but not
    graded.
- **Grading sample:** for each graded concept, 6 works from each stratum: L-only, E-only, and both, drawn at random
  with seed 0. Items are shuffled and the method is hidden. The grader sees the title, the abstract, and the concept's
  label and definition, and answers *yes*, *no* or *unsure*. The precision of each method is estimated by weighting
  the strata by their true sizes, with a bootstrap interval. *Unsure* is reported and counted as *no* in the main
  estimate.
- **Grader:** a human (the owner, or someone the owner names). Claude may pre-grade as a separately labelled arm to
  measure agreement, but a Claude grade never counts as verified. This is the project rule for atom mappings, applied
  here.
- **Reading:** "semantic assignment is more precise" only if E minus L on weighted precision has an interval that
  excludes 0. Otherwise there is no evidence of a difference, and E05 Q2 continues with both layers, because a
  difference in *which* works are tagged can still matter for forecasting.
- **Open for the owner:** the size of the grading load (about 6 × 3 × number of graded concepts, at most 252 items),
  and who grades.
