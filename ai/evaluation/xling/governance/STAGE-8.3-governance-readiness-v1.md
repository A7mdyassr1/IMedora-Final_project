# Governance readiness report - reviewer operations (Stage 8.3) - v1

Write-once document: a later assessment is a new file (`-v2`), never an edit of this one.
Written 2026-11-19 against branch `feature/ai-10.1` at `6f64214` (Stage 8.3 code commits `0128f5f`, `2d50888`,
`6f64214`); dataset under review `imedora-xling-pilot-draft-v1`, SHA-256
`ea46efd4dd61b3ae914b54b9ec7c59dc00d7fd23bf48cb70505cd69184990ea3`; frozen corpus `e03f461a...`.

**This report assesses the review WORKFLOW only. The dataset is NOT human-reviewed and NOT evaluation-ready: all 66
queries are AI drafts, no gold page is decided, no negative is adjudicated, no topic is approved, no retrieval scoring
was run.**

Statuses: **VERIFIED** (behaviour proven by the cited automated tests) - **PARTIAL** (part proven, limits stated) -
**NOT VERIFIED** - **HUMAN DECISION** (policy or process the software cannot settle) - **BLOCKED (environment)**.
Test references are files under `ai/evaluation/xling/tests/`. Test results at `6f64214`: project venv 862 passed /
7 skipped; system Python 863 / 6; evaluation venv with real models 751 / 2; review-specific files
(`test_review_ops.py`, `test_review_workflow.py`, `test_ai_assisted.py`, `test_reviewer_instructions.py`) 116 passed.

## 1. Operational audit of export / import

| # | Requirement | Status | Evidence | Notes / residual risk |
|---|---|---|---|---|
| 1.1 | Reviewer can identify the dataset version | PARTIAL | `test_review_workflow.py::test_validation_packet_contents` (manifest `dataset_sha256`); packet `README.md` and `review-export` output show dataset id + full SHA-256 | CSV rows themselves carry no dataset hash: a reviewer who only opens a CSV cannot see the version. Fix needs a packet-format change (would alter the committed example packet; deferred). |
| 1.2 | Every packet tied to one immutable dataset hash | VERIFIED | `test_review_workflow.py::test_a_packet_cannot_be_applied_to_another_dataset_version`; `test_review_ops.py::test_a_packet_from_an_older_version_is_stale` | |
| 1.3 | Fixed fields cannot change undetected | PARTIAL | `test_review_workflow.py::test_tampered_packets_are_refused` (fixed cells, header, unknown/duplicate rows, manifest); `test_review_ops.py::test_merge_refuses_conflicting_or_tampered_copies` | Tamper-EVIDENT against accidental or casual edits. Digests are unkeyed SHA-256: an insider with the code could forge a consistent manifest. A keyed MAC held by the coordinator would close this (HUMAN DECISION). |
| 1.4 | Editable fields distinguished from fixed fields | PARTIAL | manifest `fixed_columns`; instructions sections 9 / A9 name the first editable column | No visual marking inside the CSV. The exporter's packet README still says "right-hand columns", wrong in right-to-left spreadsheets (instructions corrected; README text left unchanged so the committed example packet is not overwritten). |
| 1.5 | AI drafts cannot be approved before validation | VERIFIED | `test_review_workflow.py::test_validation_packet_contents` (approval export has no draft rows); `test_ai_draft.py::test_an_ai_draft_topic_cannot_be_marked_approved`; unknown rows refused (1.3) | |
| 1.6 | No approvals retained for an older text hash | VERIFIED | `test_ai_assisted.py::test_only_reviews_bound_to_the_validated_text_count`, `::test_a_rejection_of_the_same_text_blocks_but_one_of_a_superseded_draft_does_not`; `test_review_ops.py::test_a_rejected_draft_can_be_validated_in_a_later_round` | Stage 8.3 correction (`2d50888`): stale reviews were permanently BLOCKING (a Stage 8.2 bug); they are now ignored, never counted, and listed (`stale_reviews_ignored`). |
| 1.7 | Repeated exports / imports never silently duplicate or overwrite | VERIFIED | `test_review_ops.py::test_a_consumed_packet_can_never_be_imported_again`, `::test_concurrent_imports_against_the_same_parent_never_fork`, `::test_duplicate_gold_decisions_are_refused_but_a_new_decision_supersedes`; `test_review_workflow.py::test_import_outputs_are_write_once_and_never_inside_ai` | Before `0128f5f` the same packet could be imported twice into the same parent, creating two sibling versions (reproduced in the audit). Repeated EXPORTS are allowed (new folders); only one packet per version can ever be imported, the others become stale. |
| 1.8 | Deferred decisions visible and traceable | VERIFIED | `test_review_ops.py::test_deferred_negative_decisions_stay_visible_and_unapplied`; `test_review_workflow.py::test_negative_decisions_stay_separate_and_never_make_a_topic_answerable` | Visible in import records and `review-workspace-status`; not in `dataset-readiness` (which still lists the topic as lacking a gold reviewer). |
| 1.9 | Errors explain the failure without private data | VERIFIED (tested patterns) | `test_review_ops.py::test_direct_identifiers_are_refused_and_never_echoed` | Before `0128f5f` a rejected alias (possibly a real name) was echoed in the error. |

## 2. Reviewer identity and privacy governance

| # | Requirement | Status | Evidence | Notes |
|---|---|---|---|---|
| 2.1 | Pseudonyms unique and stable | PARTIAL + HUMAN DECISION | format: `test_review_workflow.py::test_only_pseudonymous_aliases_are_accepted`; stability: `test_review_ops.py::test_an_alias_cannot_change_its_self_declared_native_status` | Software cannot know whether one alias is one person; uniqueness depends on the private roster process. |
| 2.2 | Real identities / alias mappings never enter evaluation artifacts | PARTIAL | alias regex; free-text screen; merge record stores copy positions, not folder names (`test_review_ops.py::test_parallel_copies_merge_and_import`) | The screen detects e-mails, phone numbers and title + name (EN / AR). A bare personal name ("Ahmed checked this") is NOT detectable. |
| 2.3 | Names, e-mails, phones rejected where prohibited | VERIFIED (patterns) / NOT VERIFIED (bare names) | `::test_direct_identifiers_are_refused_and_never_echoed`; false-positive guard `::test_identifier_screen_does_not_flag_technical_content` | |
| 2.4 | Qualifications self-declared and traceable | VERIFIED | `native_arabic`, `biomedical_role` stored with alias, timestamp, packet id and row digest per decision (`test_review_workflow.py::test_validation_import_preserves_the_ai_draft_and_writes_a_new_version`) | Truthfulness is checked by the coordinator against the roster (HUMAN). |
| 2.5 | Roster storage and access policy documented | VERIFIED (documented) / HUMAN DECISION (implementation) | `review/REVIEWER_INSTRUCTIONS.md` sections 10 / A10 | No roster was created. Owner must choose the encrypted location, the deputy and the retention period. |
| 2.6 | Logs and exceptions do not leak identities | VERIFIED (workflow errors) | 1.9 | CLI success output prints pseudonyms only. |
| 2.7 | Independence across validation, approval and gold decisions | PARTIAL + HUMAN DECISION | validator never approves: `test_review_workflow.py::test_validator_cannot_approve_and_one_reviewer_cannot_fill_two_slots`; `test_ai_assisted.py::test_the_validator_never_counts_as_an_approver` | Allowed by the current policy (not changed here): the EN validator approving the topic's AR query; a gold reviewer also validating or approving queries of the same topic. Whether to forbid these is a policy decision. |

## 3. Workload (from dataset v1, computed - no reductions)

| Task | Count | Who | Depends on |
|---|---|---|---|
| Validation of AI drafts | 66 (22 EN, 22 AR, 22 MIX) | 1 validator per query; AR / MIX native-Arabic | - |
| - of which review-flag acknowledgements | 12 (P06, P09, N03, N04 x 3 variants) | the validators | inside the 66, not extra tasks |
| Gold page decisions | 23 (18 topics; P01, P04, P05, P13, P17 have 2 pages) | gold reviewer | - |
| Negative decisions | 4: 2 adjudications (N03, N04) + 2 confirmations (N01, N02) | adjudicator / gold reviewer | - |
| Named gold reviewer per topic | 22 | - | satisfied BY the 23 gold + 4 negative decisions, not extra tasks |
| EN approvals | 22 (1 per topic, incl. N01-N04) | independent of the validator | EN validation |
| AR / MIX approvals | 88 (44 queries x 2) | native-Arabic, independent of the validator, 2 distinct people | that query's validation, and EN validation (equivalence is to the final EN) |
| Topic status changes | 22 | coordinator | everything above |

Total: 203 reviewer decisions + 22 coordinator status changes. Each AR / MIX query needs 3 different native-Arabic
biomedical people (1 validator + 2 approvers): 132 native-Arabic tasks. Minimum team: 3 native-Arabic biomedical
reviewers (who can also cover EN) + 1 coordinator; recommended 5-6 to spread load and keep blind review practical.
Note: a deferred reclassification (N01 / N02) leaves that topic without a gold reviewer until the coordinator decides.

Suggested execution order (minimises conflicts and repeat work):
1. Coordinator: roster, alias assignment, decisions on the open policy questions (section 6), workspace init from v1.
2. Round V (one validation packet, blind copies merged): gold pages (23) and negatives (4) in parallel with EN
   validations (22) and AR / MIX validations (44). Assign rows so that no validator is also planned as an approver of
   the same query. Import once.
3. Round V2 (only if needed): re-validation of rejected drafts.
4. Round A (approval packet from the new head): EN 22 + AR / MIX 88, blind copies, two distinct AR / MIX approvers per
   query (slots R1 / R2). Import once; repeat a round only for revise / reject outcomes.
5. Coordinator status changes topic by topic (the schema refuses `approved` until every rule is met).
Only one packet per version can be imported; export the next packet only after the previous import.

## 4. English / Arabic instruction consistency
Status: VERIFIED for the listed requirements after `6f64214` - `test_reviewer_instructions.py` (markers present in both
versions, mirrored sections 1-10 / A1-A10, "proposal, not evidence" in both, every documented command exists).
Discrepancies found and fixed: the Arabic summary lacked review flags, gold decisions, negative adjudication, preserved
AI-draft provenance, the two further native-Arabic approvers and the identifier ban; neither version stated that an AI
proposal is never evidence; commands were outdated; "right-hand columns" is wrong in RTL sheets.
HUMAN DECISION: the Arabic text was written by the AI assistant; a native-Arabic reviewer should proofread it
(terminology, register) before use.

## 5. Recovery and failure tests (all in temporary directories, synthetic TST-xx reviewers)

| Scenario | Status | Test(s) |
|---|---|---|
| Interrupted export | VERIFIED | `test_review_ops.py::test_interrupted_export_leaves_a_visibly_incomplete_packet` |
| Interrupted import | VERIFIED | `::test_interrupted_import_before_the_seal_is_incomplete_and_recoverable`, `::test_crash_between_seal_and_claim_leaves_an_orphan` |
| Re-importing a consumed packet | VERIFIED | `::test_a_consumed_packet_can_never_be_imported_again` |
| Concurrent imports, same parent | VERIFIED (threads, local NTFS) | `::test_concurrent_imports_against_the_same_parent_never_fork` |
| Partially written artifact | VERIFIED | `::test_partially_written_version_dir_blocks_reuse_of_its_id_only` |
| Missing / corrupted manifest | VERIFIED | `::test_missing_or_corrupted_manifests_are_refused` |
| Dataset lineage mismatch | VERIFIED | `::test_tampered_history_and_lineage_mismatch_are_detected`, `::test_lineage_mismatch_is_reported_even_with_a_valid_seal` |
| Reviewer alias conflicts | VERIFIED | `::test_an_alias_cannot_change_its_self_declared_native_status` |
| Privacy leakage in errors | VERIFIED (patterns) | `::test_direct_identifiers_are_refused_and_never_echoed` |
| Duplicate gold decisions | VERIFIED | `::test_duplicate_gold_decisions_are_refused_but_a_new_decision_supersedes`; `test_review_workflow.py::test_gold_decisions_conflict_on_the_same_timestamp` |
| Deferred negative decisions | VERIFIED | `::test_deferred_negative_decisions_stay_visible_and_unapplied` |
| Recovery without modifying immutable artifacts | VERIFIED | snapshot comparisons in the interrupted-import, manifest and status-change tests |

## 6. Requires human decision
1. Keyed MAC / signature for packets (1.3).
2. Whether to forbid cross-variant and gold / validation overlap of the same person within one topic (2.7).
3. Roster implementation: encrypted location, deputy, retention (2.5).
4. Native-Arabic proofreading of the Arabic instructions (4).
5. P06 scope and P09 naming (validators decide through the packet, recorded).
6. Handling of deferred reclassifications (N01 / N02) and who resolves a validator / rejecter disagreement.
7. Recruitment of at least 3 (recommended 5-6) native-Arabic biomedical reviewers.
8. Packet-format v2 (dataset hash in every row, visual marking of editable columns) - would add a new example packet.

## 7. Blocked by environment / not verified
- Linux: BLOCKED (no WSL, Docker or CI; see `setup/LINUX_VALIDATION.md`). Exclusive-create semantics verified on local
  Windows NTFS only.
- Workspaces on network or synced folders (SMB, cloud sync): NOT VERIFIED - exclusive creation may not be atomic there;
  keep the workspace on a local disk.
- Detection of bare personal names in free text: NOT VERIFIED (not reliably detectable).
- Real reviewer usability (spreadsheet behaviour with BOM, RTL, quoting in Excel / LibreOffice): NOT VERIFIED -
  automated tests simulate re-saving only.
