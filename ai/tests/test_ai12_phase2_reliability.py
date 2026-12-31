"""
AI-12 Phase 2 regression tests: context-window budget, structural tool-result bounding, truncated-response handling
and per-request deadline / cancellation.

Every model here is a test double (no network): a scripted BaseLLMService, MockLLMService, or the OpenAI/Anthropic
services on fake clients. Tools are the real registry and ToolSession on MockDataProvider data.
"""
import json
import threading
import time
from types import SimpleNamespace as NS

import pytest

from ai.agents.base import AgentRequest
from ai.agents.catalog import build_agent_registry
from ai.agents.chatbot import ChatbotAgent, ToolPlan
from ai.agents.chatbot.agent import INCOMPLETE_REPLY_NOTE, INCOMPLETE_REPLY_NOTE_AR, SHORTER_REPLY_INSTRUCTION
from ai.agents.chatbot.prompt_budget import OMISSION_NOTE, allocate, bound_payload, dumps
from ai.agents.orchestrator import Orchestrator
from ai.agents.prompts import load_prompt
from ai.agents.untrusted import new_boundary
from ai.config import AISettings
from ai.models.agent import ExecutionStatus, ToolResult
from ai.models.chat import ChatMessage, ChatRole
from ai.security.testing import LocalContextIssuer
from ai.services.data.mock_provider import MockDataProvider
from ai.services.llm.budget import ContextBudget, PromptBudgetExceeded, estimate_tokens
from ai.services.llm.common import BaseLLMService, structured_instruction
from ai.services.llm.errors import LLMError, LLMOutputError, LLMTruncatedError
from ai.services.llm.limits import (
    MIN_SECONDS_FOR_MODEL_CALL, RequestBoundLLM, RequestCancelled, RequestDeadline, bounded_attempts, call_timeout,
    current_call_timeout,
)
from ai.services.llm.openai_llm import OpenAILLMService
from ai.tools.registry import build_registry

ISSUER = LocalContextIssuer()
NO_MORE_TOOLS = '{"tool_calls": []}'
LOCAL = "http://127.0.0.1:11434/v1"


def ctx(**overrides):
    return ISSUER.trusted(**overrides)


def plan(*items):
    return json.dumps({"tool_calls": [{"tool": t, "arguments": a} for t, a in items]})


class Cut:
    """A scripted reply the provider reports as cut off at the output limit."""

    def __init__(self, partial=""):
        self.partial = partial


class Scripted(BaseLLMService):
    """Replies in order; Cut -> LLMTruncatedError; callables get (call number, prompt). Records every call with the
    per-call timeout that was in force. Uses the SHARED structured-output code (BaseLLMService)."""
    provider_name = "scripted"

    def __init__(self, *replies, on_call=None):
        self.replies, self.calls, self.on_call = list(replies), [], on_call

    def generate(self, prompt, system=None, **kwargs):
        self.calls.append({"prompt": prompt, "system": system, "timeout": current_call_timeout()})
        if self.on_call:
            self.on_call(len(self.calls), prompt)
        reply = self.replies.pop(0) if self.replies else (NO_MORE_TOOLS if "Decide which tools" in prompt else "Answer.")
        if isinstance(reply, Cut):
            raise LLMTruncatedError("cut off", partial_text=reply.partial)
        if isinstance(reply, Exception):
            raise reply
        return reply(len(self.calls), prompt) if callable(reply) else reply

    def stream(self, prompt, system=None, **kwargs):
        yield self.generate(prompt, system)


class CountingProvider(MockDataProvider):
    """Mock data with a hook on the open-tickets lookup (to count tool work and to act in the middle of it)."""

    def __init__(self, hook=None):
        super().__init__()
        self.ticket_lookups, self.hook = 0, hook

    def get_open_tickets(self, *args, **kwargs):
        self.ticket_lookups += 1
        if self.hook:
            self.hook()
        return super().get_open_tickets(*args, **kwargs)


def agent_for(llm, provider=None, budget=None, deadline=None, **options):
    registry = build_registry(provider or MockDataProvider())
    trusted = ctx()
    session = registry.session(trusted, None, deadline=deadline)
    bound = RequestBoundLLM(llm, deadline, budget) if (deadline is not None or budget is not None) else llm
    options.setdefault("document_names", lambda: [])
    return ChatbotAgent(bound, registry, session=session, budget=budget, **options)


def plan_fixed_tokens(question="hello"):
    """What the planner prompt's mandatory parts need (measured the way the agent measures them)."""
    agent = agent_for(Scripted())
    boundary, system = new_boundary(), load_prompt("chatbot", "system")
    catalogue = json.dumps(agent.registry.describe(agent.registry.usable_tools(agent.context, agent.allowed_tools)),
                           ensure_ascii=False)
    prompt = agent._plan_prompt(question, None, [], boundary, system, catalogue, [])
    return agent.budget.measure(structured_instruction(prompt, ToolPlan), system)


def budget_with_prompt_limit(limit):
    return ContextBudget(context_tokens=limit + 1024 + 256, output_tokens=1024, safety_tokens=256)


def long_history(turns=50, chars=1990):
    filler = "We reviewed the preventive maintenance schedule for infusion pumps and ventilators. "
    return [ChatMessage(role=ChatRole.user if i % 2 == 0 else ChatRole.assistant,
                        content=(f"Turn {i}: " + filler * 40)[:chars]) for i in range(turns)]


def assert_every_call_fits(llm, budget):
    for call in llm.calls:
        assert budget.measure(call["prompt"], call["system"]) <= budget.prompt_limit, "a prompt exceeded the budget"


# ================================================================== Step 1: context budget
def estimator_samples():
    """Deterministic texts of every input class the safety review covered (random ones from fixed seeds)."""
    import base64
    import random
    import uuid
    rnd = random.Random(20261128)
    letters = "abcdefghijklmnopqrstuvwxyz"
    return {
        "english prose": "Biomedical engineers schedule inspections by risk, manufacturer guidance and failure history. " * 8,
        "arabic prose": "تقوم إدارة الهندسة "
                        "الطبية بجدولة الفحص. " * 20,
        "arabic diacritics + tatweel": "تــنــبــيــه: "
                                       "الْمُقْتَطَفَاتُ " * 20,
        "mixed arabic/english": "جهاز DEV-001 في قسم ICU يحتاج "
                                "preventive maintenance حسب الـ SOP رقم 12. " * 12,
        "arabic-indic digits": "رقم ١٢٣٤٥٦٧٨٩٠ "
                               "وتاريخ ٢٠٢٦/١١/٢٨ " * 15,
        "persian digits": "شماره ۱۲۳۴۵۶۷۸۹۰ " * 20,
        "rtl marks": "‏جهاز‎ DEV-001 ‏متوقف‎ (status=down) " * 30,
        "json": json.dumps([{"chunk_id": f"doc-{i}::p{i}::0", "document_id": "sops-medical-equipment", "page": i,
                             "score": 0.4123, "text": "When IPM identifies a problem, set the device aside."}
                            for i in range(12)]),
        "numbers / ids / dates": " ".join(f"DEV-{i:03d} 2026-11-{(i % 28) + 1:02d} 54.{i}% +20-10-{1000000 + i * 7919}"
                                          for i in range(60)),
        "csv": "\n".join(f"dev-{i:04d},{('active', 'inactive', 'under_maintenance')[i % 3]},{i % 5 + 1},2026-0{i % 9 + 1}-1{i % 9}"
                         for i in range(80)),
        "markdown table": "| DEV-001 | 2026-11-28 | active | 54.5 h |\n" * 40,
        "punctuation": "!!! ??? ... --- *** ### @@@ $$$ %%% ^^^ &&& ((( ))) [[[ ]]] {{{ }}} ;;; ::: ''' \"\"\" " * 10,
        "urls / code": "https://example.org/api/v1/devices?id=dev-001&status=active#x def f(x): return {'a': [1, 2]} " * 15,
        "whitespace / newlines": "line\n\n\t  indented   text\r\n" * 60,
        "emoji / symbols": "✅⚠️\U0001f527\U0001fa7a\U0001f489 → ≥ ≤ ± ° µ Ω € • " * 20,
        "cjk": "医疗设备预防性维护。" * 25,
        "cyrillic / greek / hebrew": "Профилактика συν"
                                     "τήρηση תחזוקה " * 20,
        "base64": base64.b64encode(bytes(rnd.randrange(256) for _ in range(1200))).decode(),
        "uuids": " ".join(str(uuid.UUID(int=rnd.getrandbits(128))) for _ in range(30)),
        "random mixed case": "".join(rnd.choice(letters + letters.upper()) for _ in range(2000)),
        "random lowercase": "".join(rnd.choice(letters) for _ in range(2000)),
        "repeated character": "a" * 2000,
    }


# Real prompt_tokens of the samples above: Qwen3-4B-Instruct-2507 Q4_K_M on Ollama 0.40.19, 2026-11-28 (template
# overhead of an empty message subtracted). The estimate must never be below them.
MEASURED_QWEN3_TOKENS = {
    'english prose': 113,
    'arabic prose': 262,
    'arabic diacritics + tatweel': 481,
    'mixed arabic/english': 301,
    'arabic-indic digits': 647,
    'persian digits': 481,
    'rtl marks': 631,
    'json': 727,
    'numbers / ids / dates': 2210,
    'csv': 1811,
    'markdown table': 1120,
    'punctuation': 271,
    'urls / code': 526,
    'whitespace / newlines': 480,
    'emoji / symbols': 380,
    'cjk': 150,
    'cyrillic / greek / hebrew': 361,
    'base64': 1193,
    'uuids': 973,
    'random mixed case': 1290,
    'random lowercase': 1099,
    'repeated character': 250,
}


def test_the_estimate_is_never_below_the_measured_count_for_any_input_class():
    samples = estimator_samples()
    assert set(MEASURED_QWEN3_TOKENS) == set(samples)
    for name, text in samples.items():
        assert estimate_tokens(text) >= MEASURED_QWEN3_TOKENS[name], name


def test_the_estimate_basics():
    assert estimate_tokens("") == 0 and estimate_tokens(None) == 0
    assert estimate_tokens("1234567890") == 10                              # Qwen splits digits: one token each
    assert estimate_tokens("١٢٣٤") == 10                 # Arabic-Indic digits: 2.5 each
    assert estimate_tokens("中文") == 2                              # other scripts: one per letter
    assert estimate_tokens("\U0001f527") == 2                                # symbols / emoji: two
    hashed = "9f86d081884c7d659a2feaa0c55ad015"
    assert estimate_tokens(hashed) == len(hashed)                           # irregular runs: one per character


def test_the_budget_reserves_the_answer_and_a_safety_margin():
    b = ContextBudget.for_context(8192, 1024)
    assert (b.safety_tokens, b.prompt_limit) == (256, 8192 - 1024 - 256)
    big = ContextBudget.for_context(32768, 2048)
    assert big.safety_tokens == int(32768 * 0.03) and big.prompt_limit == 32768 - 2048 - big.safety_tokens
    s = AISettings(llm_max_tokens=512, llm_context_tokens=8192)
    assert ContextBudget.from_settings(s).output_tokens == 512             # the reservation IS LLM_MAX_TOKENS
    with pytest.raises(ValueError):
        ContextBudget.for_context(2000, 1024)                               # no room left for the instructions
    with pytest.raises(Exception, match="llm_context_tokens"):
        AISettings(llm_context_tokens=1500)                                  # refused at load, by name


def test_a_normal_request_fits_in_every_model_call():
    llm, budget = Scripted(plan(("get_open_tickets", {})), NO_MORE_TOOLS, "Answer."), ContextBudget()
    agent = agent_for(llm, budget=budget)
    agent.respond("Which tickets are open?")
    assert len(llm.calls) == 3 and all(c["system"] == load_prompt("chatbot", "system") for c in llm.calls)
    assert_every_call_fits(llm, budget)


def test_a_prompt_near_the_limit_drops_history_but_keeps_everything_mandatory():
    budget = budget_with_prompt_limit(plan_fixed_tokens("Which tickets are open?") + 300)
    llm = Scripted(NO_MORE_TOOLS, "Answer.")
    agent = agent_for(llm, budget=budget)
    agent.respond("Which tickets are open?", history=long_history(10, 200))   # ~70 tokens a turn: a few fit
    assert_every_call_fits(llm, budget)
    planner = llm.calls[0]["prompt"]
    for mandatory in (load_prompt("chatbot", "plan"), "TOOL CATALOGUE", "ACCESS SCOPE", "Which tickets are open?",
                      "Respond with ONE JSON object"):
        assert mandatory in planner
    assert "Turn 9" in planner and "Turn 0" not in planner                 # most recent kept, oldest dropped first


def test_oversized_history_keeps_the_most_recent_whole_turns():
    llm, budget = Scripted(NO_MORE_TOOLS, "Answer."), ContextBudget()
    agent = agent_for(llm, budget=budget, history_char_limit=10 ** 6, history_limit=50)
    agent.respond("Summarize the steps for infusion pumps.", history=long_history(50))
    assert_every_call_fits(llm, budget)
    answer = llm.calls[-1]["prompt"]
    assert "Turn 49" in answer and "Turn 0:" not in answer
    kept = [line for line in answer.splitlines() if line.startswith(("user: Turn", "assistant (earlier"))]
    assert kept and all(len(line.split(": ", 1)[1]) >= 1990 - 20 for line in kept)  # whole turns, never cut


def test_oversized_tool_results_are_reduced_to_fit(monkeypatch):
    from ai.models.retrieval import RetrievedChunk
    hits = [RetrievedChunk(chunk_id=f"doc-{i}::p{i}::0", document_id=f"doc-{i}", text="IPM text. " * 400, score=0.5,
                           page=i + 1) for i in range(5)]
    runtime = NS(store=NS(count=lambda: 5), documents={f"doc-{i}": None for i in range(5)},
                 retriever=NS(retrieve=lambda *args, **kwargs: list(hits)))
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)
    llm, budget = Scripted(NO_MORE_TOOLS, "Answer."), ContextBudget()
    agent = agent_for(llm, budget=budget)
    turn = agent.respond("What does the SOP say about IPM?")                 # routed search: 5 x 4000-char passages
    assert_every_call_fits(llm, budget)
    answer = llm.calls[-1]["prompt"]
    for i in range(5):
        assert f"doc-{i}::p{i}::0" in answer                                # every citation is still there
    assert "prompt_omissions" in answer and "characters omitted]" in answer
    assert sorted(turn.response.sources[1:]) == [f"doc-{i}" for i in range(5)]   # sources come from the full result


def test_a_tool_catalogue_too_large_for_the_context_is_refused_before_any_call():
    llm = Scripted()
    provider = CountingProvider()
    agent = agent_for(llm, provider=provider, budget=budget_with_prompt_limit(2000))
    result = agent.run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert "instructions and tool list" in result.error and llm.calls == [] and provider.ticket_lookups == 0


def test_a_question_too_long_for_the_context_is_a_validation_error_not_a_cut():
    budget = budget_with_prompt_limit(plan_fixed_tokens("hello") + 100)
    llm, provider = Scripted(), CountingProvider()
    agent = agent_for(llm, provider=provider, budget=budget)
    question = "Please list the open tickets and explain the maintenance priorities in detail. " * 40
    result = agent.run(question[:3990])
    assert result.status == ExecutionStatus.INVALID_INPUT and "too long for the assistant's model" in result.error
    assert llm.calls == [] and provider.ticket_lookups == 0                 # nothing ran, nothing was truncated


def test_the_guard_never_sends_an_over_budget_prompt():
    inner = Scripted("never")
    bound = RequestBoundLLM(inner, None, budget_with_prompt_limit(1100))
    with pytest.raises(PromptBudgetExceeded):
        bound.generate("x" * 20000, "system")
    assert inner.calls == []


def test_a_structured_retry_that_would_not_fit_is_skipped_not_sent():
    first = "Decide which tools " + "x" * 3000
    limit = ContextBudget().measure(structured_instruction(first, ToolPlan)) + 20   # attempt 1 fits, the echo won't
    inner = Scripted("not json " * 150)
    bound = RequestBoundLLM(inner, None, budget_with_prompt_limit(max(limit, 1100)))
    with pytest.raises(LLMOutputError, match="did not fit"):
        bound.generate_structured(first, ToolPlan)
    assert len(inner.calls) == 1                                              # the oversized retry was never sent


def test_every_entry_point_gets_the_guard_before_each_provider_request():
    from ai.agents.chatbot import build_chatbot_agent
    raw = Scripted(plan(("get_open_tickets", {})), NO_MORE_TOOLS, "Answer.")
    agent = build_chatbot_agent(llm=raw, registry=build_registry(MockDataProvider()), context=ctx(),
                                budget=ContextBudget(), document_names=lambda: [])
    assert isinstance(agent.llm, RequestBoundLLM) and agent.llm.budget is agent.budget   # not only the orchestrator's
    agent.respond("Which tickets are open?")
    assert len(raw.calls) == 3
    assert_every_call_fits(raw, agent.budget)


def test_budgeting_is_the_same_object_for_every_call_of_a_request():
    budget = ContextBudget()
    llm = Scripted(plan(("get_open_tickets", {})), plan(("get_low_stock_parts", {})), "Answer.")
    agent = agent_for(llm, budget=budget, deadline=RequestDeadline(60))
    assert agent.budget is budget and agent.llm.budget is budget
    agent.respond("Open tickets and low stock?", history=long_history(20))
    assert len(llm.calls) == 3
    assert_every_call_fits(llm, budget)


# ================================================================== Step 2: tool-result bounding
def _rag(n, text_len=3000):
    return {"success": True, "error_code": None, "scope": {"level": "organization", "hospital_ids": []},
            "data": {"count": n, "source_type": "rag_document",
                     "items": [{"chunk_id": f"d{i}::p{i}::0", "document_id": f"d{i}", "page": i,
                                "document_name": f"Doc {i}", "score": 0.5, "text": "passage " * (text_len // 8)}
                               for i in range(n)]}}


def test_one_oversized_result_stays_valid_json_and_keeps_its_citations():
    reduced = bound_payload(_rag(3), max_tokens=400)
    text = dumps(reduced)
    assert json.loads(text) == reduced and estimate_tokens(text) <= 400
    assert reduced["scope"] == _rag(3)["scope"] and reduced["success"] is True    # access metadata untouched
    assert all({"document_id", "chunk_id", "page"} <= set(i) for i in reduced["data"]["items"])
    assert reduced["prompt_omissions"]["note"] == OMISSION_NOTE


def test_items_are_left_out_from_the_end_with_an_explicit_count():
    reduced = bound_payload(_rag(12, 600), max_tokens=900)
    kept = len(reduced["data"]["items"])
    assert 1 <= kept < 12 and reduced["data"]["items_omitted"] == 12 - kept
    assert [i["document_id"] for i in reduced["data"]["items"]] == [f"d{i}" for i in range(kept)]  # order kept
    assert reduced["prompt_omissions"]["items_left_out"] == 12 - kept


def test_a_single_record_keeps_its_identifiers():
    record = {"success": True, "data": {"found": True, "item": {"device_id": "dev-001", "status": "active",
                                                               "notes": "n" * 5000, "history": ["x" * 500] * 20}}}
    reduced = bound_payload(record, max_tokens=60)
    assert reduced["data"]["item"] == {"device_id": "dev-001", "status": "active"}
    assert reduced["data"]["found"] is True and reduced["prompt_omissions"]["content_left_out"] is True


def test_a_result_that_fits_is_not_touched():
    small = _rag(1, 80)
    assert bound_payload(small, max_tokens=10_000) is small


def test_many_results_share_the_aggregate_budget():
    sizes = [5000, 100, 3000, 50, 4000]
    allocation = allocate(sizes, 4000, minimum=150)
    assert allocation[1] == 150 and allocation[3] == 150                    # small ones keep all they need (min 150)
    assert sum(allocation) <= 4000 + 150 and max(allocation) <= max(sizes)
    agent = agent_for(Scripted())
    executed = [NS(call=NS(tool="search_documents", arguments={"query": f"q{i}"}), cross_check=False, routed=False,
                   result=ToolResult(tool_name="search_documents", success=True, data=_rag(4)["data"]))
                for i in range(6)]
    block = agent._results_block(executed, new_boundary(), token_budget=2500)
    assert estimate_tokens(block) <= 2500 + 200
    for i in range(1, 7):
        body = block.split(f"TOOL RESULT {i}")[1].split("result: ", 1)[1].split("\n", 1)[0]
        assert json.loads(body)["data"]["items"][0]["document_id"] == "d0"  # every result valid JSON with citations


def test_the_answer_prompt_forbids_claiming_omitted_content_was_reviewed():
    answer = load_prompt("chatbot", "answer")
    assert '"prompt_omissions"' in answer and "never say you reviewed the part you were not shown" in answer
    assert "(truncated)" not in answer


def test_grounding_still_uses_the_full_retrieved_evidence(monkeypatch, tmp_path):
    from ai.services.rag import factory as rag_factory
    from ai.services.rag.embeddings import MockEmbeddingService
    from ai.services.rag.ingest import IngestionPipeline, load_registry
    from ai.services.rag.retriever import RAGRetriever
    from ai.services.rag.vector_store import LocalVectorStore
    d = tmp_path / "data"
    (d / "sops").mkdir(parents=True)
    (d / "sops" / "maintenance_programme.txt").write_text(
        "When IPM identifies a problem, set the device aside for repair. " * 200, encoding="utf-8")
    store, embedder = LocalVectorStore(d / "processed"), MockEmbeddingService(256)
    IngestionPipeline(d, d / "processed", embedder, store).run()
    runtime = rag_factory.RagRuntime(RAGRetriever(embedder, store), store, load_registry(d / "processed"))
    monkeypatch.setattr("ai.tools.rag_tools.rag_tools.get_rag_runtime", lambda: runtime)
    llm = Scripted(NO_MORE_TOOLS, "The SOP says to set the device aside for repair.")
    agent = agent_for(llm, budget=ContextBudget(), result_char_limit=1500)
    turn = agent.respond("What does the SOP say when IPM identifies a problem?")
    assert turn.response.sources[:2] == ["search_documents", "sops-maintenance_programme"]
    assert turn.grounding is not None
    assert {r.document_id for r in turn.grounding.retrieved_documents} == {"sops-maintenance_programme"}
    assert "prompt_omissions" in llm.calls[-1]["prompt"]                    # the prompt copy was reduced...
    full = turn.tool_results[0].data["items"][0]["text"]                     # ...the evidence was not
    assert len(full) >= 700 and full not in llm.calls[-1]["prompt"] and "characters omitted]" in llm.calls[-1]["prompt"]


# ================================================================== Step 3: truncated responses
class FakeChoice:
    def __init__(self, text, reason):
        self.message, self.finish_reason = NS(content=text), reason


class FakeOpenAI:
    def __init__(self, text="answer", reason="stop", with_options=False):
        self.seen, self.text, self.reason, self.options = [], text, reason, []
        self.chat = NS(completions=NS(create=self._create))
        if with_options:
            self.with_options = self._with_options

    def _with_options(self, **options):
        self.options.append(options)
        return self

    def _create(self, **params):
        self.seen.append(params)
        choice = FakeChoice(self.text, self.reason) if self.reason != "absent" else NS(message=NS(content=self.text))
        return NS(choices=[choice], usage=NS(prompt_tokens=3, completion_tokens=2))


def test_a_completed_response_is_returned():
    assert OpenAILLMService("qwen", client=FakeOpenAI("done", "stop"), base_url=LOCAL).generate("Q") == "done"


def test_finish_reason_length_is_a_truncation_with_the_partial_text():
    svc = OpenAILLMService("qwen", client=FakeOpenAI("half an ans", "length"), base_url=LOCAL)
    with pytest.raises(LLMTruncatedError) as caught:
        svc.generate("Q")
    assert caught.value.partial_text == "half an ans"


@pytest.mark.parametrize("reason", ["content_filter", "CONTENT_FILTER"])
def test_a_filtered_response_is_an_error_not_a_truncation(reason):
    svc = OpenAILLMService("qwen", client=FakeOpenAI("x", reason), base_url=LOCAL)
    with pytest.raises(LLMError) as caught:
        svc.generate("Q")
    assert not isinstance(caught.value, LLMTruncatedError) and "content_filter" in str(caught.value)


@pytest.mark.parametrize("reason", ["absent", None, "eos", "something_new"])
def test_missing_or_unknown_completion_metadata_counts_as_complete(reason):
    assert OpenAILLMService("qwen", client=FakeOpenAI("ok", reason), base_url=LOCAL).generate("Q") == "ok"


@pytest.mark.parametrize("reason, outcome", [("end_turn", "ok"), ("stop_sequence", "ok"), (None, "ok"),
                                             ("max_tokens", "truncated"), ("refusal", "error")])
def test_anthropic_uses_its_own_stop_reasons(reason, outcome):
    from ai.services.llm.anthropic_llm import AnthropicLLMService
    response = NS(content=[NS(type="text", text="ok")], stop_reason=reason, usage=None)
    client = NS(messages=NS(create=lambda **p: response))
    svc = AnthropicLLMService("claude-x", api_key="k", client=client)
    if outcome == "ok":
        assert svc.generate("Q") == "ok"
    else:
        with pytest.raises(LLMTruncatedError if outcome == "truncated" else LLMError) as caught:
            svc.generate("Q")
        assert (outcome == "truncated") is isinstance(caught.value, LLMTruncatedError)


def test_a_truncated_plan_is_never_parsed_and_gets_one_shorter_retry():
    llm = Scripted(Cut('{"tool_calls": [{"tool": "get_open_tickets", "arguments": {}}]}'), NO_MORE_TOOLS)
    assert llm.generate_structured("Decide which tools", ToolPlan).tool_calls == []   # the retry's answer, not the cut
    assert len(llm.calls) == 2
    assert "cut off by the length limit" in llm.calls[1]["prompt"] and "get_open_tickets" not in llm.calls[1]["prompt"]


def test_planning_stops_after_two_cut_off_plans_and_runs_no_tool():
    provider = CountingProvider()
    partial = plan(("get_open_tickets", {}))                                  # looks complete, but was cut off
    llm = Scripted(Cut(partial), Cut(partial), "I could not look that up.")
    turn = agent_for(llm, provider=provider).respond("What needs attention first?")
    assert provider.ticket_lookups == 0 and turn.tool_results == [] and len(llm.calls) == 3   # bounded: 2 + answer


def test_a_truncated_answer_is_retried_once_with_a_shorter_request():
    llm = Scripted(NO_MORE_TOOLS, Cut("Partial"), "A complete short answer.")
    turn = agent_for(llm).respond("hello")
    assert turn.response.message == "A complete short answer." and turn.incomplete is False
    assert llm.calls[2]["prompt"].endswith(SHORTER_REPLY_INSTRUCTION)


def test_an_answer_cut_off_twice_is_returned_as_explicitly_incomplete():
    llm = Scripted(NO_MORE_TOOLS, Cut("First half"), Cut("A shorter but still cut"), "never used")
    turn = agent_for(llm).respond("hello")
    assert len(llm.calls) == 3                                               # 1 plan + 2 answer attempts, no more
    assert turn.incomplete is True and turn.response.message == "A shorter but still cut"
    # QVL v1: a cut-off reply is REVIEW_REQUIRED (QVL-OUT-001); the length note is a field, not part of the text
    assert turn.response.details == [INCOMPLETE_REPLY_NOTE]
    assert turn.response.verification.outcome.value == "REVIEW_REQUIRED"
    assert turn.response.verification.reason_code == "REPLY_INCOMPLETE"
    assert "QVL-OUT-001" in turn.response.verification.rule_ids


def test_a_partial_answer_is_never_a_clean_fact_check():
    from ai.agents.chatbot.agent import INCOMPLETE_GROUNDING_WARNING
    turn = agent_for(Scripted(NO_MORE_TOOLS, Cut("General guidance only"), Cut("General guidance only"))).respond("hello")
    assert turn.incomplete and turn.grounding is not None
    assert INCOMPLETE_GROUNDING_WARNING in turn.grounding.warnings          # internal record says: incomplete
    assert INCOMPLETE_REPLY_NOTE in turn.response.details                   # and so does the response (QVL v1)
    assert turn.response.verification.outcome.value == "REVIEW_REQUIRED"
    assert "verified" not in turn.response.message.lower()


def test_a_refused_or_filtered_answer_fails_safely_without_provider_text():
    from ai.services.llm.anthropic_llm import AnthropicLLMService
    response = NS(content=[NS(type="text", text="I can't help with that")], stop_reason="refusal", usage=None)
    anthropic = AnthropicLLMService("claude-x", api_key="k", client=NS(messages=NS(create=lambda **p: response)))
    for llm in (anthropic, OpenAILLMService("qwen", client=FakeOpenAI("blocked text", "content_filter"), base_url=LOCAL)):
        orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=30)
        result = orchestrator.handle(AgentRequest(question="hello", context=ctx()))
        public = json.dumps(result.public_dict())
        assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and result.response is None
        assert "blocked text" not in public and "can't help" not in public and "refusal" not in public
        orchestrator.close()


def test_an_arabic_incomplete_answer_gets_the_arabic_note():
    llm = Scripted(NO_MORE_TOOLS, Cut("الجواب"), Cut("الجواب"))
    turn = agent_for(llm).respond("مرحبا")
    assert turn.response.details == [INCOMPLETE_REPLY_NOTE_AR]              # in the language of the question only
    assert INCOMPLETE_REPLY_NOTE_AR not in turn.response.message
    assert turn.response.verification.outcome.value == "REVIEW_REQUIRED"


def test_an_empty_cut_off_answer_is_an_error_not_an_answer():
    result = agent_for(Scripted(NO_MORE_TOOLS, Cut(""), Cut(""))).run("hello")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and result.success is False


# ================================================================== Step 4: deadline and cancellation
class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_the_deadline_counts_down_and_can_be_cancelled():
    clock = FakeClock()
    d = RequestDeadline(30, clock=clock)
    assert d.remaining() == 30
    clock.now += 10
    assert d.remaining() == 20
    d.check("x")
    d.cancel()
    assert d.cancelled and d.remaining() == 0
    with pytest.raises(RequestCancelled, match="cancelled before x"):
        d.check("x")
    with pytest.raises(ValueError):
        RequestDeadline(0)


def test_model_call_time_is_bounded_by_the_remaining_deadline():
    # ONE attempt inside a deadline: SDK retries wait for a server's Retry-After (openai up to 120 s, anthropic
    # unbounded), so no number of retries is guaranteed to fit the time left
    assert bounded_attempts(100, 60, 2) == (60, 0)
    assert bounded_attempts(10_000, 60, 2) == (60, 0)
    assert bounded_attempts(20, 60, 2) == (20, 0)
    client = FakeOpenAI("ok", "stop", with_options=True)
    svc = OpenAILLMService("qwen", client=client, base_url=LOCAL, timeout=60)
    svc.generate("Q")
    assert client.options == []                                               # no request deadline: SDK defaults
    with call_timeout(25):
        svc.generate("Q")
    # the attempt's timeout is the time left when it starts (microseconds after the limit was set), SDK retries off
    assert len(client.options) == 1 and client.options[0]["max_retries"] == 0
    assert 24.9 < client.options[0]["timeout"] <= 25
    plain = FakeOpenAI("ok", "stop")
    with call_timeout(7):
        OpenAILLMService("qwen", client=plain, base_url=LOCAL, timeout=60).generate("Q")
    assert 6.9 < plain.seen[-1]["timeout"] <= 7                                 # the time left at the attempt


def test_cancellation_before_the_first_model_call():
    deadline, llm, provider = RequestDeadline(60), Scripted(), CountingProvider()
    deadline.cancel()
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and "cancelled" in result.error
    assert llm.calls == [] and provider.ticket_lookups == 0


def test_cancellation_between_planning_and_the_tool_call():
    deadline, provider = RequestDeadline(60), CountingProvider()
    llm = Scripted(lambda n, p: (deadline.cancel(), plan(("get_open_tickets", {})))[1])
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert provider.ticket_lookups == 0 and len(llm.calls) == 1


def test_cancellation_between_the_tool_call_and_the_answer():
    deadline = RequestDeadline(60)
    provider = CountingProvider(hook=deadline.cancel)
    llm = Scripted(plan(("get_open_tickets", {})), "never: second plan", "never: answer")
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert provider.ticket_lookups == 1 and len(llm.calls) == 1             # no follow-up planner, no answer


def test_cancellation_before_the_fact_check(monkeypatch):
    deadline, grounded = RequestDeadline(60), []
    monkeypatch.setattr(ChatbotAgent, "_ground", lambda self, *a, **k: grounded.append(1))
    llm = Scripted(NO_MORE_TOOLS, lambda n, p: (deadline.cancel(), "An answer.")[1])
    result = agent_for(llm, deadline=deadline).run("hello")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and grounded == []


def test_deadline_expiry_during_a_model_call_stops_the_next_one():
    clock = FakeClock()
    deadline = RequestDeadline(30, clock=clock)
    llm = Scripted(lambda n, p: (setattr(clock, "now", clock.now + 40), NO_MORE_TOOLS)[1])
    result = agent_for(llm, deadline=deadline).run("hello")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and "time limit" in result.error
    assert len(llm.calls) == 1 and llm.calls[0]["timeout"] == 30            # the call itself was bounded to 30 s


def test_deadline_expiry_during_a_tool_call_stops_the_next_model_call():
    clock = FakeClock()
    deadline = RequestDeadline(30, clock=clock)
    provider = CountingProvider(hook=lambda: setattr(clock, "now", clock.now + 40))
    llm = Scripted(plan(("get_open_tickets", {})), "never")
    result = agent_for(llm, provider=provider, deadline=deadline).run("Which tickets are open?")
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert provider.ticket_lookups == 1 and len(llm.calls) == 1


def test_no_model_call_starts_with_less_than_the_minimum_time_left():
    clock = FakeClock()
    deadline = RequestDeadline(MIN_SECONDS_FOR_MODEL_CALL / 2, clock=clock)
    inner = Scripted()
    with pytest.raises(RequestCancelled):
        RequestBoundLLM(inner, deadline).generate("Q")
    assert inner.calls == []


class SlowWhenAsked(BaseLLMService):
    """Like a real client: a call takes `seconds` unless its (deadline-bounded) timeout expires first."""
    provider_name = "slow"

    def __init__(self, seconds, slow_marker="SLOW"):
        self.seconds, self.marker, self.calls, self.lock = seconds, slow_marker, [], threading.Lock()

    def generate(self, prompt, system=None, **kwargs):
        with self.lock:
            self.calls.append(prompt)
        if self.marker in prompt:
            limit = current_call_timeout()
            time.sleep(min(self.seconds, limit if limit is not None else self.seconds))
            if limit is not None and limit < self.seconds:
                raise LLMError("OpenAI request failed: APITimeoutError")
        return NO_MORE_TOOLS if "Decide which tools" in prompt else "Answer."

    def stream(self, prompt, system=None, **kwargs):
        yield self.generate(prompt, system)


def test_after_an_orchestrator_timeout_no_follow_up_call_is_made():
    llm = SlowWhenAsked(seconds=6.0)
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=1.5)
    started = time.monotonic()
    result = orchestrator.handle(AgentRequest(question="SLOW please answer", context=ctx()))
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and time.monotonic() - started < 3
    time.sleep(1.5)                                                           # the in-flight call ends at its timeout
    assert len(llm.calls) == 1                                                # and nothing follows it
    orchestrator.close()


def test_a_failure_caused_by_the_deadline_is_reported_as_a_timeout():
    from ai.agents.orchestrator.orchestrator import TIMEOUT_MESSAGE

    class FailsAtTheDeadline(SlowWhenAsked):     # the in-flight call ends at its timeout = the time left
        def generate(self, prompt, system=None, **kwargs):
            self.calls.append(prompt)
            time.sleep(current_call_timeout() or 0)
            raise LLMError("OpenAI request failed: APITimeoutError")
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), FailsAtTheDeadline(0),
                                timeout_seconds=1.5)
    result = orchestrator.handle(AgentRequest(question="hello", context=ctx()))
    assert result.status == ExecutionStatus.SERVICE_UNAVAILABLE and result.error_message == TIMEOUT_MESSAGE
    fast = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()),
                        Scripted(LLMError("OpenAI request failed: refused")), timeout_seconds=30)
    early = fast.handle(AgentRequest(question="hello", context=ctx()))
    assert early.status == ExecutionStatus.SERVICE_UNAVAILABLE and early.error_message != TIMEOUT_MESSAGE
    orchestrator.close()
    fast.close()


def test_one_timed_out_request_does_not_affect_another():
    llm = SlowWhenAsked(seconds=6.0)
    orchestrator = Orchestrator(build_agent_registry(), build_registry(MockDataProvider()), llm, timeout_seconds=2.0,
                                max_workers=2)
    results = {}

    def ask(name, question):
        results[name] = orchestrator.handle(AgentRequest(question=question, context=ctx()))
    threads = [threading.Thread(target=ask, args=("slow", "SLOW question")),
               threading.Thread(target=ask, args=("fast", "a normal question"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert results["slow"].status == ExecutionStatus.SERVICE_UNAVAILABLE
    assert results["fast"].status == ExecutionStatus.SUCCESS and results["fast"].message == "Answer."
    orchestrator.close()


def test_a_tool_sees_its_request_deadline_only_while_it_runs():
    from ai.services.llm.limits import current_deadline
    deadline, seen = RequestDeadline(60), []
    provider = CountingProvider(hook=lambda: seen.append(current_deadline()))
    session = build_registry(provider).session(ctx(), None, deadline=deadline)
    session.execute("get_open_tickets", {})
    assert seen == [deadline] and current_deadline() is None


def test_the_backend_provider_starts_no_new_request_after_cancellation():
    import httpx
    from ai.services.data.backend_provider import BackendDataUnavailable
    from ai.services.llm.limits import active_deadline
    from ai.tests.test_backend_data_provider import FakeBackend, device, page, provider
    deadline = RequestDeadline(60)

    def first_page_then_cancel(request):
        deadline.cancel()                         # e.g. the orchestrator gave up while page 1 was in flight
        return httpx.Response(200, json=page([device()], total=250))
    backend_provider, fake = provider(FakeBackend(override=first_page_then_cancel))
    with active_deadline(deadline):
        with pytest.raises(BackendDataUnavailable, match="time limit"):
            backend_provider.get_devices_by_status("active")
    assert len(fake.requests) == 1                # page 2 (and any retry) was never requested


def test_backend_requests_are_bounded_by_the_time_left():
    import httpx
    from ai.services.llm.limits import active_deadline
    from ai.tests.test_backend_data_provider import FakeBackend, provider
    clock = FakeClock()
    timeouts = []

    def record(request):
        timeouts.append(request.extensions.get("timeout", {}).get("read"))
        return None                               # normal answer from the fake backend
    backend_provider, _ = provider(FakeBackend(override=record))
    with active_deadline(RequestDeadline(2.5, clock=clock)):
        backend_provider.get_devices_by_status("active")
    backend_provider.get_devices_by_status("active")                       # outside a request: the client default
    assert timeouts[0] == 2.5 and timeouts[-1] == 5.0


def test_the_per_call_timeout_is_private_to_each_thread():
    seen = {}

    def other():
        seen["other"] = current_call_timeout()
    with call_timeout(12):
        t = threading.Thread(target=other)
        t.start()
        t.join()
        seen["here"] = current_call_timeout()
    assert seen == {"other": None, "here": 12} and current_call_timeout() is None


def test_the_request_slot_is_released_when_the_agent_times_out(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from ai.runtime import environment
    from ai.service.app import create_app
    from ai.tests.test_http_service import ask, make_token, settings, slot_free
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    (tmp_path / "cwd").mkdir()
    (tmp_path / "pkg").mkdir()
    monkeypatch.chdir(tmp_path / "cwd")
    monkeypatch.setattr(environment, "PACKAGE_DIR", tmp_path / "pkg")
    key = Ed25519PrivateKey.generate()
    pem = tmp_path / "backend_public.pem"
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(pem))
    monkeypatch.setenv("AI_AUTH_ISSUER", "imedora-backend")
    llm = SlowWhenAsked(seconds=6.0, slow_marker="dev-001")
    monkeypatch.setattr("ai.services.llm.factory.get_llm_service", lambda: llm)
    monkeypatch.setattr("ai.services.data.factory.get_data_provider", lambda: MockDataProvider())
    app = create_app(settings=settings(max_concurrent_requests=1, agent_timeout_seconds=1.5,
                                       request_timeout_seconds=10))
    with TestClient(app, raise_server_exceptions=False) as client:
        slow = ask(client, make_token(key))                                   # "Status of dev-001?" -> slow
        assert (slow.status_code, slow.json()["status"]) == (503, "SERVICE_UNAVAILABLE")
        assert slot_free(app)                                                  # released when the agent timed out
        time.sleep(1.0)                                                        # the in-flight call ends (bounded)
        fast = ask(client, make_token(key), body={"question": "hello"})
        assert fast.status_code == 200 and fast.json()["status"] == "SUCCESS"
        assert slot_free(app)
    assert sum("dev-001" in c for c in llm.calls) == 1                         # no follow-up call for the slow one
