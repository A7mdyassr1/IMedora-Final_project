# Pilot dataset - AI DRAFT v0 (Stage 8.1)

**Status: DRAFT for human review. Not an approved evaluation dataset; no result may be computed from it.**

- `dataset.json` - `imedora-xling-pilot-draft-v0`, schema `imedora.xling.dataset/1`, frozen corpus `e03f461a...`.
  18 answerable topics (54 EN / AR / MIX queries) and 4 negative-candidate topics (12 queries). Every query has
  `origin: ai_draft` and `author_id: AI-DRAFT`; every topic is `draft`; no gold page is approved, no reviewer has
  acted and no negative is adjudicated. AR / MIX dialects are AI proposals (answerable topics: 6 MSA / 6 Egyptian /
  6 Gulf each for AR and MIX, never the same dialect for a topic's AR and MIX).
- `provenance.json` - per topic: device / manufacturer / model, source document, technical concept, exact evidence
  chunk ids for every gold candidate page with the reason it may be relevant, and proposed clean- / ambiguous-negative
  candidate pages with reasons. These are proposals for reviewers, never relevance judgments.

Check: `python -m ai.evaluation.xling dataset-readiness ai/evaluation/xling/datasets/pilot-draft-v0/dataset.json`.
Review process: `../../review/REVIEWER_INSTRUCTIONS.md`. Free text paraphrases the manuals (tests forbid any 12-word
verbatim passage); the files still reference copyrighted manuals by page, so they fall under the same licensing review
as the corpus before any public push.
