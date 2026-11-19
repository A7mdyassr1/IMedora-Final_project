# Reviewer instructions - cross-lingual retrieval evaluation dataset (pilot draft v1)

**What you are reviewing.** `datasets/pilot-draft-v1/` is an AI-drafted proposal: 18 answerable topics (54 EN / AR /
MIX queries) grounded in the frozen corpus of device manuals and WHO SOPs, plus 4 negative-candidate topics (N01-N04).
Nothing in it is approved. Do not compute or look at retrieval results while reviewing.

**Approved policy (Stage 8.2): AI-assisted human validation.** An AI draft does not have to be rewritten from scratch.
It can become `ai_assisted_human_validated` when a qualified, independent human validator meaningfully reviews it and
accepts responsibility for the final text. Its origin is never relabelled `human_authored`: the original AI draft,
the final text, the validator's alias, the decision, the rationale and the evidence checked stay recorded for good.

## How a round works

1. The coordinator exports a packet into a NEW folder outside `ai/` (normally the git-ignored `evaluation-private/`):
   `python -m ai.evaluation.xling review-export <dataset> --provenance <provenance> --kind validation --packet-id <ID> --out <dir>`
2. Reviewers fill only the editable (right-hand) columns of the CSV files.
3. The coordinator imports the returned folder:
   `python -m ai.evaluation.xling review-import <dataset> --packet <dir> --import-id <ID> --out <new dir>`
   The import either applies everything or nothing. It writes a NEW dataset version (the old one is never edited), an
   `import_record.json` (hashes of the parent, the packet and the new version, and every applied or deferred decision)
   and a copy of the returned packet - together they are the immutable review history.
4. After validation, an **approval** packet (`--kind approval`) is exported from the new version for the independent
   approvers. Approvals always refer to the exact final text (its SHA-256 is in the row).

An example of a blank validation packet: `review/templates/pilot-draft-v1-validation-example/`.

## Rules for everyone

1. **Pseudonymous aliases only**, in the form `REV-07` (capital letters, a hyphen, 2-4 digits). Names and e-mail
   addresses are refused. The alias-to-person roster is kept privately by the coordinator, never in the repository.
2. **Independence.** The validator of a query becomes its responsible author and can never approve it. AR / MIX queries
   need two further native-Arabic reviewers with a biomedical role; EN queries need at least one further reviewer.
   The same person cannot fill two slots of one query. Do not look at another reviewer's decisions first.
3. **Qualifications are self-declared** (`native_arabic`, `biomedical_role`) and checked by the coordinator.
4. **No rubber stamps.** Every decision needs a rationale or note that says what you checked (at least six distinct
   words; "ok", "approved", "LGTM" and similar are refused). Leave `decision` blank for rows you do not decide; a
   row with entries but no decision is refused.
5. **Never edit fixed columns, row ids, headers or `export_manifest.json`.** The import detects it and refuses the
   whole packet. Re-saving in a spreadsheet is fine.
6. Timestamps in ISO 8601 UTC (for example `2026-12-01T09:30:00Z`), between the export and the import.
7. No patient information anywhere; do not copy long passages from the manuals; do not send the manuals, the dataset
   or a packet outside the project.

## Validation packet

### `query_validation.csv` - one row per AI-drafted query
You see the information need (EN and AR), the original AI draft, its proposed dialect and code-switched terms, the
gold candidate pages with evidence chunk ids, and any review flags. To **validate**:

1. Verify the information need: the query asks exactly for it (not more, not less).
2. Verify answerability **against the actual corpus**: open the pages and list the ones you checked in
   `evidence_checked` as `document_id pN; ...` (at least one gold candidate page).
3. Verify technical and biomedical correctness (device names, alarm messages, terminology, units).
4. Verify language, terminology and dialect. For AR / MIX you must be a native Arabic speaker; set `final_dialect` to
   the dialect the final text is really in (MSA, Egyptian or Gulf are primary). For MIX, list in
   `final_code_switched_terms` the English terms that appear in the text.
5. Edit `final_query_text` if needed (it is prefilled with the AI draft; leaving it unchanged is allowed if it is right).
6. Acknowledge every review flag of the topic in `flags_acknowledged` (flag ids), after deciding what it asks.
7. Answer yes to each check, type exactly **`I accept responsibility for this final query`**, set decision `validate`,
   and explain in `rationale` what you checked.

If the draft cannot be fixed, set decision `reject` with a rationale: it stays an AI draft and the topic stays blocked.

### `gold_page_decisions.csv` - one decision per gold candidate page
Open the page and decide `approved` (it contains information satisfying the need, fully or as a necessary part) or
`rejected`, with a note on what the page does or does not contain. The "why possibly relevant" column is an AI
proposal, not evidence. Gold decisions are separate from query review and are never inferred from it. `provenance.json`
also lists proposed negative-candidate pages per topic: they are not labels; if one actually answers the need, say so
in a note so the coordinator can add it as a gold candidate.

### `negative_decisions.csv` - negative-candidate topics
- **Ambiguous (N03, N04): adjudication required** - `clean_negative` (the corpus holds no answer to the question as
  asked) or `exclude` (the topic stays out of every metric and negative analysis). Until adjudicated, it is excluded.
- **Other classes (N01 out-of-scope device, N02 out-of-corpus):** `confirm`, or `reclassify` with a rationale. A
  reclassification is recorded but never applied automatically: a negative topic never silently becomes answerable.

## Approval packet (`query_approval.csv`)
For each validated query: decide `approve`, `revise` or `reject` with a note. For AR / MIX also answer
`equivalent_to_en` (same information need as the EN query) and `natural` (a native biomedical user would phrase it so,
in this dialect); `approve` requires yes / yes. An approval only counts for the exact text shown; if the text changes
later, the approval is stale and must be repeated.

## Topics flagged for attention (validators must acknowledge the flag)
- **P06 `P06-CLINICAL-SCOPE`**: clinical indications / contraindications of pacing - decide whether it is in scope for a
  biomedical-engineering assistant and that the wording does not invite clinical advice.
- **P09 `P09-MODEL-NAMING`**: the query names the MX450 while the manual covers MX400/450/500/550 - keep or generalise.
- **N03 `N03-AMBIGUOUS-DEVICE`**, **N04 `N04-AMBIGUOUS-GENERIC`**: deliberate ambiguity; adjudication required.

Neither P06 nor P09 is changed by anyone but its human validator, through the packet.

---

## ملخص للمراجعين الناطقين بالعربية

- استخدم اسمًا مستعارًا فقط بصيغة مثل REV-07، ولا تراجع استعلامًا تحققت منه بنفسك، ولا تطّلع على قرار مراجع آخر قبل قرارك.
- عند التحقق من مسودة الذكاء الاصطناعي: تأكد من الحاجة المعلوماتية، ومن وجود الإجابة فعلًا في الصفحات (واذكر الصفحات التي
  راجعتها)، ومن الصحة التقنية والطبية الحيوية، ومن اللغة والمصطلحات واللهجة؛ عدّل النص إن لزم، ثم اكتب حرفيًا:
  I accept responsibility for this final query
- عند الموافقة على استعلام عربي أو مختلط: هل يعبر عن نفس الحاجة المعلوماتية للاستعلام الإنجليزي؟ وهل صياغته طبيعية بهذه
  اللهجة؟ الموافقة تتطلب "نعم" للسؤالين مع ملاحظة توضح ما راجعته.
- لا تكتب أي معلومات عن المرضى، ولا تعدّل الأعمدة الثابتة أو ملف export_manifest.json.
