# Arabic Proofreading Agent (`arabic_proofreader`)

Status on 2026-11-28: **implemented and tested inside the existing multi-agent system** (ARCH-1). Implementation was
authorised by the project owner in the 2026-11-28 AI sprint instruction, which settles ARCH-1b. That decision is
recorded here; the governance record itself (`D:\imedora-governance\P18_GOVERNANCE_DECISION_RECORD_v2.md`, outside the
repository) was **not** edited. ARCH-1c (data-handling limits) is still open, so the agent sends text only to local
models by default (see "Data handling").

## What it is, and what it is not

| | AI Arabic Proofreading Agent | Qualified human Arabic proofreader |
|---|---|---|
| Who | `ai/agents/proofreading/` (code + optional local LLM) | A native-Arabic person with the qualification the owner approves (D3) |
| Does | Proposes findings: translation fidelity, terminology, clarity, language quality, RTL / formatting | Reviews every proposal, decides, records the result with the coordinator |
| Can it approve? | **No.** Every finding is `status: "proposed"`, `requires_human_review: true`; a report is always `approved: false` (enforced by the pydantic models) | Yes: this is the proofreading sign-off (D3b) |
| Can it edit? | **No.** It opens one fixed file in binary read mode and writes nothing | Corrections go into a new instructions version, by people |
| Medical content | Never: forbidden in its prompt, and its scope is reviewer instructions, not medical text | — |

The agent's output can never count as the human proofreading sign-off or grant itself governance authority.

## Scope

Input: `ai/evaluation/xling/review/REVIEWER_INSTRUCTIONS.md`, sections 1-10 (English) and A1-A10 (Arabic). The path is
fixed in `source.py`; no request, user text or model output can select another file. The document must parse into
exactly 1-10 / A1-A10, otherwise the agent answers `TOOL_ERROR` without details. The agent has **no tools**
(`permitted_tools` is empty): it cannot read hospital, tenant or dataset data.

The request text selects sections only (`"A3"`, `"A2-A5"`, `"A1, A7"`; none named = all ten; at most 500 characters).
It never reaches the language model. `device_id` is refused.

## How it works

1. **Automated checks** (`checks.py`, deterministic, always run, no model). They follow the native-Arabic proofreading
   checklist (`ai/evaluation/xling/governance/STAGE-8.4-reviewer-onboarding-v1.md` §10):

   | Prefix | Check | Category |
   |---|---|---|
   | `TOK` | technical tokens in backticks present in one version, missing in the other | translation_fidelity |
   | `NUM` | numbers in the English prose missing from the Arabic prose (Arabic-Indic digits understood) | translation_fidelity |
   | `LST` | different number of list items | translation_fidelity |
   | `EMP` | different number of bold passages | rtl_formatting |
   | `BIDI` | invisible direction / control characters (U+200E/F, U+202A-E, U+2066-9, U+061C ...) | rtl_formatting |
   | `PUNC` | Latin `, ; ?` directly after Arabic text (suggests `، ؛ ؟`) | language_quality |
   | `DIG` | Western and Arabic-Indic digits mixed in one section | language_quality |
   | `TERM` | an English role term with none of its approved Arabic renderings (validator المتحقق, approver الموافق / المراجع, gold reviewer المراجع الذهبي, gold page الصفحة الذهبية, coordinator المنسق) | terminology |

2. **Model review** (optional), one call per selected section with the English and Arabic text in untrusted fences
   (`ai/agents/untrusted.py`) and the rules in `ai/prompts/proofreading/system.md`. It is skipped, and the report says
   so per section, when:
   - the LLM is the unscripted mock (`skipped_mock_provider`): an empty answer would look like "no issues";
   - the LLM is not local and `PROOFREADING_ALLOW_REMOTE_LLM` is false (`skipped_remote_provider`);
   - an earlier call failed (`skipped_after_failure`): no retry storm, at most one failed call per run;
   - the time budget `PROOFREADING_TIME_BUDGET_SECONDS` (default 50, checked before each call) is used up
     (`skipped_time_budget`). 50 s + one 60 s LLM call stays under the 120 s default agent timeout. The request
     deadline still applies on top: the container runs with `AI_HTTP_AGENT_TIMEOUT_SECONDS=28` (compose), so there
     each model call is cut to the time left, and once a call fails for lack of time the remaining sections are
     `skipped_after_failure`. Set `PROOFREADING_TIME_BUDGET_SECONDS` below the agent timeout of the deployment, and with
     a slow model ask for fewer sections (a local 4B model on CPU took 7-11 s per section on 2026-11-29).
   A model answer that is not valid JSON after one repair attempt is `malformed`; the run still succeeds.

3. **Every model proposal is validated in code.** Refused, and counted by reason in `discarded_proposals` (never with
   its text): unknown category (`category_not_allowed`, e.g. anything medical), unknown confidence, incomplete, too
   long, a quote that is not verbatim in the Arabic section (`quote_not_in_section`), no change, invisible characters,
   a suggestion that drops a technical token, a suggestion that introduces a number found in neither version. At
   most 8 proposals per section are used.

4. **Report** (`ai/models/proofreading.py`, `ProofreadingReport`): document path and SHA-256, sections checked,
   findings (issue id, section, location with line, category, origin `automated_check` | `model_proposal`, current
   wording, suggested wording, explanation, confidence), per-section model-review status, discarded-proposal counts,
   and the fixed notice that a human decides.

## Using it

Through the orchestrator (or the AI HTTP service) with `agent: "arabic_proofreader"` and a verified context holding
the organization permission **`instructions:proofread`** (new; it opens nothing else, and the chatbot does not use
it):

```json
{"question": "A1-A10", "agent": "arabic_proofreader"}
```

The reply is the usual `OrchestrationResult` plus a `proofreading` object (the report). The field is absent from
chatbot replies, so their shape is unchanged.

**The backend does not grant `instructions:proofread` or send `agent` yet.** That is part of the future integration
(see `docs/ai/README.md`, "Integration prerequisites"). Until then it runs in tests and locally:

```python
from ai.agents.proofreading.agent import ArabicProofreadingAgent
from ai.services.llm.factory import build_llm_service
report = ArabicProofreadingAgent(build_llm_service()).run("A1-A10").response
```

## What it reports on the current instructions (automated checks only, 2026-11-28)

With no model configured (`skipped_mock_provider`), the checks propose 5 findings on version 4 of the instructions
(SHA-256 `5cd77d81…f328ba`). Each is a proposal for the human proofreader, not a decision:

| Id | Proposal |
|---|---|
| `NUM-A1-01` | Section 1's heading says "(approved policy, Stage 8.2)"; A1's heading does not |
| `EMP-A7-01` | Section 7 has 3 bold passages, A7 has 4 (English writes "ONE role" in capitals, Arabic in bold) |
| `LST-A9-01` | Section 9 has a wrapped line starting with "- the import ..." that renders as a list item: an English formatting defect |
| `TOK-A10-01` | Section 10 names the 6 coordinator commands; A10 summarises them and refers to section 10 |
| `LST-A10-01` | Section 10 has 6 numbered steps, A10 none (same cause) |

No model-based review has been run: no local LLM is installed on this machine, and none of these findings has been
reviewed by a person.

## Human approval workflow

1. The coordinator runs the agent and hands the report to the qualified human proofreader (with the document SHA-256).
2. The proofreader goes through the checklist (onboarding plan §10) and every finding, accepts, changes or rejects it,
   and records alias, date and requested changes with the coordinator (checklist item 9).
3. Corrections are made by people in a **new** instructions version; `ai/evaluation/xling/tests/test_reviewer_instructions.py`
   and the agent's own checks are run again on it.
4. Only the human sign-off (D3b) counts. No packet is sent before it.

## Tests

`ai/tests/test_arabic_proofreading.py` (79 tests): parsing and structure refusal, every check, selection (also in
mixed Arabic / Latin text and with Arabic-Indic digits), gating
(mock / remote / allowed), validation of each refusal reason, the 8-proposal limit, malformed output, stop after a
failed call, time budget, prompt-injection fencing, the request text never reaching the model, read-only (bytes and
mtime unchanged), approval impossible in the models, orchestrator authorization, the permission not opening the
chatbot, chatbot replies unchanged, logs without document text or proposals. Three safeguards were mutation-checked
(disabled one at a time): each made a test fail. Added 2026-11-29: an internal error (e.g. a pydantic validation
error, whose text repeats document content) is a generic `TOOL_ERROR` - never `INVALID_INPUT` with its text, never
in the logs; a punctuation finding quotes only the word before the mark (nothing over 600 characters); invisible
direction marks in a model's explanation discard the proposal; the proofreader's session refuses all 47 tools.
