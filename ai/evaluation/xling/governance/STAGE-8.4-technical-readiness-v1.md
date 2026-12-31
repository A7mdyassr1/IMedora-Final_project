# Technical readiness report - cross-lingual evaluation infrastructure (Stages 8.4 - 8.4.3) - v1

Write-once document: a later assessment is a new file (`-v2`), never an edit of this one.
Written 2026-11-21 on branch `feature/ai-10.1`, base commit `8307251` plus the Stage 8.4 - 8.4.3 working-tree changes
listed in section 11. Dataset `imedora-xling-pilot-draft-v1`, SHA-256
`ea46efd4dd61b3ae914b54b9ec7c59dc00d7fd23bf48cb70505cd69184990ea3`; frozen corpus `chunks.json`, SHA-256 `e03f461a...`
(4372 chunks, 8 documents).

**The dataset is NOT human-reviewed and NOT evaluation-ready.** All 66 queries are AI drafts; no gold page is decided,
no negative is adjudicated, no topic is approved, and no retrieval scoring has been run. The Stage 8.4 pilot run in
section 8 used synthetic test-only reviewers in a temporary directory: it is a dry run of the software, **not a human
evaluation**, and none of its outputs exist outside that directory.

Status vocabulary: **VERIFIED** (behaviour shown by the cited automated tests and, where stated, by inspection of
the code) - **PARTIAL** (part shown; limits stated) - **NOT VERIFIED** - **DEFECTIVE** (a defect found; "fixed" says
whether Stages 8.4 - 8.4.3 fixed it) - **BLOCKED** (environment) - **HUMAN DECISION**. A status describes the
evidence, not a promise: passing tests show the tested behaviour only.

## 1. Architecture and subsystem responsibilities

| Layer | Modules | Responsibility |
|---|---|---|
| Inputs | `corpus.py`, `dataset.py`, `schemas.py`, `rules.py` | frozen-corpus hash check; strict dataset schema (no duplicate keys, NaN or BOM); approval rule G2 including reviewer-role independence; patient-information rules |
| Review workflow | `review_workflow.py` | packet export (self-hashed manifest, per-row digests), all-or-nothing import, lineage rules, independence, privacy screen |
| Review operations | `review_ops.py`, `__main__.py` | linear workspace, sealed versions, exclusive successor claim, blind-copy merge, status, CLI |
| Write path | `artifacts.py` | the only writer: exclusive create, exclusive hard link, never inside `ai/` |
| Readiness | `readiness.py`, `eligibility.py` | read-only report of missing human decisions; final-gate eligibility |
| Evaluation (later stages) | `pooling.py`, `judging.py`, `coverage.py` (G0), `metrics.py`, `stats.py`, `gates.py`, `orchestrator.py`, `layer_a/b/c.py`, `planner.py` | pooling, judging, G0 certification, scoring, gates - implemented and unit-tested on synthetic data; **not run on real data** |
| Models | `model_specs.py`, `model_pins.py`, `model_artifacts.py`, `encoders.py` | model registry, pinned revisions, checksum manifests, offline loading |
| Isolation | `network.py`, `preflight.py`, `constants.py` | network off inside every evaluation command; production files never written |

## 2. Evaluation lifecycle and data flow

```
dataset vN (write-once, hashed) --review-export--> packet (manifest bound to vN's SHA-256)
   --> reviewer copies (blind) --review-merge--> merged packet --review-import--> vN+1 (sealed, lineage -> vN)
   --> ledger claim (exclusive hard link: one successor per version) --> ... --> status changes (coordinator)
   --> dataset-readiness (read-only) --> [later stages] pooling -> judging -> G0 certificate -> metrics -> gates
```
Nothing is edited in place. Every step writes a new file or folder; a failed step writes nothing that becomes
authoritative.

## 3. Security and trust boundaries
- **Production isolation.** The harness never imports production AI code at module level and never writes inside
  `ai/`. The test session fails if production corpus, index, ingest state, manifest or chatbot prompts change
  (`conftest.py`). Shown by `test_isolation.py::test_no_file_writes_outside_the_writer_module` and
  `test_isolation.py::test_imports_are_stdlib_pydantic_or_harness`.
- **Network.** Evaluation commands block DNS and non-loopback sockets and set the Hugging Face offline variables:
  `test_network.py::test_remote_connections_are_blocked_before_connecting`,
  `test_network.py::test_remote_name_resolution_is_blocked`.
- **Packets** are tamper-EVIDENT, not tamper-proof: digests are unkeyed SHA-256, so an insider who has the code
  could forge a consistent packet (keyed MAC: HUMAN DECISION, carried over from Stage 8.3).
- **Reviewer identity** is pseudonymous; the alias-to-person roster is outside the repository. Independence is
  enforced per alias; the software cannot detect one person using several unrelated aliases. Alias-to-person
  verification is the coordinator's and the deputy's responsibility through the private roster (HUMAN process);
  alias uniqueness across real people is NOT technically guaranteed.
- **Coordinator.** Identified by the software as anyone who changed a topic's status; such an alias is refused as a
  reviewer (import and G2), and a reviewer is refused as a status changer. Before a coordinator's first status change
  the software does not know the alias (roster duty).
- **Displayed vs evaluated text.** Since Stage 8.4, reviewer-entered query text containing invisible direction or
  control characters is refused, so the text an approver sees is the text that is evaluated (section 6, D2).

## 4. Dataset provenance and lineage
v0 (AI drafts, 22 topics x EN / AR / MIX = 66 queries) -> v1 (v0 plus structured review flags on P06, P09, N03, N04;
`test_review_workflow.py::test_v1_is_v0_plus_structured_flags_only`). Every later version must extend the lineage by
exactly one entry naming its parent's SHA-256. Topics, gold candidates, splits and negative classes are frozen; review
records and gold decisions are append-only; an AI draft is preserved verbatim when validated
(`provenance_violations`, exercised by every import test). Stage 8.4.1 added one optional field to review records,
`role` (`validator` | `approver`), set by the importer from the packet kind; v0 and v1 contain no review records, so
their bytes and SHA-256 values are unchanged.

## 5. Reviewer governance
Defined in `review/REVIEWER_INSTRUCTIONS.md` (version 4, EN + AR; Arabic proofreading PENDING) and in the
onboarding plan `governance/STAGE-8.4-reviewer-onboarding-v1.md`: qualifications, pseudonyms and privacy, the
per-topic independence matrix (with the cases code cannot enforce), assignment for the P18 pilot, coordinator and
deputy duties, NTFS workspace setup, recovery and escalation, and a native-Arabic proofreading checklist.

## 6. Audit findings by subsystem

| # | Subsystem | Implementation | Test evidence | Status | Residual risk / limits |
|---|---|---|---|---|---|
| 6.1 | Dataset schema and lineage | strict pydantic schema; lineage append-only; frozen topic fields | `test_dataset.py::test_duplicate_json_keys_rejected`, `test_review_workflow.py::test_v1_is_v0_plus_structured_flags_only`, `test_review_ops.py::test_lineage_mismatch_is_reported_even_with_a_valid_seal` | VERIFIED | - |
| 6.2 | Review export / import | manifest bound to parent SHA-256; row digests; all-or-nothing | `test_review_workflow.py::test_tampered_packets_are_refused`, `test_review_workflow.py::test_a_packet_cannot_be_applied_to_another_dataset_version`, `test_review_ops.py::test_missing_or_corrupted_manifests_are_refused` | VERIFIED (tamper-evident) | unkeyed digests (HUMAN DECISION); CSV rows carry no dataset hash (packet format v2 deferred) |
| 6.3 | Spreadsheet saves (encoding, separator) | refused before anything is written; now with a corrective message | `test_review_input_hygiene.py::test_an_ansi_windows_1256_save_is_refused_with_guidance`, `test_review_input_hygiene.py::test_a_semicolon_separated_save_is_refused_with_guidance` | DEFECTIVE -> fixed (D3) | real Excel / LibreOffice behaviour NOT VERIFIED (simulated saves only) |
| 6.4 | Arabic / RTL text, Unicode | Arabic-Indic digits and Arabic text preserved exactly; invisible marks refused | `test_review_input_hygiene.py::test_arabic_text_with_arabic_indic_digits_survives_exactly`, `test_review_input_hygiene.py::test_invisible_direction_and_control_characters_are_refused` | DEFECTIVE -> fixed (D2) | Arabic instructions not proofread by a native speaker (HUMAN DECISION) |
| 6.5 | Long text, unusual whitespace | schema limit 4000 characters; whitespace-only text refused; surrounding whitespace trimmed | `test_review_input_hygiene.py::test_text_over_the_schema_limit_is_refused`, `test_review_input_hygiene.py::test_whitespace_only_text_is_refused` | VERIFIED | internal no-break spaces are kept as typed |
| 6.6 | Blind-copy merge | a row filled in two copies is a conflict; copies named by position only | `test_review_ops.py::test_parallel_copies_merge_and_import`, `test_review_ops.py::test_merge_refuses_conflicting_or_tampered_copies` | VERIFIED | whether reviewers really worked blind is a process matter (HUMAN) |
| 6.7 | Atomic successor claim | claim written in full, then exclusive hard link | `test_review_concurrency.py::test_two_processes_importing_against_one_parent_never_fork` (Stage 8.3.1: 750 cross-process races, 0 forks) | VERIFIED (Windows, local NTFS) | Linux BLOCKED; network / synced folders NOT VERIFIED |
| 6.8 | Hard-link publication | `artifacts.link_new` (`os.link`, never replaces) | `test_artifacts.py::test_link_new_publishes_a_complete_file_and_never_replaces_a_name`; unsupported volume: `test_review_failure_modes.py::test_a_write_failure_at_any_step_never_advances_the_workspace` | VERIFIED (NTFS) / PARTIAL (no-hard-link volumes simulated, not run on FAT / exFAT) | a workspace on a volume without hard links can never advance (fails safely) |
| 6.9 | Orphan / incomplete recovery | attempts stay visible; retry with a new version id | `test_review_concurrency.py::test_a_process_terminated_during_import_leaves_a_recoverable_workspace`, `test_review_failure_modes.py::test_a_write_failure_at_any_step_never_advances_the_workspace`, `test_review_ops.py::test_interrupted_import_before_the_seal_is_incomplete_and_recoverable` | VERIFIED | partial claim records in `ledger/claims/` are not listed by `review-workspace-status` (the version is) |
| 6.10 | G0 integrity binding | runs and pools bind the dataset version; gold decisions dated after the pool are refused | `test_review_workflow.py::test_g0_inputs_bind_the_imported_version`, `test_coverage.py::test_stale_dataset_fails`, `test_coverage.py::test_certificate_cannot_be_forged` | VERIFIED (synthetic runs) | G0 has never run on real retrieval output |
| 6.11 | Gold candidates and negatives | gold decisions append-only; reclassification deferred, never applied; ambiguous negatives excluded until adjudicated | `test_review_ops.py::test_duplicate_gold_decisions_are_refused_but_a_new_decision_supersedes`, `test_review_ops.py::test_deferred_negative_decisions_stay_visible_and_unapplied` | VERIFIED | deferred decisions are not shown by `dataset-readiness` (only by workspace status) |
| 6.12 | Reviewer independence | one role per person per topic (validator / approver / gold reviewer), any language and decision; no coordinator review; roles from the stored `role` and history; one function (`rules.role_conflicts`) used at import and in G2; imports (8.4.2) and status changes (8.4.3) fail closed on a parent that already has a conflict or unverifiable history | import: `test_review_independence.py::test_an_approver_cannot_later_validate_or_decide_gold_for_the_same_topic`, `test_review_independence.py::test_the_coordinator_never_reviews_and_a_reviewer_never_coordinates`; G2: `test_g2_independence.py::test_conflicting_roles_across_languages_of_one_topic_are_ineligible`, `test_g2_independence.py::test_tampered_or_inconsistent_review_history_is_ineligible` | DEFECTIVE -> fixed (D1, D4-D7); VERIFIED per alias | one person with several aliases is not detectable (roster); the coordinator is known only after a status change; deferred reclassification requests are not in the dataset (import check only) |
| 6.13 | Pseudonym and privacy controls | alias format; free-text screen; values never echoed | `test_review_ops.py::test_direct_identifiers_are_refused_and_never_echoed` | VERIFIED (patterns) / NOT VERIFIED (bare names, alias-to-person uniqueness) | alias uniqueness across people depends on the private roster; `TST-` test aliases are accepted in a non-synthetic dataset: a dry-run version copied out of its temp folder would look real (HUMAN DECISION: reserve the prefix) |
| 6.14 | Model registry and artifact hashes | pinned pilot revisions; nothing final-approved; every file checksummed | `test_model_artifacts.py::test_verified_artifact_cannot_be_forged`, `test_model_pins.py::test_pilot_pins_are_recorded_and_nothing_is_final_approved`; opt-in real cache: `test_real_artifacts.py::test_every_file_verifies_offline_and_manifest_matches_the_pin` | VERIFIED (local cache, section 10) | final model revisions: HUMAN DECISION (none approved) |
| 6.15 | Offline evaluation | network guard in every command | `test_network.py::test_remote_connections_are_blocked_before_connecting` | VERIFIED | - |
| 6.16 | Write-once artifacts | exclusive create / link; never inside `ai/` | `test_artifacts.py::test_never_overwrites`, `test_review_workflow.py::test_import_outputs_are_write_once_and_never_inside_ai` | VERIFIED | - |
| 6.17 | CLI, errors, documentation | every documented command exists; errors exit 2 with a reason; no stack traces for expected failures | `test_reviewer_instructions.py::test_sections_mirror_each_other`, `test_pilot_dry_run.py::test_pilot_dry_run_end_to_end` (23 real CLI processes) | VERIFIED / PARTIAL | the generated packet README says "right-hand columns" (wrong in RTL sheets; deferred, Stage 8.3) |
| 6.18 | Concurrency | independent processes race the claim | `test_review_concurrency.py::test_two_processes_importing_against_one_parent_never_fork` | VERIFIED (Windows / NTFS) | - |
| 6.19 | Linux / POSIX | - | - | BLOCKED (no WSL, Docker or CI on this machine) | - |

## 7. Defects found in Stages 8.4 / 8.4.1 and their fixes

| Id | Defect | Effect before the fix | Fix | Tests (fail on the previous code, pass now) |
|---|---|---|---|---|
| D1 | Independence was checked per query only | the EN validator could approve the topic's AR / MIX query; a validator could decide the topic's gold page or negative; a gold reviewer or approver could later validate the topic | per-topic check at import (8.4), replaced in 8.4.1 by the shared `rules.role_conflicts` | 9 of 10 tests in `test_review_independence.py` fail with the import check removed; the tenth is the allowed overlap |
| D2 | Invisible direction / control characters accepted in reviewer-entered query text | e.g. U+202E (right-to-left override) reorders what the approver sees while the stored text differs | refused at import with the code points listed | 4 cases of `test_review_input_hygiene.py::test_invisible_direction_and_control_characters_are_refused` |
| D3 | Spreadsheet-save errors were misleading | ANSI save: raw `UnicodeDecodeError`; `;` separator: "header changed (tampered packet)" | explicit "save as CSV UTF-8" messages (import and merge) | 2 tests in `test_review_input_hygiene.py` |
| D4 | Roles were inferred from outcomes (8.4.1) | an approver who only decided `revise` / `reject`, and a validator who rejected the draft, were not recognised, so they could take a second role; approver + gold reviewer was allowed | `ReviewRecord.role` stored from the packet assignment; roles derived from the whole history; approver / gold reviewer now exclusive | `test_review_independence.py::test_an_approver_cannot_later_validate_or_decide_gold_for_the_same_topic` (approve / revise / reject), `test_review_independence.py::test_a_validator_who_rejected_the_draft_is_still_the_topics_validator`, `test_review_independence.py::test_a_gold_reviewer_cannot_later_validate_or_approve_the_same_topic` |
| D5 | Gate G2 did not check independence (8.4.1) | a dataset edited outside the workflow could be final-gate eligible with conflicting roles | `rules.approval_problems` (G2) includes `role_conflicts` and history-consistency checks; `final_gate_topics`, readiness and `validate-dataset` pass the dataset's coordinators; a stored `approved` status with a conflict is refused on load | 10 of 12 tests in `test_g2_independence.py` fail with the G2 step removed; the other 2 are the eligible baseline and unchanged requirements |
| D6 | Coordinator independence unchecked (8.4.1) | a status changer could review, and a reviewer could change statuses | status change refused for any reviewer; a coordinator alias refused as reviewer at import and in G2 | `test_review_independence.py::test_the_coordinator_never_reviews_and_a_reviewer_never_coordinates`, `test_g2_independence.py::test_coordinator_participation_is_ineligible` |
| D7 | Imports and status changes checked only NEW conflicts (8.4.2 / 8.4.3) | a parent already carrying a conflict or unverifiable history (only possible through an edit outside the workflow) still accepted unrelated imports (fixed in 8.4.2) and status changes (fixed in 8.4.3), extending a compromised history | `review_workflow.parent_integrity_problems` checks the whole parent history with the G2 rules before the packet is read (also in `review_ops.import_into_workspace`) and first thing in `apply_status_change`; read-only status, readiness and validation stay available; the message names topics and categories only, never an alias | `test_parent_integrity.py::test_an_existing_conflict_in_the_parent_refuses_every_import`, `test_parent_integrity.py::test_a_conflicted_or_unverifiable_parent_cannot_receive_a_status_change` (5 categories each, byte-identical dataset, ledger, claims and history), `test_parent_integrity.py::test_the_refusal_comes_before_the_packet_is_read`, `test_parent_integrity.py::test_a_clean_parent_still_accepts_a_valid_import`, `test_parent_integrity.py::test_a_clean_parent_still_accepts_a_valid_status_change`, `test_parent_integrity.py::test_read_only_inspection_stays_available_on_a_conflicted_parent`; 12 of 15 fail with the checks removed (5 of 15 with only the status-change check removed) |

Impact: no real data was affected, because no real review has ever been imported. Before the fixes, D1 and D2 would
have let a policy-violating or visually misleading decision be recorded in a new (append-only) dataset version, and
D4-D7 would have let some role conflicts reach a version or the final gate; D3 only gave misleading messages and wrote
nothing. Stage 8.3.1 (commit `8307251`) fixed an earlier defect: a process
killed mid-claim left a truncated successor record that blocked the workspace.

## 8. Controlled-pilot dry run (synthetic, temporary, not a human evaluation)
`test_pilot_dry_run.py::test_pilot_dry_run_end_to_end` drives topic P18 through 23 separate CLI processes in a
pytest temporary directory with test-only aliases TST-41 to TST-47:
integrity (`verify-corpus`, `validate-dataset`) -> workspace init -> two validation exports -> three blind copies
(EN validation; AI-assisted AR validation with an edited text plus MIX; gold decision) -> refused conflicting merge
-> blind merge (rows attributed to copy positions only) -> refused independence violation (validator deciding the
gold page; head stays BASE) -> import V-001 -> refused replay ("already consumed") -> refused stale packet -> approval
export (exactly the 5 P18 slots) -> refused independence violation (EN validator approving AR) -> merge of two
approver copies -> import V-002 -> refused `approved` on P01 -> refused status change by a reviewer (coordinator
independence) -> status `in_review` (V-003), `approved` (V-004) ->
G0 binding (a run on v1 is stale; P18's page is APPROVED) -> `dataset-readiness` (21 topics still missing decisions,
0 final-gate eligible because P18 is in the pilot split) -> history BASE..V-004 with no orphan, incomplete or
integrity problem, each import record chaining parent to child, merge records kept. The committed dataset's SHA-256
is checked unchanged. Every failure left the head where it was.

## 9. Deployment and environment requirements
Windows with a local fixed NTFS drive (onboarding plan section 7); Python 3.13; the project `.venv` (full `ai/`
suite) or the evaluation venv `D:\imedora\venvs\xling-eval` (harness, real-model checks; it lacks
`pydantic_settings`, so `test_search_contract.py` is skipped there); the verified model cache
`D:\imedora-model-cache` for real-model work; no network needed for any evaluation command.

## 10. Test strategy and evidence
Strategy: unit and property tests per module; fault injection (`monkeypatch`) for write failures; real process
termination and cross-process races (Windows); end-to-end CLI dry run; mutation checks for every new defect test
(the test is run against the previous code and must fail). Only meaningful behaviour is asserted: refusal reason,
data preservation (byte snapshots before / after), visibility of failed attempts and recovery.
Results on 2026-11-21 with the final code (base `8307251` plus every Stage 8.4 - 8.4.3 change); document edits do
not change the test count, and the final verification run is reported with the Stage 8.4.3 commit request:
- `IMEDORA_XLING_REAL_MODELS=1 D:\imedora\venvs\xling-eval\Scripts\python.exe -m pytest ai/evaluation/xling/tests
  -q -rs`: **823 passed, 2 skipped, 0 failed** (skips: `test_search_contract.py` needs `pydantic_settings`; the
  `test_model_artifacts.py` symlink case). The opt-in real-model checks ran against the local cache, offline:
  `test_real_artifacts.py::test_every_file_verifies_offline_and_manifest_matches_the_pin` passed.
- `.venv\Scripts\python.exe -m pytest ai -q -rs`: **2205 passed, 12 skipped, 0 failed** (opt-in real-model and
  paid-provider tests, `scipy` not installed, symlinks not permitted).
- An earlier Stage 8.4.1 run of the xling suite reported **1 failed, 807 passed, 2 skipped**. Its output was filtered
  and pytest's cache was disabled, so the failing test and traceback were never recorded and cannot be recovered.
  Hypothesis, strongly supported but NOT confirmed: the document check read this report while it still cited three
  test names renamed in Stage 8.4.1. Evidence: the pre-edit report, rebuilt by reversing the recorded edits, fails
  exactly one test (`test_every_cited_test_exists_and_is_unambiguous` in `test_stage84_documents.py`); the report was
  edited a few seconds after the document check's estimated start (measured at 70-72% of identical runs). The next
  run passed with 0 failures, and no failure has occurred since.
- Tests added in Stages 8.4 - 8.4.3: 10 import-time independence, 12 G2 independence, 15 parent integrity, 9 input
  hygiene, 6 write-failure, 1 end-to-end dry run, 7 document checks (60). Mutation checks (each run against the code
  with the check removed): 9 of 10 import-time independence, 10 of 12 G2, 12 of 15 parent-integrity and 6 of 9
  hygiene tests fail; the others assert allowed behaviour (role overlap across topics, the eligible baseline, a clean
  parent, read-only inspection, unchanged requirements, already-correct text handling).
- Known flaky test, reported rather than hidden: `ai/tests/test_http_service.py`, test
  `test_paused_writing_is_aborted_and_resumed_writing_is_not` (outside this harness), failed once under heavy parallel
  load in the Stage 8.3.1 session and passed on its own; it did not fail in these runs.

## 11. Complete versus pending
Complete (software, evidence above): versioned dataset and lineage; review packets; blind merge; crash-safe linear
workspace with atomic claims; per-topic reviewer and coordinator independence at import and in G2, with imports
and status changes failing closed on a conflicted or unverifiable parent; input hygiene; offline, write-once
execution; model pins and artifact verification; dry run of the whole review lifecycle.
Stage 8.4 - 8.4.3 working-tree changes: `review_workflow.py` (D1-D7), `review_ops.py` (parent check before the
packet is read), `schemas.py` (`ReviewRole`, optional
`ReviewRecord.role`), `rules.py` (role derivation and conflicts in G2), `eligibility.py`, `readiness.py`, `__main__.py`
(dataset coordinators passed to G2), `review/REVIEWER_INSTRUCTIONS.md` (version 4), `README.md` (Stage 8.3 / 8.4
section), `tests/conftest.py` (the synthetic approved topic's status is now set by a coordinator, not its gold
reviewer), `tests/test_reviewer_instructions.py` (two markers), new tests `test_review_independence.py`,
`test_g2_independence.py`, `test_parent_integrity.py`, `test_review_input_hygiene.py`, `test_review_failure_modes.py`,
`test_pilot_dry_run.py`, `test_stage84_documents.py`, and the two Stage 8.4 governance documents.
Pending (people): recruitment (at least 3, recommended 5-6 native-Arabic biomedical reviewers plus a coordinator and
deputy); roster; native proofreading of the Arabic instructions; the P18 pilot itself; the remaining 21 topics; all
gold, negative and approval decisions.
Pending (decisions): keyed packet MAC; reserving the `TST-` prefix; recording the coordinator alias before the first
status change (e.g. in the workspace); final model revisions; final split sizing; packet format v2.
Pending (environment): Linux validation; real spreadsheet usability test.

## 12. Readiness verdicts

| | Area | Verdict |
|---|---|---|
| A | Code correctness | **Ready for the pilot, with limits stated.** Seven defects found and fixed in Stages 8.4 - 8.4.3; the review and workspace code paths are covered by refusal, preservation and recovery tests. Code correctness is shown for the tested behaviours on Windows / NTFS only. |
| B | Evaluation infrastructure reliability | **Reliable on Windows / local NTFS (VERIFIED); BLOCKED on Linux; NOT VERIFIED on network or synced folders.** Concurrency, termination, write failure and replay never advanced or forked a workspace in any test. |
| C | Human-review operational readiness | **Not ready to start.** The software and the onboarding plan are ready for a one-topic pilot (P18), but no reviewer is recruited, the roster does not exist and the Arabic instructions are not proofread. These are HUMAN DECISION items. |
| D | Real retrieval evaluation readiness | **Not ready.** No human judgments, approvals, gold decisions or adjudications exist; no model revision is final-approved; G0 has never run on real output. |
| E | Production AI integration readiness | **Not applicable / not ready.** The harness is deliberately isolated from production; no integration was designed or tested in this stage. |
| F | Graduation-project demonstration readiness | **Ready to demonstrate the infrastructure**: the dry run, tamper refusal, independence refusal, crash recovery and readiness report can be shown live on synthetic data, labelled as such. It cannot demonstrate retrieval quality or a human evaluation. |

## 13. Next recommended stage
Stage 8.5 - human pilot of P18 only: the owner settles the HUMAN DECISION items needed for one topic (roster
location, deputy, retention); a native speaker proofreads the Arabic instructions; the
coordinator recruits at least 4 reviewers (5 recommended) and runs one validation round and one approval round on P18
per the onboarding plan; then a written retrospective before scaling to the remaining 21 topics.
