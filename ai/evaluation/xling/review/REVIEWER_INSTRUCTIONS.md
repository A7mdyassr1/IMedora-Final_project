# Reviewer instructions - cross-lingual retrieval evaluation dataset (pilot draft v1)

Version 4 (Stage 8.4.1). English first; the Arabic section below states the same requirements (sections A1-A10 mirror
1-10). If the two ever differ, stop and ask the coordinator.

**What you are reviewing.** `datasets/pilot-draft-v1/` is an AI-drafted proposal: 18 answerable topics (54 EN / AR /
MIX queries) grounded in the frozen corpus of device manuals and WHO SOPs, plus 4 negative-candidate topics (N01-N04).
Nothing in it is approved. Do not compute or look at retrieval results while reviewing.

## 1. AI-draft provenance (approved policy, Stage 8.2)
An AI draft does not have to be rewritten from scratch. It becomes `ai_assisted_human_validated` only when a qualified,
independent human validator meaningfully reviews it and accepts responsibility for the final text. Its origin is never
relabelled `human_authored`: the original AI draft, the final text, the validator's alias, the decision, the rationale
and the evidence checked stay recorded for good.

## 2. Never approve because the AI said so
Every AI-written element - the draft query, the proposed dialect, the "why possibly relevant" notes, the proposed
negative classes and candidate pages - is a **proposal, not evidence**. Every decision must rest on your own check of
the corpus pages and your own expertise. "The AI proposal looks fine" is not a rationale.

## 3. Validating an AI draft (`query_validation.csv`)
1. Information need: the query asks exactly for it (not more, not less).
2. Answerability **against the actual corpus**: open the pages and list those you checked in `evidence_checked` as
   `document_id pN; ...` (at least one gold candidate page).
3. Technical and biomedical correctness: device names, alarm messages, terminology, units.
4. Language, terminology and dialect. AR / MIX validators must be native Arabic speakers; set `final_dialect` to the
   dialect the final text is really in (MSA, Egyptian or Gulf are primary). For MIX, list the English terms in
   `final_code_switched_terms`.
5. Edit `final_query_text` if needed (prefilled with the AI draft; unchanged is allowed if it is right).
6. Acknowledge every review flag of the topic in `flags_acknowledged` (section 6).
7. Answer yes to each check, type exactly **`I accept responsibility for this final query`**, set decision `validate`
   and explain in `rationale` what you checked. If the draft cannot be fixed, set `reject` with a rationale; a later
   round can offer the query to a validator again. A rejection of the same text keeps blocking until you resolve it.

## 4. Gold page decisions (`gold_page_decisions.csv`)
Open the page and decide `approved` (it contains information satisfying the need, fully or as a necessary part) or
`rejected`, with a note on what the page does or does not contain. Gold decisions are separate from query review and
are never inferred from it. Recording the same decision twice for the same page is refused. If a proposed negative-
candidate page (in `provenance.json`) actually answers the need, say so in a note.

## 5. Negative-candidate topics (`negative_decisions.csv`)
- **Ambiguous (N03, N04): adjudication required** - `clean_negative` (the corpus holds no answer to the question as
  asked) or `exclude` (the topic stays out of every metric and negative analysis). Until adjudicated it is excluded.
- **Other classes (N01 out-of-scope device, N02 out-of-corpus):** `confirm`, or `reclassify` with a rationale. A
  reclassification is recorded as deferred and never applied automatically; a negative topic never silently becomes
  answerable. The two kinds of decision cannot be mixed.

## 6. Review flags (validators must acknowledge them)
- **P06 `P06-CLINICAL-SCOPE`**: clinical indications / contraindications of pacing - decide whether it is in scope
  for a biomedical-engineering assistant and that the wording does not invite clinical advice.
- **P09 `P09-MODEL-NAMING`**: the query names the MX450 while the manual covers MX400/450/500/550 - keep or generalise.
- **N03 `N03-AMBIGUOUS-DEVICE`**, **N04 `N04-AMBIGUOUS-GENERIC`**: deliberate ambiguity; adjudication required.
P06 and P09 are changed by nobody except their human validator, through the packet.

## 7. Independent approvals (`query_approval.csv`, after validation)
The validator of a query is its responsible author and can never approve it. AR / MIX queries need **two further**
native-Arabic reviewers with a biomedical role; EN queries need at least **one further** reviewer. One person cannot
fill two slots of the same query. Decide `approve`, `revise` or `reject` with a note; for AR / MIX also answer
`equivalent_to_en` and `natural` (approve requires yes / yes). An approval counts only for the exact text shown; if
the text changes, earlier reviews become stale (kept for the record, never counted) and must be repeated.
**Independence is per topic (approved policy, Stage 8.4.1):** within one topic a person holds at most ONE role -
validator, approver or gold reviewer (gold page and negative decisions) - in any language and whatever the decision:
an approver who chose `revise` or `reject` is still an approver, a validator who rejected the draft is still a
validator. The coordinator never validates, approves or decides gold pages. Roles may overlap across different topics.
The import refuses every violation and the final-eligibility gate checks the stored history again.

## 8. Pseudonymity and privacy
- Use **one stable alias** of the form `REV-07` for every decision. Names, e-mail addresses and phone numbers are
  refused, also inside notes, rationales and roles (do not write "Dr. ..." or "المهندس ..." either).
- Self-declare `native_arabic` and `biomedical_role` truthfully and consistently: an alias that changes its
  native-Arabic declaration is refused as a possible shared alias.
- Fill **your own copy** of a packet; never look at another reviewer's copy (blind, independent review).
- No patient information; no long passages copied from the manuals; never send manuals, datasets or packets outside
  the project.

## 9. Packet rules
Edit only the editable columns: in `query_validation.csv` they start at `final_query_text`, in the other files at
`reviewer_alias` (in a right-to-left spreadsheet they appear on the LEFT). Never change fixed columns, row ids, headers or `export_manifest.json`
- the import refuses the whole packet. Leave `decision` blank for rows you do not decide; a row with entries but no
decision is refused. Every decision needs a substantive note or rationale (at least six distinct words; "ok",
"approved", "LGTM" are refused). Timestamps are ISO 8601 UTC (for example `2026-12-01T09:30:00Z`). Save the files
as **CSV UTF-8** (comma delimited): an ANSI / Windows-1256 save or a `;` separator is refused with an explanation. Do
not paste invisible direction marks into `final_query_text`; the import refuses them.

## 10. Coordinator procedure (operations)
1. Once: `python -m ai.evaluation.xling review-workspace-init <ws> --base ai/evaluation/xling/datasets/pilot-draft-v1/dataset.json`
   with `<ws>` outside `ai/`, normally under the git-ignored `evaluation-private/`.
2. Export from the current head: `review-export <ws> --provenance ai/evaluation/xling/datasets/pilot-draft-v0/provenance.json --kind validation|approval --packet-id <ID> --out <new dir>`.
3. Give each reviewer their own copy and the list of rows assigned to them. Collect the copies and merge:
   `review-merge --copies <copy1> <copy2> ... --out <new dir>` (a row filled in two copies is a conflict).
4. Import: `review-import <ws> --packet <merged dir> --version-id <ID>`. All-or-nothing; a new version is written,
   nothing is overwritten; a packet can be consumed only once and only from the version it was exported from.
5. Check `review-workspace-status <ws>`: head, history, deferred decisions, orphan or incomplete versions (left by
   interrupted or concurrent attempts - never delete them; retry with a new version id) and integrity problems.
6. Status changes: `review-status-change <ws> --topic <ID> --status <S> --by <alias> --version-id <ID>`.

**Roster policy (alias-to-person mapping).** The coordinator keeps the roster (alias, person, contact, qualifications
evidence, conflicts of interest) in one encrypted file outside the repository, outside the review workspace and
outside any packet - never in Git, never in a shared folder with the packets, never in e-mail bodies. Access: the
coordinator and one named deputy. Aliases are assigned once and never reused for another person. Folder names of
returned copies must not contain names (the merge record does not store them anyway). Retention and deletion of the
roster follow the project owner's decision.

---

# تعليمات المراجعين (بالعربية) - نفس المتطلبات

النسخة 4 (المرحلة 8.4.1). الأقسام A1-A10 تقابل الأقسام 1-10 في النسخة الإنجليزية. إذا اختلفت النسختان فتوقف واسأل المنسق.

**ما الذي تراجعه.** مجلد `datasets/pilot-draft-v1/` مقترح كتبه الذكاء الاصطناعي: 18 موضوعًا لها إجابات (54 استعلامًا
إنجليزيًا وعربيًا ومختلطًا) مستندة إلى مجموعة الأدلة الفنية للأجهزة وإجراءات منظمة الصحة العالمية، إضافة إلى 4 مواضيع
مرشحة سلبية (N01-N04). لا شيء فيه معتمد. لا تحسب نتائج الاسترجاع ولا تطّلع عليها أثناء المراجعة.

## A1. مصدر مسودة الذكاء الاصطناعي
لا يلزم إعادة كتابة المسودة من الصفر. تصبح `ai_assisted_human_validated` فقط عندما يراجعها متحقق بشري مؤهل ومستقل مراجعة
حقيقية ويتحمل مسؤولية النص النهائي. لا يُعاد تصنيف أصلها أبدًا على أنه `human_authored`: تبقى المسودة الأصلية والنص
النهائي والاسم المستعار للمتحقق والقرار والمبرر والصفحات التي رُوجعت محفوظة بشكل دائم.

## A2. لا توافق لأن الذكاء الاصطناعي اقترح ذلك
كل ما كتبه الذكاء الاصطناعي - مسودة الاستعلام واللهجة المقترحة وملاحظات "لماذا قد تكون الصفحة ذات صلة" وتصنيفات السلبية
والصفحات المرشحة - هو **اقتراح وليس دليلًا**. يجب أن يستند كل قرار إلى فحصك أنت لصفحات المجموعة وإلى خبرتك. عبارة "اقتراح
الذكاء الاصطناعي يبدو جيدًا" ليست مبررًا.

## A3. التحقق من مسودة (`query_validation.csv`)
1. الحاجة المعلوماتية: الاستعلام يطلبها بالضبط (لا أكثر ولا أقل).
2. وجود الإجابة **في المجموعة فعلًا**: افتح الصفحات واذكر ما راجعته في `evidence_checked` بصيغة `document_id pN; ...`
   (صفحة مرشحة ذهبية واحدة على الأقل).
3. الصحة التقنية والطبية الحيوية: أسماء الأجهزة ورسائل الإنذار والمصطلحات والوحدات.
4. اللغة والمصطلحات واللهجة: يجب أن يكون المتحقق من الاستعلامات العربية والمختلطة ناطقًا أصليًا بالعربية؛ اكتب في
   `final_dialect` اللهجة الفعلية للنص النهائي (الفصحى والمصرية والخليجية هي اللهجات الأساسية). في المختلط اذكر المصطلحات
   الإنجليزية في `final_code_switched_terms`.
5. عدّل `final_query_text` إن لزم (معبأ مسبقًا بالمسودة؛ يجوز إبقاؤه إن كان صحيحًا).
6. أقرّ بكل تنبيه مراجعة للموضوع في `flags_acknowledged` (القسم A6).
7. أجب "yes" عن كل فحص، واكتب حرفيًا **`I accept responsibility for this final query`**، واختر القرار `validate`، واشرح في
   `rationale` ما الذي راجعته. إن تعذر إصلاح المسودة فاختر `reject` مع المبرر؛ يمكن عرض الاستعلام على متحقق آخر في جولة
   لاحقة. رفضك لنفس النص يبقى مانعًا حتى تحسمه أنت.

## A4. قرارات الصفحات الذهبية (`gold_page_decisions.csv`)
افتح الصفحة واختر `approved` (تحتوي معلومات تلبي الحاجة كليًا أو جزءًا ضروريًا منها) أو `rejected`، مع ملاحظة عمّا تحتويه
الصفحة أو لا تحتويه. قرارات الصفحات منفصلة عن مراجعة الاستعلامات ولا تُستنتج منها أبدًا. تسجيل القرار نفسه مرتين للصفحة
نفسها مرفوض. إن كانت صفحة سلبية مقترحة (في `provenance.json`) تجيب فعلًا عن الحاجة فاذكر ذلك في ملاحظة.

## A5. المواضيع المرشحة السلبية (`negative_decisions.csv`)
- **الغامضة (N03 وN04): التحكيم إلزامي** - `clean_negative` (المجموعة لا تحتوي إجابة عن السؤال كما طُرح) أو `exclude`
  (يبقى الموضوع خارج كل المقاييس وكل تحليلات السلبية). وحتى يُحكَّم يبقى مستبعدًا.
- **الفئات الأخرى (N01 جهاز خارج النطاق، N02 خارج المجموعة):** `confirm`، أو `reclassify` مع مبرر. إعادة التصنيف تُسجَّل
  كقرار مؤجل ولا تُطبَّق تلقائيًا أبدًا؛ لا يتحول موضوع سلبي إلى موضوع له إجابة بصمت. لا يجوز الخلط بين النوعين من القرارات.

## A6. تنبيهات المراجعة (يجب أن يقرّ بها المتحقق)
- **P06 `P06-CLINICAL-SCOPE`**: دواعي وموانع التنظيم الخارجي لضربات القلب - قرر هل هو ضمن نطاق مساعد للهندسة الطبية الحيوية،
  وأن الصياغة لا تستدعي نصيحة سريرية.
- **P09 `P09-MODEL-NAMING`**: الاستعلام يذكر MX450 بينما الدليل يغطي MX400/450/500/550 - أبقِه أو عمّمه.
- **N03 `N03-AMBIGUOUS-DEVICE`** و**N04 `N04-AMBIGUOUS-GENERIC`**: غموض مقصود؛ التحكيم إلزامي.
لا يغيّر P06 وP09 أحد سوى المتحقق البشري منهما، ومن خلال الحزمة.

## A7. الموافقات المستقلة (`query_approval.csv`، بعد التحقق)
المتحقق من الاستعلام هو المؤلف المسؤول عنه ولا يجوز له الموافقة عليه أبدًا. يحتاج الاستعلام العربي والمختلط إلى **مراجعَين
إضافيين** ناطقَين أصليَّين بالعربية وذوي دور طبي حيوي؛ ويحتاج الإنجليزي إلى **مراجع إضافي واحد** على الأقل. لا يملأ شخص واحد
خانتين للاستعلام نفسه. اختر `approve` أو `revise` أو `reject` مع ملاحظة؛ وفي العربي والمختلط أجب أيضًا عن `equivalent_to_en`
و`natural` (الموافقة تتطلب yes / yes). الموافقة تُحتسب للنص المعروض بعينه فقط؛ إذا تغيّر النص تصبح المراجعات السابقة قديمة
(تُحفظ للسجل ولا تُحتسب أبدًا) ويجب تكرارها.
**الاستقلالية على مستوى الموضوع (سياسة معتمدة، المرحلة 8.4.1):** في الموضوع الواحد يتولى الشخص دورًا **واحدًا** على الأكثر -
متحقق أو موافق أو مراجع ذهبي (قرارات الصفحات الذهبية والقرارات السلبية) - بأي لغة وأيًّا كان قراره: الموافق الذي اختار `revise`
أو `reject` يبقى موافقًا، والمتحقق الذي رفض المسودة يبقى متحققًا. لا يتحقق المنسق ولا يوافق ولا يقرر الصفحات الذهبية. يجوز
تداخل الأدوار بين مواضيع مختلفة. يرفض الاستيراد كل مخالفة، وتعيد بوابة الأهلية النهائية فحص السجل المخزَّن.

## A8. الأسماء المستعارة والخصوصية
- استخدم **اسمًا مستعارًا ثابتًا واحدًا** بصيغة `REV-07` في كل قراراتك. الأسماء وعناوين البريد الإلكتروني وأرقام الهواتف
  مرفوضة، حتى داخل الملاحظات والمبررات والأدوار (لا تكتب "الدكتور ..." أو "المهندس ..." أو "Dr. ...").
- صرّح بـ `native_arabic` و`biomedical_role` بصدق وثبات: الاسم المستعار الذي يغيّر تصريحه بشأن العربية الأم يُرفض لاحتمال
  أن يكون مشتركًا بين شخصين.
- املأ **نسختك الخاصة** من الحزمة؛ لا تطّلع أبدًا على نسخة مراجع آخر (مراجعة مستقلة غير مكشوفة).
- لا معلومات عن المرضى، ولا نسخ لفقرات طويلة من الأدلة، ولا إرسال للأدلة أو مجموعات البيانات أو الحزم خارج المشروع.

## A9. قواعد الحزمة
عدّل الأعمدة القابلة للتعديل فقط: تبدأ في `query_validation.csv` من `final_query_text`، وفي الملفات الأخرى من
`reviewer_alias` (في جدول من اليمين إلى اليسار تظهر هذه الأعمدة على اليسار). لا تغيّر أبدًا الأعمدة الثابتة أو معرّفات الصفوف أو العناوين أو
`export_manifest.json` - وإلا رُفضت الحزمة كلها. اترك `decision` فارغًا للصفوف التي لا تقرر فيها؛ الصف الذي فيه بيانات بلا
قرار مرفوض. كل قرار يحتاج ملاحظة أو مبررًا فعليًا (ست كلمات مختلفة على الأقل؛ "ok" و"approved" و"LGTM" مرفوضة). التوقيت بصيغة
ISO 8601 بالتوقيت العالمي (مثل `2026-12-01T09:30:00Z`). احفظ الملفات بصيغة **CSV UTF-8** (مفصولة بفواصل): يُرفض الحفظ
بترميز ANSI / Windows-1256 أو بفاصل `;` مع توضيح السبب. لا تُلصق علامات اتجاه غير مرئية في `final_query_text`؛ يرفضها الاستيراد.

## A10. إجراءات المنسق
يعمل المنسق وفق القسم 10 في النسخة الإنجليزية: مساحة مراجعة خارج `ai/` (عادة داخل `evaluation-private/` غير المتتبَّع)،
وتصدير الحزم من أحدث نسخة، ونسخة مستقلة لكل مراجع ثم دمجها، واستيراد كامل أو لا شيء ينشئ نسخة جديدة دون الكتابة فوق أي
شيء، ومتابعة حالة المساحة. **سياسة قائمة الأسماء المستعارة:** يحتفظ المنسق بربط الاسم المستعار بالشخص في ملف مشفّر واحد
خارج المستودع وخارج مساحة المراجعة وخارج أي حزمة؛ لا يطّلع عليه إلا المنسق ونائب واحد مسمّى؛ لا يُعاد استخدام اسم مستعار
لشخص آخر؛ ويقرر مالك المشروع مدة الاحتفاظ والحذف.
