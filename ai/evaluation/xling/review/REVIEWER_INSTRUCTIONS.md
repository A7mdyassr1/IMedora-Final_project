# Reviewer instructions - cross-lingual retrieval evaluation dataset (pilot draft)

**What you are reviewing.** `datasets/pilot-draft-v0/` is an AI-drafted proposal: 18 answerable topics (54 EN / AR /
MIX queries) grounded in the frozen corpus of device manuals and WHO SOPs, plus 4 negative-candidate topics. Nothing in
it is approved. Your decisions are what make (or stop) a topic usable. Do not compute or look at retrieval results
while reviewing; this is dataset review, not evaluation.

Templates (blank, one row per required decision) are produced by
`python -m ai.evaluation.xling review-package <dataset> --provenance <provenance> --out <new dir>` into a new folder
outside `ai/`, normally the git-ignored `evaluation-private/`, because filled templates contain reviewer decisions. Committed blank copies
live in `review/templates/pilot-draft-v0/`. `REVIEW_REQUIREMENTS.md` in the package lists every required decision.

## Rules for everyone

1. **Pseudonymous aliases only** (for example `REV-07`). The alias-to-person roster is kept by the coordinator,
   privately (for example under `evaluation-private/`), never in the repository or the templates.
2. **Independence.** You may not review a query you authored or adopted. The two AR / MIX reviewers of a query must
   be two different people, and neither may be its author. Do not look at another reviewer's decisions first.
3. **Qualifications are self-declared by the reviewer** in the template (`native_arabic`, `biomedical_role`). The
   coordinator checks them against the roster. Nobody fills these in on someone else's behalf.
4. **Leave a cell blank rather than guess.** A blank decision stays open; it is never treated as approval.
5. No patient information anywhere (names, record numbers, dates of birth, national IDs). Do not copy long passages
   from the manuals into notes; do not send the manuals or the dataset outside the project.
6. Write timestamps in ISO 8601 UTC (for example `2026-12-01T09:30:00Z`).

## Step 0 - authorship of AI-drafted queries (before review)

Every query currently has `origin: ai_draft` and cannot be approved. For each query, a human author (a **native
Arabic speaker** for AR and MIX) either writes their own query for the topic's information need or adopts the draft,
editing it until it is something a real user would type. The author then records `origin: human_authored` (EN) or
`human_authored_native` (AR / MIX), their own alias as `author_id`, and, for AR / MIX, the dialect they actually
wrote in (MSA, Egyptian or Gulf are the primary dialects). The AI-proposed dialect is only a suggestion.
*Whether adopting an AI draft counts as human authorship, or only rewriting from scratch does, is a pending
project-owner decision; record which one you did in the note.*

## Step 1 - EN query review (`query_review_EN.csv`; at least 1 reviewer per query)

Approve only if all hold: the query asks for exactly the topic's `information_need_en`; it is phrased the way a
biomedical / clinical engineer or device user would ask; it is not a trivial copy of manual wording; the answer is
plausibly in the named document. Otherwise choose `revise` (give `suggested_rewrite`) or `reject` (say why).
A Biomedical or Clinical Engineering background is preferred for EN reviewers.

## Step 2 - AR / MIX query review (`query_review_AR_MIX.csv`; 2 native-Arabic biomedical reviewers per query)

For each row answer **both**:
- `equivalent_to_en`: does it express the same information need as the EN query (not more, not less)?
- `natural`: would a native Arabic-speaking biomedical user really phrase it this way, in this dialect?

and confirm or correct the `dialect`. For MIX queries also check that the English terms are the ones people really
code-switch to (device names, alarm messages, technical terms), and that every listed `code_switched_terms` entry
appears in the text. `approve` requires `yes` / `yes`. Anything else is `revise` (with a rewrite) or `reject`.

## Step 3 - gold page decisions (`gold_page_decisions.csv`; separate from query review)

For each candidate page, open it in the local corpus (document id and page; evidence chunk ids are listed) and decide:
`approved` if the page contains information that satisfies the information need (fully or as a necessary part), or
`rejected` if it does not. The "why possibly relevant" column is an AI proposal, not evidence - check the page itself.
A gold decision is never inferred from approving a query. These decisions only control which pages are added to the
judging pool; graded relevance comes later from blind pooled judging by pseudonymous judges.

The `provenance.json` file also lists, per topic, **negative candidate pages** (proposed `clean_negative` or
`ambiguous_negative` distractors). They are not labels. If you think one of them actually answers the need, say so in
the note of that topic's gold rows so the coordinator can add it as a gold candidate.

## Step 4 - negative decisions (`negative_decisions.csv`)

- **Ambiguous topics (N03, N04): adjudication required.** Check the listed pages and decide `clean_negative` (the
  corpus holds no answer to this question as asked) or `exclude` (the topic stays out of every metric and negative
  analysis), with a rationale. Until adjudicated, an ambiguous topic is excluded from everything.
- **Other negative topics (N01 out-of-scope device, N02 out-of-corpus): confirm or reclassify** the class after
  checking the listed pages.

## Topics flagged for attention

- **P06** asks about clinical indications for pacing: confirm it is in scope for a biomedical-engineering assistant.
- **P09** names MX450, while the manual covers MX400/450/500/550: keep or generalise.
- **N03 / N04**: the ambiguity is deliberate (see step 4).

## After review

The coordinator transcribes the decisions into the dataset (review records, gold page approvals, negative
adjudications, gold reviewer aliases, status history) and re-runs `dataset-readiness`. An importer for filled
templates is not built yet; until it is, transcription is manual and must be checked by a second person.

---

## ملخص للمراجعين الناطقين بالعربية (الاستعلامات العربية والمختلطة)

- استخدم اسمًا مستعارًا فقط، ولا تراجع استعلامًا كتبته أو تبنيته بنفسك، ولا تطّلع على قرار المراجع الآخر قبل قرارك.
- لكل استعلام عربي أو مختلط أجب عن سؤالين: هل يعبر عن نفس الحاجة المعلوماتية للاستعلام الإنجليزي تمامًا؟ وهل يصوغه
  مستخدم طبي حيوي عربي بهذه الطريقة وبهذه اللهجة فعلًا؟ ثم أكّد اللهجة (فصحى، مصرية، خليجية) أو صحّحها.
- الموافقة تتطلب "نعم" للسؤالين. غير ذلك اختر "مراجعة" مع صياغة مقترحة، أو "رفض" مع ذكر السبب.
- لا تكتب أي معلومات عن المرضى، ولا تنسخ فقرات طويلة من الأدلة.
