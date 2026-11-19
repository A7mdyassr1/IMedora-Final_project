# Review requirements - imedora-xling-pilot-draft-v0

Dataset SHA-256: `2b95e4ddde58ebc4a2e7c61719bc43c0fe0ca9a32a6c849988d499908a04c1a9`. Topics: 22; queries: 66. Generated from the dataset; every decision below is OPEN. Nothing is approved.

| Review | Who (independent of the query author) | Required | Template |
|---|---|---|---|
| Authorship of AI-drafted queries | a human author (native Arabic speaker for AR / MIX) writes or adopts each query | 66 queries | (dataset edit; see instructions) |
| EN query review | >= 1 reviewer; Biomedical / Clinical Engineering background preferred | 22 reviews (22 queries) | `query_review_EN.csv` |
| AR / MIX query review | 2 native-Arabic reviewers with a biomedical role per query, each approving equivalence to EN and naturalness | 88 reviews (44 queries) | `query_review_AR_MIX.csv` |
| AR / MIX dialect | the native author confirms or corrects the AI-proposed dialect | 44 queries | `query_review_AR_MIX.csv` (dialect column) |
| Gold page decisions | a gold reviewer, page by page (approval is never inferred from query review) | 23 pages | `gold_page_decisions.csv` |
| Negative adjudication | an adjudicator decides clean_negative or exclude | 2 ambiguous topics | `negative_decisions.csv` |
| Negative classification | a gold reviewer confirms or reclassifies | 2 topics | `negative_decisions.csv` |
| Named gold reviewer per topic | recorded in `review.gold_reviewer_ids` | 22 topics | (dataset edit) |

Until every row is decided and recorded in the dataset, `dataset-readiness` lists the topic as missing human decisions and no topic is final-gate eligible.
