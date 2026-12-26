# Pilot dataset - AI DRAFT v1 (Stage 8.2)

**Status: DRAFT for human review. Not an approved evaluation dataset; no result may be computed from it.**

`dataset.json` (`imedora-xling-pilot-draft-v1`) = `../pilot-draft-v0/dataset.json` plus structured topic
`review_flags`, produced by `review_workflow.derive_with_review_flags` and linked to v0 by `lineage`
(parent SHA-256 `2b95e4dd...`). Flags: P06 `P06-CLINICAL-SCOPE`, P09 `P09-MODEL-NAMING`, N03 `N03-AMBIGUOUS-DEVICE`,
N04 `N04-AMBIGUOUS-GENERIC`. Every query is still an `ai_draft`; P06 and P09 are unchanged. Provenance (devices,
evidence chunk ids, negative candidates) stays in `../pilot-draft-v0/provenance.json`.

Reviewed versions are never written here: each review import writes a new version outside `ai/` (normally the
git-ignored `evaluation-private/`). See `../../review/REVIEWER_INSTRUCTIONS.md`.
