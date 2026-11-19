"""Human review package for a draft dataset (Stage 8.1): blank decision templates and a requirements summary.

    python -m ai.evaluation.xling review-package DATASET --provenance PROVENANCE --out DIR

Writes, through the harness writer (artifacts.py), into a NEW directory outside ai/ (exclusive creation, never
overwrites; e.g. under the git-ignored evaluation-private/):
  REVIEW_REQUIREMENTS.md        what must be decided, per review type, with counts
  query_review_EN.csv           >= 1 independent reviewer per EN query
  query_review_AR_MIX.csv       2 independent native-Arabic biomedical reviewer slots per AR / MIX query
  gold_page_decisions.csv       one explicit decision per gold candidate page (separate from query review)
  negative_decisions.csv        adjudication of ambiguous negatives; confirmation of the other negative classes

Every decision column is BLANK. Nothing here approves, judges or adjudicates; reviewer columns take pseudonymous
aliases only (the alias-to-person roster stays with the coordinator, e.g. under the git-ignored evaluation-private/).
CSV files are UTF-8 with BOM so spreadsheet tools show Arabic correctly.
"""
import csv
import io
from pathlib import Path
from typing import Dict, List

from ai.evaluation.xling.artifacts import create_new_dir, write_new_bytes
from ai.evaluation.xling.constants import MIN_EN_APPROVERS, MIN_NATIVE_ARABIC_APPROVERS
from ai.evaluation.xling.dataset import LoadedDataset
from ai.evaluation.xling.eligibility import negative_role

DECISION_COLUMNS_EN = ["reviewer_alias", "decision (approve|revise|reject)", "suggested_rewrite", "note",
                       "reviewed_at (ISO 8601 UTC)"]
DECISION_COLUMNS_AR = ["reviewer_alias", "native_arabic (yes|no)", "biomedical_role", "decision (approve|revise|reject)",
                       "equivalent_to_en (yes|no)", "natural (yes|no)", "dialect (confirm or correct)",
                       "suggested_rewrite", "note", "reviewed_at (ISO 8601 UTC)"]
GOLD_COLUMNS = ["reviewer_alias", "decision (approved|rejected)", "note", "decided_at (ISO 8601 UTC)"]
NEGATIVE_COLUMNS = ["reviewer_alias", "decision", "rationale", "decided_at (ISO 8601 UTC)"]


def _csv(header: List[str], rows: List[List[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return "﻿" + buf.getvalue()


def build_review_package(loaded: LoadedDataset, provenance: dict) -> Dict[str, str]:
    ds = loaded.dataset
    if provenance.get("dataset_id") != ds.dataset_id:
        raise ValueError("provenance belongs to a different dataset")
    topics = ds.topics
    prov = provenance["topics"]

    en_rows = [[t.topic_id, t.queries.EN.query_id, t.information_need.en, t.queries.EN.text,
                t.queries.EN.origin.value, f"R{slot}"] + [""] * len(DECISION_COLUMNS_EN)
               for t in topics for slot in range(1, MIN_EN_APPROVERS + 1)]
    ar_rows = []
    for t in topics:
        for v in ("AR", "MIX"):
            q = getattr(t.queries, v)
            for slot in range(1, MIN_NATIVE_ARABIC_APPROVERS + 1):
                ar_rows.append([t.topic_id, q.query_id, v, t.information_need.en, t.information_need.ar,
                                t.queries.EN.text, q.text, q.dialect.value if q.dialect else "",
                                "; ".join(q.code_switched_terms), q.origin.value, f"R{slot}"]
                               + [""] * len(DECISION_COLUMNS_AR))
    gold_rows = []
    for t in topics:
        reasons = {(g["document_id"], g["page"]): g for g in prov.get(t.topic_id, {}).get("gold_candidates", [])}
        for d in t.gold_candidates.documents:
            for p in d.pages:
                g = reasons.get((d.document_id, p.page), {})
                gold_rows.append([t.topic_id, t.information_need.en, d.document_id, p.page,
                                  " ".join(g.get("chunk_ids", [])), g.get("why_possibly_relevant", p.note)]
                                 + [""] * len(GOLD_COLUMNS))
    neg_rows = []
    for t in topics:
        if t.negative.negative_class.value == "none":
            continue
        ambiguous = t.negative.negative_class.value == "ambiguous"
        pages = prov.get(t.topic_id, {}).get("pages_to_check_for_an_answer", [])
        neg_rows.append([t.topic_id, t.negative.negative_class.value,
                         "ADJUDICATION REQUIRED (clean_negative|exclude)" if ambiguous
                         else "CONFIRM CLASSIFICATION (confirm|reclassify)",
                         t.information_need.en, t.queries.EN.text,
                         "; ".join(f"{p['document_id']} p{p['page']}" for p in pages),
                         negative_role(t.negative).value] + [""] * len(NEGATIVE_COLUMNS))

    n_ar_mix = 2 * len(topics)
    drafts = sum(getattr(t.queries, v).origin.value == "ai_draft" for t in topics for v in ("EN", "AR", "MIX"))
    n_ambiguous = sum(t.negative.negative_class.value == "ambiguous" for t in topics)
    requirements = "\n".join([
        f"# Review requirements - {ds.dataset_id}",
        "",
        f"Dataset SHA-256: `{loaded.sha256}`. Topics: {len(topics)}; queries: {3 * len(topics)}. "
        "Generated from the dataset; every decision below is OPEN. Nothing is approved.",
        "",
        "| Review | Who (independent of the query author) | Required | Template |",
        "|---|---|---|---|",
        f"| Authorship of AI-drafted queries | a human author (native Arabic speaker for AR / MIX) writes or adopts "
        f"each query | {drafts} queries | (dataset edit; see instructions) |",
        f"| EN query review | >= {MIN_EN_APPROVERS} reviewer; Biomedical / Clinical Engineering background preferred "
        f"| {len(topics) * MIN_EN_APPROVERS} reviews ({len(topics)} queries) | `query_review_EN.csv` |",
        f"| AR / MIX query review | {MIN_NATIVE_ARABIC_APPROVERS} native-Arabic reviewers with a biomedical role per "
        f"query, each approving equivalence to EN and naturalness | {n_ar_mix * MIN_NATIVE_ARABIC_APPROVERS} reviews "
        f"({n_ar_mix} queries) | `query_review_AR_MIX.csv` |",
        f"| AR / MIX dialect | the native author confirms or corrects the AI-proposed dialect | {n_ar_mix} queries "
        "| `query_review_AR_MIX.csv` (dialect column) |",
        f"| Gold page decisions | a gold reviewer, page by page (approval is never inferred from query review) "
        f"| {len(gold_rows)} pages | `gold_page_decisions.csv` |",
        f"| Negative adjudication | an adjudicator decides clean_negative or exclude | {n_ambiguous} ambiguous topics "
        "| `negative_decisions.csv` |",
        f"| Negative classification | a gold reviewer confirms or reclassifies | {len(neg_rows) - n_ambiguous} topics "
        "| `negative_decisions.csv` |",
        f"| Named gold reviewer per topic | recorded in `review.gold_reviewer_ids` | {len(topics)} topics | (dataset edit) |",
        "",
        "Until every row is decided and recorded in the dataset, `dataset-readiness` lists the topic as missing human "
        "decisions and no topic is final-gate eligible.",
        "",
    ])
    return {
        "REVIEW_REQUIREMENTS.md": requirements,
        "query_review_EN.csv": _csv(["topic_id", "query_id", "information_need_en", "query_text", "origin",
                                     "reviewer_slot"] + DECISION_COLUMNS_EN, en_rows),
        "query_review_AR_MIX.csv": _csv(["topic_id", "query_id", "variant", "information_need_en",
                                         "information_need_ar", "en_query", "query_text", "proposed_dialect",
                                         "code_switched_terms", "origin", "reviewer_slot"] + DECISION_COLUMNS_AR,
                                        ar_rows),
        "gold_page_decisions.csv": _csv(["topic_id", "information_need_en", "document_id", "page",
                                         "evidence_chunk_ids", "why_possibly_relevant (AI proposal)"] + GOLD_COLUMNS,
                                        gold_rows),
        "negative_decisions.csv": _csv(["topic_id", "negative_class", "required_decision", "information_need_en",
                                        "en_query", "pages_to_check", "current_metric_role"] + NEGATIVE_COLUMNS,
                                       neg_rows),
    }


def write_review_package(files: Dict[str, str], out_dir: Path) -> Path:
    """Through the harness writer: a NEW directory (parent must exist), files created exclusively, never inside ai/."""
    target = create_new_dir(Path(out_dir))
    for name, content in sorted(files.items()):
        write_new_bytes(target / name, content.encode("utf-8"))
    return target
