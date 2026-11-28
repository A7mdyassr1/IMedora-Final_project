"""
Retrieval SMOKE CHECK - English and Arabic. NOT an evaluation, and no result of it is evidence of retrieval quality.

    python -m ai.evaluation.retrieval_smoke [--top-k 5] [--json]

It runs eight fixed topics, each asked once in English and once in Arabic, against the CONFIGURED index and embedder
(AI_DATA_DIR, EMBEDDING_*), and prints for every query the top documents and whether the top one is the document the
author of this file expected. It also reports whether the English and Arabic versions of a topic retrieve the same
top document (cross-lingual agreement).

Why it is only a smoke check:
- The queries and expected documents were written by the AI assistant and have NOT been reviewed by anyone.
- Expectations are per DOCUMENT, not per page or chunk, and there are only 16 queries.
- It answers "does the index load, embed Arabic and English, and return plausible documents?" - nothing more.
Formal Recall@K / MRR need the human-reviewed dataset of ai/evaluation/xling (see docs/ai/embedding-evaluation-status.md).
These queries are deliberately NOT taken from the frozen xling datasets, which must not be used for results.
"""
import argparse
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

# (topic, expected document id, English query, Arabic query) - author expectations, unreviewed.
SMOKE_TOPICS: Tuple[Tuple[str, str, str, str], ...] = (
    ("defibrillator-energy", "manuals-lifepak-lifepak-20e",
     "How do I select the defibrillation energy on the LIFEPAK 20e?",
     "كيف أختار طاقة الصدمة الكهربائية في جهاز LIFEPAK 20e؟"),
    ("anaesthesia-leak-test", "manuals-anesthesia-machine-anesthesia",
     "How is the breathing system leak test performed on the anesthesia machine?",
     "كيف يتم اختبار تسرب دائرة التنفس في جهاز التخدير؟"),
    ("mri-safety", "manuals-magnetom-magnetom",
     "What safety precautions apply to the MRI magnetic field?",
     "ما احتياطات السلامة المتعلقة بالمجال المغناطيسي لجهاز الرنين المغناطيسي؟"),
    ("monitor-alarm-limits", "manuals-monitoring-patient-monitoring",
     "How do I change the alarm limits on the patient monitor?",
     "كيف أغيّر حدود الإنذار في جهاز مراقبة المريض؟"),
    ("cmms-purpose", "sops-computerized-maintenance-management-system",
     "What is a computerized maintenance management system used for?",
     "ما الغرض من نظام إدارة الصيانة المحوسب؟"),
    ("decommissioning", "sops-decommissioning-medical-devices",
     "What steps are required to decommission a medical device?",
     "ما الخطوات المطلوبة لإخراج جهاز طبي من الخدمة؟"),
    ("inventory", "sops-introduction-to-medical-equipment-inventory-management",
     "What information should a medical equipment inventory record contain?",
     "ما المعلومات التي يجب أن يحتويها سجل جرد المعدات الطبية؟"),
    ("maintenance-programme", "sops-medical-equipment-maintenance-programme-overview",
     "How should a medical equipment maintenance programme be planned?",
     "كيف يجب التخطيط لبرنامج صيانة المعدات الطبية؟"),
)

NOTICE = ("SMOKE CHECK ONLY - unreviewed author expectations, document level, 16 queries. "
          "Not Recall@K or MRR, and not evidence of retrieval quality.")


def run_smoke(retriever: Any, top_k: int = 5, embedder_id: Optional[str] = None) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for topic, expected, english, arabic in SMOKE_TOPICS:
        for language, query in (("en", english), ("ar", arabic)):
            hits = retriever.retrieve(query, top_k=top_k)
            documents = list(dict.fromkeys(h.document_id for h in hits))
            rows.append({"topic": topic, "language": language, "expected_document": expected,
                         "top_documents": documents, "top_score": hits[0].score if hits else None,
                         "top1_as_expected": bool(documents) and documents[0] == expected,
                         "expected_in_top_k": expected in documents})
    by_topic: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        by_topic.setdefault(row["topic"], {})[row["language"]] = row
    agreement = sum(1 for pair in by_topic.values()
                    if pair["en"]["top_documents"][:1] == pair["ar"]["top_documents"][:1] and pair["en"]["top_documents"])

    def count(language: str, key: str) -> int:
        return sum(1 for r in rows if r["language"] == language and r[key])

    return {
        "kind": "smoke_check", "notice": NOTICE, "embedder": embedder_id, "top_k": top_k, "queries": len(rows),
        "top1_as_expected": {"en": count("en", "top1_as_expected"), "ar": count("ar", "top1_as_expected"),
                             "out_of": len(SMOKE_TOPICS)},
        "expected_in_top_k": {"en": count("en", "expected_in_top_k"), "ar": count("ar", "expected_in_top_k"),
                              "out_of": len(SMOKE_TOPICS)},
        "en_ar_same_top_document": {"topics": agreement, "out_of": len(SMOKE_TOPICS)},
        "rows": rows,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=NOTICE)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args(argv)
    if not 1 <= args.top_k <= 50:
        parser.error("--top-k must be between 1 and 50")

    from ai.config import get_settings
    from ai.services.rag.factory import get_rag_runtime
    from ai.services.rag.ingest import _read_state

    settings = get_settings()
    runtime = get_rag_runtime()
    embedder_id = getattr(runtime.retriever.embedder, "identifier", None)
    index_id = _read_state(settings.processed_path).get("embedder")
    if index_id != embedder_id:
        print(f"REFUSED: the index was built with {index_id!r} but the configured embedder is {embedder_id!r}.")
        return 2
    result = run_smoke(runtime.retriever, args.top_k, embedder_id)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(NOTICE)
    print(f"embedder={embedder_id} index_chunks={runtime.store.count()} top_k={args.top_k}")
    for row in result["rows"]:
        mark = "ok  " if row["top1_as_expected"] else ("top-k" if row["expected_in_top_k"] else "MISS")
        print(f"  {mark} {row['language']} {row['topic']:<24} top={row['top_documents'][:3]}")
    t, k, a = result["top1_as_expected"], result["expected_in_top_k"], result["en_ar_same_top_document"]
    print(f"top-1 as expected: EN {t['en']}/{t['out_of']}, AR {t['ar']}/{t['out_of']}; "
          f"expected in top-{args.top_k}: EN {k['en']}/{k['out_of']}, AR {k['ar']}/{k['out_of']}; "
          f"EN and AR agree on the top document: {a['topics']}/{a['out_of']}")
    return 0


if __name__ == "__main__":
    if os.name == "nt" and isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # Arabic in a Windows console
    raise SystemExit(main())
