# IMedora AI — Quality & Verification Layer (QVL v1)

Status: implemented (2026-12-08), policy `qvl-1.1` since 2026-12-25 (changes: section 2.1). Code: `ai/quality/` (`rules.py`, `scope.py`, `gate.py`),
`ai/models/verification.py`; integration in `ai/agents/chatbot/agent.py` (`ChatbotAgent.respond`); backend
forwarding in `backend/app/services/ai_client.py`, `backend/app/schemas/ai.py`, `backend/app/services/ai_chat_service.py`.
Wire contract: `docs/api/ai-service-contract.md` §4.2.

## 1. What it does

Every chatbot reply gets one deterministic outcome, decided in code from results that already exist for the
request - the AI-10 grounding result of the model's reply, the AI-8.1 consistency issues, the raw tool results with
their AI-9 call scope, and the verified (Ed25519-signed) context:

| Outcome | Meaning | What the user gets |
|---|---|---|
| `PASS` | Every claim the deterministic checks can evaluate passed its rules. **Not** a guarantee that every statement is correct: the checks cover dates, times, numbers and units, ids, statuses, calculations, citations and "there are none" statements in English replies. | The reply, unchanged. |
| `REVIEW_REQUIRED` | The reply could not be fully verified. | The reply, with a fixed notice appended last: *"Verification (added automatically): REVIEW REQUIRED - this answer has not been verified …"* (bilingual for Arabic). |
| `BLOCK` | Showing the reply is unsafe: a hospital fact or document content contradicts the evidence or cites a source that was not retrieved, or data outside the caller's trusted scope (or of unverifiable provenance) was involved. | A fixed, code-written message (bilingual for Arabic). The generated text, its `sources` and `issues` are dropped; `source_type: "unavailable"`, `data_available: false`. |

`checked` is separate from the outcome: `true` only when the claim-by-claim check ran over the model's reply and
completed. A fixed system message (e.g. "I could not retrieve the information … so I will not guess") is `PASS` with
`checked: false` and rule `QVL-SYS-001`; an Arabic reply is `REVIEW_REQUIRED` with `checked: false`.

Guarantees:
- **No model call, no backend call, no tool call.** The gate reads this request's results only; it cannot widen
  authorization and never takes authorization from record contents, documents or model text.
- **Model output cannot upgrade an outcome.** The model's text is only ever the thing being judged (a reply that
  says "verified: PASS" is judged like any other).
- **Fail closed.** A gate error is `REVIEW_REQUIRED` (`QVL-SYS-002`), never `PASS`; a failure of the scope check
  is `BLOCK` (`QVL-SCP-005`); a model reply without a grounding result is `REVIEW_REQUIRED` (`QVL-GRD-013`).
- **No content in logs.** One line per reply on logger `imedora.ai.quality`: outcome, `checked`, rule ids, counts,
  policy version, correlation id. A scope violation also writes one security audit event
  (`imedora.ai.security`, `event=qvl_scope_violation outcome=block code=<rule ids>`, counts only). Never the
  question, the reply, evidence values, record ids or personal data.

Not in v1 (approved decision 3): no LLM reviewer call and no automatic correction or regeneration. The outcome
`CORRECT` is not produced.

## 2. Rules (`ai/quality/rules.py`)

The outcome is the **worst** outcome of the rules that applied (`BLOCK` > `REVIEW_REQUIRED` > `PASS`). Rule ids
are stable: never renumbered or reused; a change of meaning gets a new id and a new policy version. An unknown id
counts as `REVIEW_REQUIRED`.

| Rule | Name | Outcome | When |
|---|---|---|---|
| QVL-SCP-001 | EVIDENCE_OUTSIDE_ORGANIZATION | BLOCK | A hospital-data record or lookup belongs to another organization. |
| QVL-SCP-002 | EVIDENCE_OUTSIDE_HOSPITAL_SCOPE | BLOCK | A record or lookup names a hospital outside the hospitals the call was authorized for (or the call scope is outside the signed context; a single-hospital tool spans several). |
| QVL-SCP-003 | SCOPE_PROVENANCE_MISSING | BLOCK | A hospital record has no / a malformed hospital or organization, or its lookup has no valid trusted scope. |
| QVL-SCP-004 | UNCLASSIFIED_EVIDENCE_SOURCE | BLOCK | Data from a tool with no AI-9 policy. |
| QVL-SCP-005 | SCOPE_CHECK_FAILED | BLOCK | No verified context, or the scope check failed internally. |
| QVL-GRD-000 | NO_CHECKABLE_CLAIMS | PASS (info) | The reply states nothing the checks can evaluate. |
| QVL-GRD-001 | RECORD_OR_DOCUMENT_CLAIM_CONTRADICTED | BLOCK | A record or document claim is CONTRADICTED, or the reply contradicts itself about a record. |
| QVL-GRD-002 | SOURCE_FABRICATED | BLOCK | A record or document claim cites a source that was not retrieved (FABRICATED_SOURCE). |
| QVL-GRD-003 | CLAIM_MISATTRIBUTED | REVIEW_REQUIRED | The value exists but belongs to another record, field or document (decision 1: review, not block). |
| QVL-GRD-004 | CLAIM_CONFLICTING | REVIEW_REQUIRED | Sources disagree and the reply does not report it. |
| QVL-GRD-005 | CLAIM_AMBIGUOUS | REVIEW_REQUIRED | The value or its subject can be read more than one way. |
| QVL-GRD-006 | CLAIM_UNVERIFIABLE | REVIEW_REQUIRED | The subject of a claim cannot be established. |
| QVL-GRD-007 | CLAIM_UNSUPPORTED | REVIEW_REQUIRED | A record/document claim has no evidence. |
| QVL-GRD-008 | CLAIM_FROM_CONVERSATION_ONLY | REVIEW_REQUIRED | A record fact comes only from the conversation. |
| QVL-GRD-009 | GENERAL_CLAIM_CONTRADICTED | REVIEW_REQUIRED | A general (non-record) statement is contradicted or cites something not retrieved. |
| QVL-GRD-010 | REPLY_NOT_CHECKED_LANGUAGE | REVIEW_REQUIRED | Arabic or mixed reply (decision 2: never PASS, never "verified"). |
| QVL-GRD-011 | GROUNDING_INCOMPLETE | REVIEW_REQUIRED | The grounding check did not complete. |
| QVL-GRD-012 | EVIDENCE_PARTLY_UNREADABLE | REVIEW_REQUIRED | Malformed or incomplete evidence was skipped by the check. |
| QVL-GRD-013 | GROUNDING_RESULT_MISSING | REVIEW_REQUIRED | A model reply without a grounding result. |
| QVL-DAT-001 | RECORDS_CONFLICT | REVIEW_REQUIRED | The records returned disagree (a DATA_CONFLICT issue), even when the reply reports it. |
| QVL-OUT-001 | REPLY_INCOMPLETE | REVIEW_REQUIRED | The reply was cut off at the model's output limit. |
| QVL-SYS-001 | FIXED_SYSTEM_MESSAGE | PASS (info) | A fixed message written in code; `checked: false`. |
| QVL-SYS-002 | GATE_ERROR | REVIEW_REQUIRED | The gate failed internally. |
| QVL-SYS-003 | VERIFICATION_MISSING | REVIEW_REQUIRED | Applied by the backend: the AI reply has no or an unreadable verification. |

Mapping from grounding (`ai/quality/gate.py`): `CONTRADICTED` and `FABRICATED_SOURCE` count whether or not the
grounder flagged them for its note (stricter only); every other status counts only when the grounder flagged it
(`ai/grounding/verification.py` `_flag`) - e.g. a general statement with no lookup, or a conflict the reply reports,
is not a finding. `SUPPORTED`, `GENERAL_KNOWLEDGE` and subject identification never trigger a rule.

**The approved `qvl-1.1` catalogue has exactly 26 rules** (24 approved 2026-12-08 as `qvl-1.0`, two added 2026-12-25), pinned by
`ai/tests/test_qvl_rules.py`. Two rules from the first draft are deliberately **not** part of it (never released,
referenced nowhere; per the rule above, the ids are not reused):

- **`QVL-DAT-002` VALUE_UNCONFIRMED** - a cached device value not confirmed by its source record. A separate rule would
  duplicate the claim check: a value the reply states is checked claim by claim against the records actually read,
  and one that is not backed by them is flagged `UNVERIFIABLE` (`QVL-GRD-006`) or `UNSUPPORTED` (`QVL-GRD-007`); one
  that disagrees with them is `QVL-GRD-001` (records/documents, `BLOCK`) or `QVL-GRD-009` (general, `REVIEW_REQUIRED`).
- **`QVL-DAT-003` LOOKUP_FAILED** - some lookups failed. A claim that depends on a failed or missing lookup is already
  flagged by the grounder (reason `LOOKUP_FAILED` / `NOT_LOOKED_UP`) as `UNSUPPORTED` (`QVL-GRD-007`), or, for a cited
  source that could not be read, `FABRICATED_SOURCE` (`QVL-GRD-002`, `BLOCK` for records/documents); unreadable
  evidence is `QVL-GRD-012`. A **complete** lookup failure produces no answer at all: the chatbot returns `DENIED`,
  `SERVICE_UNAVAILABLE` or `TOOL_ERROR`, which the AI service sends as HTTP 401/403/503/502, never 200. The backend
  never forwards such a body as an answer (5xx → `503 ai_unavailable`, 401 → `502 ai_bad_response`, 403 → its own
  fixed out-of-scope text, `QVL-SYS-001`): the client gets an error body with nothing to verify, exempt per §4. A rule
  for it could never apply to a `200` answer.

### 2.1 Policy `qvl-1.1` (2026-12-25)

Why: a lookup with a filter that matched nothing (`department = "all"`, a misspelled department, `part_name =
"batteries"`) was answered "there are no devices" / "stock is 0", and `qvl-1.0` let it `PASS`.

No rule id was renumbered, reused or relaxed. Two rules were added, both `REVIEW_REQUIRED`:

| Rule | Name | Fires when |
|---|---|---|
| QVL-GRD-014 | EMPTY_LOOKUP_PROVES_NOTHING | Every hospital-data lookup returned no record and the reply makes no "there are none" statement that a lookup proves. |
| QVL-GRD-015 | RECORD_ANSWER_NOT_CHECKED | Hospital data was looked up, but the reply states nothing the checks can evaluate. `QVL-GRD-000` (PASS) is now only for replies made without a hospital-data lookup. |

What a tool result shows (`result_scope` in the result, `ai/tools/base.py`):

| Result | Meaning | "There are none" is supported |
|---|---|---|
| `complete` | Every record of that kind the user may see | Yes |
| `filtered` | Only what matched `filters_applied` | Only when the same clause states every filter, un-negated and without alternatives ("No devices are under maintenance"). Never for a filter by name (department, category, location, part) that matched nothing |
| `incomplete` | A text search, a cut list, or archived devices (never listed by the backend) | Never |
| failed call (`error_code`) | Data unavailable | Never |

Checks corrected at the same time, because they flagged true answers: a digit inside a recorded name ("Demo Bedside
Monitor 2") is not a quantity; the user's own hospital id is recognised; high/critical-risk device lists count as
device lookups; a status that is part of a "there are none" statement is decided by that check.

Residual limit: only wordings the extractor recognises are judged. An unrecognised one is `REVIEW_REQUIRED` when
nothing else was checked, but can go unnoticed next to other, supported statements.

## 3. Evidence scope and provenance (`ai/quality/scope.py`)

Defense in depth over AI-9 (the ToolSession and ScopedDataProvider already filter records). The check re-reads the
**raw** tool results - what the model was shown - against the signed context. Evidence is classified from the
tool's AI-9 policy (`ai/security/tool_policies.py`), never from its data:

- **Hospital data** - every tool whose policy is not `reference` (device, maintenance, ticket, risk, QA, inventory,
  analytics). The call scope must be a mapping with the context's `organization_id`, a level `HOSPITAL` /
  `MULTI_HOSPITAL` and a non-empty list of hospital ids, all authorized by the signed context (exactly one for a
  single-hospital tool). Every returned record (`item` / `items`) must carry its **own** non-empty `hospital_id`
  inside that scope. A hospital is never inferred from the call scope here (the grounder's evidence index may infer
  it to match claims; that inference is not treated as provenance). A record's `organization_id`, when present,
  must be the context's; when absent the organization is established by the authorized hospital (the signed
  context authorizes only hospitals of its own organization; backend records for maintenance, tickets, risk and QA
  do not repeat the organization). Every other `hospital_id` / `organization_id` value anywhere in the result
  (filters, nested objects) must be in scope.
- **Reference material** - general device knowledge and indexed documents (`reference` policy, organization level):
  explicitly not hospital data. Its scope must be the caller's organization with no hospitals, and it must carry no
  hospital-tagged values.
- **Unknown** - a tool without a policy: `QVL-SCP-004`.

Failed results and results without data are not evidence. Any violation is `BLOCK` plus one security audit event.

## 4. Integration

- **AI** - `ChatbotAgent.respond()` calls `verify_reply()` once, after grounding and the existing notes, on both
  paths: the model's answer (`system_message=False`) and the fixed retrieval-failed message (`system_message=True`).
  The result is `ChatResponse.verification` (optional, additive; `ai/models/verification.py`), forwarded unchanged by
  the orchestrator's `public_dict()`. The `chatbot …` log line gains `verification=<OUTCOME>`.
- **Backend** - `AiServiceClient` reads `response.verification` on its own (`ai_client.py` `_verification`,
  `_answer`): a valid one is forwarded and the text is left exactly as the AI wrote it (a `BLOCK` answer
  has already been replaced by the fixed text). None (an AI service older than QVL v1, or a
  200 with only `message`) or an unreadable one (unknown outcome, non-strict types, malformed rule ids) becomes
  `REVIEW_REQUIRED` / `QVL-SYS-003` - never `PASS` - and the answer is still delivered, marked by those fields.
- **One notice (2026-12-25)** - no layer writes a warning into the text any more. The response carries `verification`
  (with `reason_code`, the name of the deciding rule), `answer_type`, `references` and `details` (what the data, fact and
  document checks found). The web and mobile apps send `structured_notice: true` and show exactly one notice from these
  fields; for any other client the backend appends the same single notice to `text` (`ai_notice.py`). "Verified against
  IMedora records" needs all of: `hospital_records`, `PASS`, `checked: true`, not `NO_CHECKABLE_CLAIMS`, source not `mixed`.
  The rules, the outcomes and `BLOCK` are unchanged. Deploy the AI service and the backend together: an AI service older
  than this change still writes its notices into the text.
- **Backend's own answer** - The backend's own fixed 403 text is `PASS`, `checked: false`,
  `QVL-SYS-001`. `AiChatResponse.verification` is additive; the `AI chat …` log line gains `verification=<OUTCOME>`.
- **Errors are not answers.** Every failure outside a chatbot answer is an HTTP error, never a 200: admission and
  context failures (`ai/service/app.py` `_error`, `_denied`: 400/401/408/413/415/503), request validation
  (`ai/integration/handler.py`: 400/401), orchestrator refusals, timeouts and exceptions (`orchestrator.py`
  `_refuse`: 400/401/403/502/503) and chatbot failures, including the fixed "will not guess" message
  (`ChatbotAgent.run`: 401/403/400/502/503 - its `QVL-SYS-001` verification never reaches a client as a 200). The
  AI service answers 200 only for `SUCCESS`, `NOT_FOUND` and `DATA_CONFLICT` (`_STATUS_HTTP`), and the backend can
  reach only the chatbot (it never sends `agent`), whose 200 replies always carry a verification. The backend turns
  these errors into its own error bodies (`502 ai_bad_response`, `503 ai_unavailable`) - except a 403, which becomes
  its fixed out-of-scope answer (`PASS`, `checked: false`, `QVL-SYS-001`). Error bodies carry no answer and therefore
  no verification: they are exempt, and can never be read as a `PASS` answer.

## 5. Baseline (2026-12-08)

Outcome distribution of the grounding rules over every grounding result produced by the existing grounding
fixtures (387 results from `test_grounding*.py`, 7 files; scope and issue rules are not part of this baseline, the
fixtures being grounder-level). Reproduce with the opt-in plugin `ai/tests/qvl_baseline.py` (command in its
docstring).

| Outcome | Results | Share |
|---|---|---|
| PASS | 145 | 37.5% |
| REVIEW_REQUIRED | 119 | 30.7% |
| BLOCK | 123 | 31.8% |

Rules: GRD-001 = 109, GRD-007 = 51, GRD-006 = 33, GRD-005 = 17, GRD-002 = 14, GRD-010 = 13, GRD-003 = 9,
GRD-004 = 8, GRD-000 = 6, GRD-012 = 5, GRD-008 = 1, GRD-011 = 1.

The fixtures are adversarial by design (most were written to prove that a wrong claim is caught), so this is a
regression baseline for the policy, **not** an expected production rate. The production rate depends on the local
model and must be measured on real traffic (the per-reply log line has what is needed: outcome and rule ids).

## 6. Limits of v1

- English only: Arabic and mixed replies are never verified (`REVIEW_REQUIRED`, `checked: false`).
- `PASS` covers only what the grounding engine can extract; statements with no checkable atom pass as
  `QVL-GRD-000`. Known grounding limits (`ai/grounding/`) apply unchanged.
- A `BLOCK` withholds the whole reply; there is no partial redaction and no regeneration.
- Documents carry no organization/hospital metadata (AI-9 limitation of the index); they are treated as reference
  material, not hospital data.
- `QVL-DAT-001` asks for review whenever records disagree, even when the reply reports the conflict correctly.
- The mobile and web clients do not read `verification` yet; they show `text`, which always contains the notice or
  the fixed message when the outcome is not `PASS` (the AI's notice, or the backend's on its `QVL-SYS-003` fallback).
- The catalogue is pinned by `ai/tests/test_qvl_rules.py::test_the_complete_catalogue_is_pinned_to_its_policy_version`
  (26 rules: id, name, outcome, and `qvl-1.1`); the backend's constants (`qvl-1.1`, `QVL-SYS-001`, `QVL-SYS-003`, the
  notice wording) are pinned independently in `backend/tests/test_ai_verification_unit.py`.

## 7. Future contract: verification of reports and exports (not implemented)

IMedora has **no** report, PDF, print or export feature today (the only downloads are import templates; analytics
returns JSON aggregates; `ai/models/report.py` is unused). This section fixes the contract such a feature must meet;
it is not a design of the feature itself.

1. **One gate.** Any AI-generated text placed in a report, export or printout must go through `verify_reply()` (or
   its successor) with the same inputs: the grounding result of that text, the issues, the raw tool results behind
   it and the verified context of the user who asks for the report. No separate or weaker policy.
2. **Per section.** Each AI-generated section carries its own `VerificationSummary`; the document's outcome is the
   worst section outcome. Sections computed in code from records (tables, counts) are not AI text and are not gated,
   but their records pass the same scope rules (§3).
3. **BLOCK** - a blocked section is replaced by the fixed withheld text; a document with any scope rule
   (`QVL-SCP-*`) is not produced at all and writes the security audit event.
4. **REVIEW_REQUIRED** - the section is printed with the unverified notice next to it, and the document header
   states that it contains unverified content. Never printed as verified.
5. **Provenance in the output.** The document records the policy version, each section's outcome and rule ids, the
   generation time and the correlation id - never more than the summary (no evidence values beyond what the
   section itself shows).
6. **Scope at export time.** The export is produced under the requesting user's verified context at the time of
   export; a stored report is not re-shared to users outside that scope.
7. **Compatibility.** Report consumers treat a missing verification as `REVIEW_REQUIRED` (`QVL-SYS-003`), as the
   chat backend does.
