# Reviewer onboarding and controlled pilot plan (Stage 8.4 / 8.4.1) - v1

Write-once document: a later revision is a new file (`-v2`), never an edit of this one.
Written 2026-11-21 on branch `feature/ai-10.1` (base commit `8307251`, Stage 8.4 / 8.4.1 changes uncommitted at the
time of writing). Dataset `imedora-xling-pilot-draft-v1`, SHA-256
`ea46efd4dd61b3ae914b54b9ec7c59dc00d7fd23bf48cb70505cd69184990ea3`.

**Nothing in this document is a review. The dataset is NOT human-reviewed and NOT evaluation-ready. No reviewer has
been recruited, no alias has been assigned and no roster exists. Role names below (V-EN, V-AR, G, A1, A2, C, D) are
planning placeholders, never aliases: real aliases are assigned by the coordinator in the private roster only.**

## 1. Pilot topic: P18 (recommended)

| Criterion | P18 - IPM completion-rate target |
|---|---|
| Information need | The IPM completion-rate indicator and its targets: above 90% overall, higher (e.g. above 95%) for the highest-priority devices. |
| Answerability | Answerable from one page: `sops-medical-equipment-maintenance-programme-overview` p36 (chunks `::p36::1`-`::p36::3`, section 5.4.1) states "A good completion rate goal is to be above 90%" and "The highest priority devices should have the highest completion rate goal, e.g., over 95%". Checked against the frozen corpus text. |
| Gold-page clarity | One candidate page, one gold decision; the answer is stated verbatim, not inferred. |
| Biomedical risk | Low: a maintenance-management indicator; no patient, clinical or device-operation advice. |
| Language / dialect | EN; AR = Gulf (primary dialect); MIX = MSA with `IPM completion rate`, `highest priority` code-switched. Two numeric entities (90%, 95%) must survive in Arabic. |
| Review flags | None. |
| Negative-topic dependencies | None on p36. N04 cites other pages of the same document (p13, p73); its adjudication is independent of P18. |
| Workflow coverage | Every step once: 3 validations (EN, AR, MIX), 1 gold-page decision, 5 approvals (EN 1, AR 2, MIX 2), 2 coordinator status changes. Exercised end to end by the synthetic dry run `test_pilot_dry_run.py::test_pilot_dry_run_end_to_end`. |

Things the validators must check for P18 (not decided here): whether "الصيانة الوقائية المجدولة" is the right Arabic
rendering of IPM; whether "good target" in the EN query over-states "e.g., over 95%" (the page gives an example, not
a standard); whether the Gulf AR wording is natural.

Alternatives considered and not chosen:
- **P16** (inventory numbering systems, one page): a good runner-up; no numeric entities, so it exercises less.
- **P03** (battery charging time): the ambiguous negative **N03** deliberately conflicts with P03's page (anesthesia
  p44); a pilot decision on P03 would bias the later N03 adjudication.
- **P06, P09**: open review flags (`P06-CLINICAL-SCOPE`, `P09-MODEL-NAMING`) need validator decisions first; P06 is
  clinical in scope. Not suitable for a first pilot.
- **P01, P04, P05, P13, P17**: two gold pages each (more decisions, one page possibly marginal). P05 / P06 / P10 are
  closer to clinical practice.
- **N01-N04**: the negative workflow (confirm / reclassify / adjudicate) is better piloted in a second round, after
  the positive path has worked once.

## 2. Reviewer qualifications

| Role | Required (cannot be reduced) | Checked by code | Checked by people |
|---|---|---|---|
| EN validator (V-EN) | Biomedical role; reads the English manual page; not the AI drafter | alias format; role non-empty; rationale not a rubber stamp; evidence page is a gold candidate; responsibility statement verbatim | role truthful (roster) |
| AR / MIX validator (V-AR) | Native Arabic **and** biomedical role | `native_arabic = yes` required by the schema; alias declaration consistent across records | native status truthful (roster) |
| EN approver | At least 1; holds no other role in the topic | count rule; per-topic independence at import and in G2 | preference for biomedical / clinical engineering background is an advisory only |
| AR / MIX approvers (A1, A2) | 2 **distinct** native-Arabic reviewers with a biomedical role, per query; no other role in the topic | count, native, role, `equivalent_to_en = natural = yes`, distinct slots, per-topic independence | qualifications truthful |
| Gold reviewer (G) | Biomedical role; reads the English page; no other role in the topic | per-topic independence; note required; duplicate decision refused | - |
| Coordinator (C) | Holds the roster; runs the CLI; assigns rows; never a reviewer in the pilot | a status change by any reviewer is refused; once C has changed a status, any review by C is refused (import and G2); status `approved` refused unless every rule is met | everything in section 6 |
| Deputy (D) | Named in advance; second roster holder; not a reviewer of a topic whose plan they checked | - | section 6 |

## 3. Pseudonyms and privacy (summary of `review/REVIEWER_INSTRUCTIONS.md` sections 8 / A8 and 10)
- One stable alias per person, of the form `REV-07`, assigned once by the coordinator and never reused.
- No names, e-mail addresses, phone numbers or "Dr. / المهندس ..." anywhere in a packet - the import refuses the
  patterns it can detect and never echoes the value. **A bare personal name is not detectable**: reviewers must not
  write one.
- `native_arabic` and `biomedical_role` are self-declared; an alias that changes its native declaration is refused as
  a possibly shared alias.
- Each reviewer fills their own copy; folder names of copies may contain names (the merge record never stores them),
  but the roster is the only place that links aliases to people. It is one encrypted file outside the repository,
  the workspace and every packet, readable by the coordinator and the deputy only.
- **Alias-to-person verification is a human responsibility.** The software sees aliases only. It enforces the
  independence rules per alias; it cannot know that two unrelated aliases belong to one person, or that an alias
  is used by someone other than the person it was issued to. Only the coordinator and the deputy, checking the
  private roster, can verify that one person holds one alias and that the planned roles respect independence. Alias
  uniqueness across real people is NOT technically guaranteed.

## 4. Role-independence matrix (approved policy, Stage 8.4.1)

Within one topic a person holds at most ONE of the roles validator, approver and gold reviewer (gold page and
negative decisions), in any language and whatever the decision. Roles come from the packet assignment and the
review history, not from the outcome: an approver who decided `revise` or `reject` is an approver; a validator who
rejected the draft is a validator. The coordinator holds none of these roles. Roles may overlap across topics.
Every review record now stores its `role` (set by the importer from the packet kind), and `rules.role_conflicts`
derives every role from the stored history. The same function is applied at **import** (a packet that would create a
conflict is refused whole) and in the **final-eligibility gate G2** (a conflicting topic is never eligible, and a
stored `approved` status with a conflict is refused on load).

| Same person in two roles, same topic | Rule | Import | Gate G2 |
|---|---|---|---|
| AI drafter / validator | forbidden | schema | schema |
| Validator / approver (any language, any decision) | forbidden | `test_review_independence.py::test_a_validator_cannot_approve_any_query_of_the_same_topic` | `test_g2_independence.py::test_conflicting_roles_across_languages_of_one_topic_are_ineligible` |
| Validator / gold reviewer (gold page or negative) | forbidden | `test_review_independence.py::test_a_validator_cannot_decide_gold_pages_or_negatives_of_the_same_topic` | `test_g2_independence.py::test_gold_review_and_validation_by_one_person_is_ineligible` |
| Approver (approve, revise or reject) / validator or gold reviewer | forbidden | `test_review_independence.py::test_an_approver_cannot_later_validate_or_decide_gold_for_the_same_topic` | `test_g2_independence.py::test_an_approver_who_only_revised_or_rejected_is_still_an_approver` |
| Gold reviewer / validator or approver | forbidden | `test_review_independence.py::test_a_gold_reviewer_cannot_later_validate_or_approve_the_same_topic` | as above |
| Validator who rejected the draft / approver or gold reviewer | forbidden | `test_review_independence.py::test_a_validator_who_rejected_the_draft_is_still_the_topics_validator` | role stored on the record |
| Coordinator / any reviewer role (any topic of the dataset) | forbidden | `test_review_independence.py::test_the_coordinator_never_reviews_and_a_reviewer_never_coordinates` | `test_g2_independence.py::test_coordinator_participation_is_ineligible` |
| Two approver slots of one query | forbidden | import (same packet); later packets count the reviewer once | count rule |
| One role on several variants of a topic; any roles on different topics | allowed | `test_review_independence.py::test_roles_may_overlap_across_different_topics_and_variants_of_one_role` | `test_g2_independence.py::test_the_workflow_built_topic_is_eligible_and_roles_come_from_the_stored_history` |
| Edited / inconsistent history (role removed or relabelled, approval before validation, unnamed gold decider) | ineligible | - | `test_g2_independence.py::test_tampered_or_inconsistent_review_history_is_ineligible` |
| Any conflict or unverifiable history already present in the parent (only possible through an edit outside the workflow) | every import (before the packet is read) and every status change refused; nothing written; no alias in the message; read-only status, readiness and validation still work | `test_parent_integrity.py::test_an_existing_conflict_in_the_parent_refuses_every_import`, `test_parent_integrity.py::test_a_conflicted_or_unverifiable_parent_cannot_receive_a_status_change` | same rules as G2 |

**Enforcement boundaries (what software cannot see):**
1. **One person, several aliases.** Rules are enforced per alias. The software cannot know that two unrelated
   aliases belong to one person: only the coordinator and the deputy can check this against the private roster.
2. **The coordinator's identity** becomes known to the software only once that alias changes a topic's status
   (merging and importing record no alias). Before that, keeping the coordinator out of every review row is the
   coordinator's and the deputy's duty, checked against the roster.
3. **Deferred reclassification requests** (negative topics) are kept in the import record, not in the dataset, so G2
   cannot see who asked; the import-time check covers them.
4. **History predating Stage 8.4.1.** A review record without a `role` counts as an approval on a human-authored query
   (that workflow has no validation step); on an AI-assisted query it makes the topic ineligible as unverifiable.
   No real review record exists yet, so nothing is affected.
5. Qualifications (`native_arabic`, `biomedical_role`) are self-declared; their truth is checked against the roster.

## 5. Assignment recommendation for the P18 pilot (placeholders)

| Placeholder | Rows in the validation packet | Rows in the approval packet | Must not be |
|---|---|---|---|
| V-EN | `VAL-P18-EN` | - | G, A1, A2, C |
| V-AR (native) | `VAL-P18-AR`, `VAL-P18-MIX` | - | G, A1, A2, C |
| G | `GOLD-P18-sops-medical-equipment-maintenance-programme-overview-p36` | - | V-EN, V-AR, A1, A2, C |
| A1 (native) | - | `APR-P18-EN-R1`, `APR-P18-AR-R1`, `APR-P18-MIX-R1` | V-EN, V-AR, G, A2, C |
| A2 (native) | - | `APR-P18-AR-R2`, `APR-P18-MIX-R2` | V-EN, V-AR, G, A1, C |
| C | merge, import, status changes | merge, import | any reviewer role in the pilot (enforced once C changes a status) |

Minimum: 4 reviewers (one native validator for all three variants, G, A1, A2) + coordinator; one person may hold one
role on several variants (A1 approving EN, AR and MIX), never two roles in the topic. Recommended for the pilot: 5
reviewers (separate EN and Arabic validators) + coordinator + deputy. Each reviewer gets a separate copy and is told
only their own row ids. Every other row stays blank (blank rows are "not decided").

## 6. Coordinator and deputy responsibilities
Coordinator: keep the roster; assign aliases once; check the independence plan (section 5) against the roster before
handing out copies, including the cases code cannot catch (section 4); export only from the current head; collect
copies, merge, import; never edit a packet, a version or the ledger; read `review-workspace-status` after every
import; never delete orphan or incomplete versions; perform status changes; keep the workspace backed up; record
every decision the software cannot make (who, what, when) outside the repository with the roster.
Deputy: holds a second roster key; takes over when the coordinator is unavailable; checks the coordinator's
independence plan before each round (four-eyes); never reviews rows of a topic whose plan they checked.

## 7. Local NTFS workspace setup (Windows)
1. Use a local fixed NTFS drive. Check in PowerShell: `Get-Volume -DriveLetter D | Format-List FileSystem, DriveType`
   must show `NTFS` and `Fixed`. Not a network share (`\\server\...`), not OneDrive / Dropbox / Google Drive or any
   synced folder, not a USB stick formatted FAT32 / exFAT (no hard links: every import fails safely - shown with
   simulated volumes, never run on a real one).
2. Workspace under the git-ignored `evaluation-private/` folder at the repository root, e.g.
   `evaluation-private\review-ws-pilot`. Packets for reviewers go to a separate folder; copies returned by reviewers to
   another; never inside `ai/` (the harness refuses it).
3. From the repository root, with the project environment: `python -m ai.evaluation.xling verify-corpus`, then
   `python -m ai.evaluation.xling validate-dataset ai/evaluation/xling/datasets/pilot-draft-v1/dataset.json`, then
   `review-workspace-init` and the commands in `review/REVIEWER_INSTRUCTIONS.md` section 10.
4. Run one CLI command at a time. Concurrent imports are safe (one wins, the other is refused) but pointless.
5. Back up the whole workspace folder after every successful import (a plain copy to another local disk). Restore by
   copying it back; never merge two workspace folders.

## 8. Recovery and escalation

| Message / symptom | Meaning | Action | Escalate to |
|---|---|---|---|
| `not UTF-8 text` / `saved with ';'` | spreadsheet save format | reviewer re-saves as CSV UTF-8 (comma) | - |
| `header changed` / `fixed cells ... changed` / `manifest hash mismatch` | packet edited outside the editable columns | give the reviewer a fresh copy of the same packet; re-enter decisions | coordinator |
| `invisible control or direction characters` | hidden marks pasted into the query text | retype the text | - |
| `independence: ... holds more than one reviewer role` / `is a coordinator and also acts as` | assignment violates the policy | reassign the row to another reviewer; the whole packet was refused, nothing applied | coordinator |
| `the coordinator must not review` | a reviewer tried to change a topic's status | the coordinator (never a reviewer) performs status changes | coordinator |
| `the parent dataset version already breaks reviewer independence (...)` | the stored history was edited outside the workflow; the message lists topics and conflict categories only | STOP: no packet can be imported and no status changed; inspect with `review-workspace-status` / `dataset-readiness`; restore the last good backup or have the owner correct the history; never work around it | project owner |
| `alias conflict` | an alias declared native Arabic differently | check the roster: possible shared alias | coordinator + deputy |
| `different dataset version (stale)` | packet exported before the last import | export a new packet from the current head | - |
| `already consumed by version ...` | replay of an imported packet | nothing to do | - |
| `a successor of this version was already recorded` | another import won the race | read status; export from the new head | coordinator |
| orphan / incomplete versions in status | interrupted or failed attempts | normal; never delete; retry with a NEW version id | - |
| `integrity_problems` not empty | stored history changed after writing | STOP all imports; restore the last backup; investigate | project owner |
| a real name or contact detail found in a version | privacy incident (bare names are not detectable) | stop; do not share the workspace; the owner decides whether to discard and re-import | project owner |

Escalation order: reviewer -> coordinator -> deputy (if the coordinator is unavailable) -> project owner (policy,
privacy and integrity decisions).

## 9. Arabic / English instruction consistency (review of `review/REVIEWER_INSTRUCTIONS.md`, version 4)
- Sections 1-10 and A1-A10 mirror each other and every technical marker appears in both languages, now including
  `CSV UTF-8` and `Windows-1256` (`test_reviewer_instructions.py::test_sections_mirror_each_other`,
  `test_reviewer_instructions.py::test_both_language_versions_state_the_requirement`).
- Stages 8.4 / 8.4.1 added the same paragraphs to both languages: the final per-topic independence policy (7 / A7:
  one role per person per topic, any language and decision, no coordinator review) and the save format and
  invisible-mark rule (9 / A9).
- Known remaining discrepancy (from Stage 8.3, unchanged): the generated packet `README.md` says "the right-hand ones";
  in a right-to-left spreadsheet they are on the left. Changing it changes the committed example packet (deferred).
- **Arabic proofreading: PENDING.** The Arabic text (including the Stage 8.4 / 8.4.1 additions) was written by the
  AI assistant and has **not** been proofread by a native speaker; no packet may be sent before it is.

## 10. Native-Arabic proofreading checklist (for the proofreader, before any packet is sent)
1. Each A-section says the same as its English section: no requirement added, softened or lost.
2. Consistent role terms throughout: validator (المتحقق), approver (الموافق / المراجع), gold reviewer (المراجع
   الذهبي), gold page (الصفحة الذهبية), coordinator (المنسق).
3. Register: clear Modern Standard Arabic, gender-inclusive wording, no dialect in the instructions themselves.
4. Technical tokens stay in Latin script exactly (`final_query_text`, `REV-07`, `CSV UTF-8` ...) and render correctly
   inside right-to-left lines; the responsibility statement stays in English verbatim.
5. Arabic punctuation (، ؛ ؟) and numerals are consistent; dates and timestamps stay in ISO form.
6. Nothing suggests an AI proposal is evidence or that the AI draft may be approved as is.
7. Dialect names (Gulf, Egyptian, MSA) are named the way reviewers would recognise them.
8. "biomedical role" is rendered so that biomedical / clinical engineers recognise themselves (not only physicians).
9. The proofreader records the result (alias, date, changes requested) with the coordinator; corrections are made in
   a new instructions version and re-checked by the tests above.
