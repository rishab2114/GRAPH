# E05 proposal: semantic concepts and graph neural networks instead of keyword tagging

*Proposed 3 December 2026 after the owner asked whether the concept layer is just keyword matching and whether a GNN or
GAT would do better. Not run. Nothing here changes a frozen study.*

## Is the current concept layer keyword matching? Mostly, yes

| Graph | How a paper gets a concept | Kind |
|---|---|---|
| AML literature v1 | title/abstract matches a frozen synonym AND an anchor term (OpenAlex text search, `literature.py:44`) | lexical |
| AML literature v2 context nodes | OpenAlex's own concept/topic tags above a score (`literature_v2.py:39`) | a classifier's tags, but a fixed taxonomy |
| Biomed (handoff) | recurring terms in frozen PubMed abstracts | lexical |

The ranking on top is structural (shared neighbours and similar), but the nodes are only as good as the tagging. Biomed
already saw the cost: a phrase can match an incompatible assay or scope.

## What the evidence says about GNNs for this task

- **Krenn et al. 2023, Science4Cast** (Nature Machine Intelligence; 64,719 RAKE-extracted AI concepts, 18M edges):
  models built on hand-crafted network features beat pure end-to-end models (GNNs, node2vec, transformers). The winner
  was a hybrid: gradient boosting on engineered features plus a time-aware GNN.
  [Lacuna](https://lacuna.tiptreesystems.com/work/forecasting-the-future-of-artificial-intelligence-with/version/art_894bd10e3e84b83666a78f0b06c387a2) ·
  [OpenAlex W4387673980](https://openalex.org/W4387673980)
- **Park et al. 2025, COLING** (3,001 quantum-computing concepts): the gain came from *semantic node features*
  (LLM descriptions, embedded). An MLP on those features with no message passing scored AUROC 87.0, against 82.5 for
  DeepWalk; cold-start concepts gained most.
  [Lacuna](https://lacuna.tiptreesystems.com/work/enhancing-future-link-prediction-in-quantum-computing/version/art_6c69baf456df4a1ea51062d6529b7559)
- **Our own results:** popularity (frequency) is hard to beat; supervised structure models did not transfer across
  time in the ATT&CK study; Biomed found popularity matched or beat the graph on hits and MRR.

Reading: the promising part of the idea is the **semantic concept layer and semantic node features**, not message
passing by itself. A GNN is a more flexible supervised link predictor, so it is more exposed to the time-transfer
failure we already measured, not less. It should be tested, but against the right controls.

## The leak to design out

A pretrained embedding model or LLM has read papers published after the cutoff. Its "knowledge" of a concept can encode
the future links we are trying to predict (Park et al. use LLM features on a 2023–24 test window; whether their LLMs saw
that literature is not controlled in the summary). Two leak-free options, in order of preference:

1. **Train our own embeddings only on pre-cutoff text** (word2vec/fastText on abstracts published up to the cutoff),
   as Tshitoyan et al. (Nature 2019, [W2953641512](https://openalex.org/W2953641512)) did for materials science,
   predicting later discoveries from embeddings trained on earlier abstracts. Leak-free by construction.
2. Use a pretrained model only with a **frozen pre-cutoff checkpoint** whose training data ends before the cutoff, and
   report it as a separate arm.

A modern pretrained model can be run as a third arm, labelled "may contain future knowledge", never as the headline.

## Design (two questions, kept separate)

**Q1. Measurement: does semantic concept assignment tag papers more correctly?**
Re-fetch abstracts for the 105,700-work v2 corpus. Assign concepts three ways: lexical (current), OpenAlex tags
(current v2), and embedding-based (nearest concept centroid in the pre-cutoff embedding space, or clusters of it).
Grade a blinded random sample of paper–concept assignments per method for precision (method labels hidden; a human
signs off on the grading rubric). Report precision with intervals. No forecasting yet.

**Q2. Forecasting: factorial, one temporal protocol.** Concept layer {OpenAlex tags, embedding concepts} × predictor:

| Predictor | Why it is there |
|---|---|
| frequency (popularity product) | the baseline that keeps winning |
| structural features (current) | the existing forecaster |
| gradient boosting on hand-crafted features | the Science4Cast winner's core |
| MLP on semantic node features, no graph | Park et al.'s strongest control: is message passing needed? |
| GraphSAGE / GAT with semantic node features | the owner's proposal |

Same training cutoff and candidate pairs as the existing literature forecaster, plus a second, later split to test
transfer across time. Metrics: AUC, **popularity-stratified AUC** (the honest one here), precision@100, with paired
bootstrap intervals against frequency.

**Pre-stated reading.** "The GNN helps" only if it beats frequency on stratified AUC **and** beats the no-graph MLP on
the same features, on both time splits. Beating frequency alone would credit the semantic features, not the graph.

**Later, if Q2 is positive:** node classification ("which region of the graph is this concept in") and using the
model's top-ranked missing links to expand the graph, each with its own held-out test.

## Cost and readiness

PyPI, the PyTorch CPU index and the Hugging Face hub are reachable from this environment (checked 3 December). The
OpenAlex key is already configured as a network secret. Corpus re-fetch with abstracts: roughly 530 API pages.
Training word2vec and a small GraphSAGE/GAT on CPU is feasible at this graph size.
