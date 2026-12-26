"""
Device codes and ticket questions (ai/agents/chatbot/lookups.py), through the real agent, ToolSession, authorization and
BackendDataProvider. An httpx.MockTransport plays the backend with synthetic records in the backend's response shapes and
checks every request against the backend's own allowlist. The model is scripted, including the two answers seen in the
live check of 2026-12-25 that were false.

Run with:
    python -m pytest ai/tests/test_chatbot_lookups.py -v
"""
import httpx
import pytest

from ai.agents.chatbot import ChatbotAgent, lookups
from ai.models.verification import VerificationOutcome as O
from ai.security.permissions import DOCUMENTS_READ, KNOWLEDGE_READ
from ai.security.testing import LocalContextIssuer, grant
from ai.services.data.backend_provider import BackendDataProvider, DataCredential
from ai.services.llm.mock_llm import MockLLMService
from ai.tests.test_backend_data_provider import (
    BASE, CID, DEV1, DEV2, H1, H2, ORG, TOKEN, backend_rules, device, page, qa, record, schedule, ticket,
)
from ai.tests.test_http_service import NO_MORE_TOOLS, plan
from ai.tools.registry import build_registry

MON1, MON2, UNKNOWN = "DEMO-MON-01", "DEMO-MON-02", "DEMO-MON-99"
MONITORS = [device(DEV1, device_code=MON1, name="Demo Bedside Monitor 1"),
            device(DEV2, device_code=MON2, name="Demo Bedside Monitor 2")]
ONE_OPEN = [{**ticket(), "device": {**ticket()["device"], "device_code": MON1}}]
NURSE = {"hospitals": [], "organization_permissions": sorted([KNOWLEDGE_READ, DOCUMENTS_READ])}  # app/core/ai_context.py
ASK = {"en": "What are the open maintenance tickets?", "ar": "ما هي بلاغات الصيانة المفتوحة؟"}
NONE = {"en": "There are no open tickets.", "ar": "لا توجد بلاغات صيانة مفتوحة مسجلة في النظام حاليا."}
NOT_PERMITTED = {"en": lookups.TICKETS_NOT_PERMITTED, "ar": lookups.TICKETS_NOT_PERMITTED_AR}
NOT_COMPLETE = {"en": lookups.TICKETS_NOT_COMPLETE, "ar": lookups.TICKETS_NOT_COMPLETE_AR}
both = pytest.mark.parametrize("lang", ["en", "ar"])


def of_mon2(row):
    return {**row, "device": {**row["device"], "id": DEV2, "device_code": MON2}}


class Backend:
    def __init__(self, devices=MONITORS, tickets=ONE_OPEN, down=()):
        self.devices, self.tickets, self.down, self.requests = devices, tickets, down, []

    def __call__(self, request):
        path, query = request.url.path[len("/api/v1"):], request.url.params
        self.requests.append((path, dict(query)))
        parts = path.strip("/").split("/")
        template = "/devices/{device_id}" + "".join(f"/{p}" for p in parts[2:]) if parts[0] == "devices" and parts[1:] else path
        assert backend_rules.route_allowed("/api/v1", template, request.url.path, query.keys()), path
        if path in self.down:
            return httpx.Response(503, json={"error": {"code": "unavailable"}})
        if path == "/devices":
            q = query.get("q", "").lower()
            return self._ok([d for d in self.devices if q in f"{d['device_code']} {d['name']}".lower()])
        if path == "/tickets":
            return self._ok([t for t in self.tickets if t["status"] in query.get_list("status")])
        if path == "/maintenance-records" and query["device_id"] == DEV2:
            return self._ok([of_mon2(record("corrective")), of_mon2(record("preventive"))])
        if path == f"/devices/{DEV2}/maintenance-schedules":
            return self._ok([of_mon2(schedule(due="2026-12-31"))])
        if path == f"/devices/{DEV2}/qa-records":
            return self._ok([of_mon2(qa("inspection")), of_mon2(qa("inspection"))])
        if path == f"/devices/{DEV1}/tickets":
            return self._ok(self.tickets)
        return self._ok([])

    @staticmethod
    def _ok(items):
        return httpx.Response(200, json=page(items))

    def paths(self):
        return [p for p, _ in self.requests]


def ask(question, backend, *replies, credential=True, **context):
    registry = build_registry(BackendDataProvider(BASE, transport=httpx.MockTransport(backend), retries=0))
    trusted = LocalContextIssuer().trusted(**{"organization_id": ORG, "correlation_id": CID,
                                              "hospitals": [grant(H1, organization_id=ORG)], **context})
    session = registry.session(trusted, data_credential=DataCredential(TOKEN, CID) if credential else None)
    llm = MockLLMService(responses=list(replies))
    return ChatbotAgent(llm, registry, context=trusted, session=session).respond(question), llm


# ---- device codes ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("tool, path, count, questions", [
    ("get_maintenance_history", "/maintenance-records", 2,
     (f"Show the maintenance history of {MON2}.", f"اعرض سجل صيانة الجهاز {MON2}")),
    ("get_next_maintenance", f"/devices/{DEV2}/maintenance-schedules", None,
     (f"When is the next maintenance of {MON2}?", f"متى موعد الصيانة القادمة للجهاز {MON2}؟")),
    ("get_device_qa_history", f"/devices/{DEV2}/qa-records", 2,
     (f"Show the QA records of {MON2}.", f"اعرض سجلات الجودة للجهاز {MON2}")),
])
@pytest.mark.parametrize("n", [0, 1])
@pytest.mark.parametrize("written", [MON2, MON2.lower()])
def test_a_device_code_is_replaced_by_the_id_of_that_device(tool, path, count, questions, n, written):
    backend = Backend()
    turn, llm = ask(questions[n], backend, plan((tool, {"device_id": written})), NO_MORE_TOOLS, "Here are the records.")
    assert backend.requests[0] == ("/devices", {"q": written, "page": "1", "page_size": "100"})
    assert backend.paths() == ["/devices", path]
    if tool == "get_maintenance_history":
        assert backend.requests[1][1]["device_id"] == DEV2
    result = turn.tool_results[-1]
    assert [r.tool_name for r in turn.tool_results] == ["search_devices", tool] and result.success
    if count:
        assert result.data["count"] == count
    else:
        assert result.data["item"]["next_due_date"] == "2026-12-31"
    record_shown = result.data["item"] if not count else result.data["items"][0]
    assert record_shown["device_code"] == MON2
    assert "search_devices {" not in llm.calls[1]["prompt"] and DEV2 in llm.calls[-1]["prompt"] and turn.response.data_available


def test_the_code_and_the_id_are_the_same_device_for_the_fact_check():
    for reply, outcome in ((f"The next maintenance of {MON2} is due on 2026-12-31.", O.PASS),
                           (f"The next maintenance of {MON2} is due on 2026-11-30.", O.BLOCK)):
        turn, _ = ask(f"When is the next maintenance of {MON2}?", Backend(),
                      plan(("get_next_maintenance", {"device_id": MON2})), NO_MORE_TOOLS, reply)
        assert turn.response.verification.outcome == outcome


def test_two_lookups_for_one_code_search_once_and_an_id_needs_no_search():
    backend = Backend()
    ask("?", backend, plan(("get_next_maintenance", {"device_id": MON2}), ("get_device_qa_history", {"device_id": MON2})),
        plan(("get_next_maintenance", {"device_id": DEV2})), "Done.")
    assert backend.paths() == ["/devices", f"/devices/{DEV2}/maintenance-schedules", f"/devices/{DEV2}/qa-records"]
    backend = Backend()
    ask("?", backend, plan(("get_device_qa_history", {"device_id": DEV2})), NO_MORE_TOOLS, "Done.")
    assert backend.paths() == [f"/devices/{DEV2}/qa-records"]


TWINS = [device(DEV1, device_code=MON2), device(DEV2, device_code=MON2)]
MANY = [MONITORS[1]] + [device(device_code=f"{MON2}-{n}") for n in range(99)]


@pytest.mark.parametrize("devices, code, why", [
    (MONITORS, UNKNOWN, "none"), (MONITORS, "DEMO-MON-0", "none"),  # part of a code is not that code
    (TWINS, MON2, "several"), (MANY, MON2, "cut"),
    ([device(DEV2, H2, device_code=MON2)], MON2, "none"),           # another hospital's device: as if it did not exist
])
@pytest.mark.parametrize("question", ["Show the maintenance history of {}.", "اعرض سجل صيانة الجهاز {}"])
def test_a_code_that_is_not_exactly_one_device_gives_no_records_and_no_model_answer(devices, code, why, question):
    backend = Backend(devices)
    turn, llm = ask(question.format(code), backend, plan(("get_maintenance_history", {"device_id": code})), NO_MORE_TOOLS,
                    f"{code} has no maintenance records.")
    assert turn.response.message == lookups.unresolved_message({code: why}, question)
    assert ("could not complete" in turn.response.message) == question.isascii() and code in turn.response.message
    assert set(backend.paths()) == {"/devices"} and len(llm.calls) == 2  # planning only
    assert not turn.response.data_available and turn.response.sources == []
    assert turn.response.verification.checked is False


def test_a_search_for_an_unknown_code_alone_also_gets_the_fixed_message():
    turn, _ = ask(f"Status of {UNKNOWN}?", Backend(), plan(("search_devices", {"query": UNKNOWN})), NO_MORE_TOOLS, "Active.")
    assert turn.response.message == lookups.unresolved_message({UNKNOWN: "none"}, "?")


def test_an_answer_about_another_device_still_says_which_code_failed():
    calls = plan(("get_device_qa_history", {"device_id": UNKNOWN}), ("get_device_qa_history", {"device_id": MON2}))
    turn, _ = ask(f"QA records of {UNKNOWN} and {MON2}?", Backend(), calls, NO_MORE_TOOLS, "Both inspections passed.")
    assert "Both inspections passed." in turn.response.message
    assert lookups.unresolved_message({UNKNOWN: "none"}, "?") in turn.response.message


@pytest.mark.parametrize("credential, down", [(False, ()), (True, ("/devices",))])
def test_a_failed_device_search_is_a_failed_lookup(credential, down):
    turn, _ = ask(f"History of {MON2}?", Backend(down=down), plan(("get_maintenance_history", {"device_id": MON2})),
                  NO_MORE_TOOLS, "No records.", credential=credential)
    assert turn.retrieval_failed and "No records." not in turn.response.message


# ---- tickets -----------------------------------------------------------------------------------------------
@both
def test_the_nurse_gets_no_claim_and_no_records(lang):
    backend = Backend()
    turn, llm = ask(ASK[lang], backend, NO_MORE_TOOLS, NONE[lang], **NURSE)
    assert turn.response.message == NOT_PERMITTED[lang]
    assert backend.requests == [] and llm.calls == [] and turn.tool_results == []
    assert turn.response.verification.checked is False and not turn.response.data_available


@both
def test_the_nurse_gets_no_claim_when_the_question_was_not_recognised(lang):
    reply = {"en": "No maintenance tickets were retrieved for the active hospital.", "ar": NONE["ar"]}[lang]
    turn, _ = ask({"en": "Anything I need to look at?", "ar": "هل من جديد؟"}[lang], Backend(), NO_MORE_TOOLS, reply, **NURSE)
    assert turn.response.message == NOT_PERMITTED[lang]


STOCK, DEVICE = lookups.STOCK_TOOLS, lookups.DEVICE_RECORD_TOOLS


@pytest.mark.parametrize("question, kind, arabic", [
    ("How many of the part Power cable are in stock?", STOCK, False), ("Which spare parts are out of stock?", STOCK, False),
    ("كم الكمية المتاحة من القطعة Power cable في المخزون؟", STOCK, True), ("ما قطع الغيار الناقصة؟", STOCK, True),
    (f"When is the next maintenance of device {MON2} due?", DEVICE, False), (f"Where is {MON2} located?", DEVICE, False),
    (f"ما موعد الصيانة القادمة للجهاز {MON2}؟", DEVICE, True), (f"ما حالة الجهاز {MON2}؟", DEVICE, True),
])
def test_a_role_without_the_lookup_is_told_so_and_never_that_nothing_exists(question, kind, arabic):
    backend = Backend()
    turn, llm = ask(question, backend, NO_MORE_TOOLS, "No such record was found.", **NURSE)
    assert turn.response.message == lookups.RECORDS_NOT_PERMITTED[kind][arabic]
    assert backend.requests == [] and len(llm.calls) == 1  # it chose no lookup, and was not asked to write a reply
    assert turn.response.verification.checked is False and not turn.response.data_available
    # the same question from someone with access still reaches the model and the records
    turn, llm = ask(question, backend, NO_MORE_TOOLS, "Reply.")
    assert len(llm.calls) == 2 and turn.response.message not in lookups.RECORDS_NOT_PERMITTED[kind]


@pytest.mark.parametrize("question", [
    "How should spare parts be stored?", "How do I check the maintenance status of IMD-1?", "كيف يتم تخزين قطع الغيار؟",
    "What causes a battery alarm?", "What is preventive maintenance?", "ما هي الصيانة الوقائية؟", "ما فائدة المعايرة؟",
])
def test_general_questions_are_not_taken_for_records(question):
    assert lookups.records_question(question) is None


def test_access_is_unchanged_a_nurse_context_is_offered_no_hospital_tool():
    registry = build_registry(BackendDataProvider(BASE, transport=httpx.MockTransport(Backend())))
    trusted = LocalContextIssuer().trusted(organization_id=ORG, correlation_id=CID, **NURSE)
    assert registry.usable_tools(trusted).isdisjoint(lookups.TICKET_TOOLS | {"search_devices", "get_maintenance_history"})
    backend = Backend()
    turn, _ = ask(f"History of {MON2}?", backend, plan(("get_maintenance_history", {"device_id": MON2})), NO_MORE_TOOLS,
                  "x", **NURSE)
    assert backend.requests == [] and turn.retrieval_failed
    assert {r.error_code.value for r in turn.tool_results} == {"PERMISSION_DENIED"}


@both
def test_an_open_ticket_question_is_looked_up_even_if_the_model_does_not(lang):
    backend = Backend()
    reply = {"en": f"There is 1 open ticket, for {MON1}, with high priority.",
             "ar": f"يوجد بلاغ مفتوح واحد للجهاز {MON1} بأولوية عالية."}[lang]
    turn, llm = ask(ASK[lang], backend, NO_MORE_TOOLS, reply)
    assert backend.paths() == ["/tickets"] and turn.tool_results[0].data["count"] == 1
    assert MON1 in llm.calls[-1]["prompt"] and turn.response.message.startswith(reply)
    assert turn.response.verification.outcome == {"en": O.PASS, "ar": O.REVIEW_REQUIRED}[lang]


@both
def test_a_denial_of_a_ticket_that_was_found_is_not_shown(lang):
    turn, _ = ask(ASK[lang], Backend(), plan(("get_open_tickets", {})), NO_MORE_TOOLS, NONE[lang])
    assert NONE[lang] not in turn.response.message
    if lang == "ar":
        lines = turn.response.message.split("\n")                       # the ticket itself, from the record
        assert lines[0] == lookups.TICKETS_FOUND_AR.format(count=1) and len(lines) == 2 and MON1 in lines[1]
        assert turn.response.verification.checked is False and turn.response.answer_type == "hospital_records"
    else:
        assert turn.response.verification.outcome == O.BLOCK


@both
def test_no_open_tickets_may_be_said_after_a_complete_empty_lookup(lang):
    turn, _ = ask(ASK[lang], Backend(tickets=[]), NO_MORE_TOOLS, NONE[lang])
    assert turn.response.message.startswith(NONE[lang])
    assert turn.response.verification.outcome == {"en": O.PASS, "ar": O.REVIEW_REQUIRED}[lang]  # Arabic is never PASS


@both
@pytest.mark.parametrize("call", [("search_tickets", {"query": "open"}), ("get_open_tickets", {"department": "Nowhere"})])
def test_an_incomplete_lookup_is_completed_before_answering(lang, call):
    backend = Backend()
    turn, _ = ask(ASK[lang], backend, plan(call), NO_MORE_TOOLS, NONE[lang])
    assert [r.tool_name for r in turn.tool_results][-1] == "get_open_tickets" and turn.tool_results[-1].data["count"] == 1
    assert NONE[lang] not in turn.response.message


@both
def test_an_incomplete_lookup_for_an_unrecognised_question_makes_no_claim(lang):
    turn, _ = ask("?" if lang == "en" else "؟ نعم", Backend(tickets=[]), plan(("search_tickets", {"query": "open"})),
                  NO_MORE_TOOLS, NONE[lang])
    assert turn.response.message == NOT_COMPLETE[lang]


@both
def test_a_failed_ticket_lookup_makes_no_claim(lang):
    alone, _ = ask(ASK[lang], Backend(down=("/tickets",)), NO_MORE_TOOLS, NONE[lang])
    assert alone.retrieval_failed and NONE[lang] not in alone.response.message
    mixed, _ = ask(ASK[lang], Backend(down=("/tickets",)), plan(("search_devices", {})), NO_MORE_TOOLS, NONE[lang])
    assert mixed.response.message == NOT_COMPLETE[lang]


# ---- wording ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("question, wanted", [
    ("Are there any tickets?", "get_open_tickets"), ("How many open tickets do we have?", "get_open_tickets"),
    ("List pending work orders", "get_open_tickets"), ("Show resolved tickets", "get_resolved_tickets"),
    ("هل توجد بلاغات مفتوحة؟", "get_open_tickets"), ("كم عدد التذاكر المفتوحة؟", "get_open_tickets"),
    ("اعرض طلبات الصيانة المعلقة", "get_open_tickets"), ("ما هي البلاغات المغلقة؟", "get_resolved_tickets"),
    ("How do I raise a ticket?", None), ("What is a ticket?", None), ("How do I open a ticket?", None),
    ("كيف أرفع بلاغ صيانة؟", None), ("كيفية إنشاء تذكرة", None), ("What devices do we have?", None),
    ("ما هي مواعيد الصيانة القادمة؟", None),
])
def test_ticket_questions_are_recognised(question, wanted):
    assert lookups.ticket_question(question) == wanted


@pytest.mark.parametrize("reply, denies", [
    (NONE["en"], True), (NONE["ar"], True), ("No maintenance tickets were retrieved for the active hospital.", True),
    ("I don't see any open tickets.", True), ("You have 0 open tickets.", True), ("Open tickets: none", True),
    ("There aren't any open tickets.", True), ("No open maintenance requests were found.", True),
    ("لا يوجد حالياً أي بلاغات مفتوحة.", True), ("ليس هناك تذاكر مفتوحة.", True), ("لم يتم العثور على بلاغات مفتوحة.", True),
    ("عدد البلاغات المفتوحة: 0", True), ("لا توجد طلبات صيانة معلقة.", True), ("لا تُوجَد أيّ بلاغاتٍ.", True),
    ("There are 10 open tickets.", False), ("There is 1 open ticket.", False), ("I have no information about tickets.", False),
    ("I cannot say whether there are any open tickets.", False), ("No tickets match 'battery'.", False),
    ("No devices are under maintenance.", False), ("يوجد بلاغ مفتوح واحد.", False), ("لا توجد معلومات عن البلاغات.", False),
    ("لا أستطيع تأكيد عدم وجود بلاغات مفتوحة.", False), ("لا توجد أجهزة تحت الصيانة.", False),
    *((m, False) for m in (*NOT_PERMITTED.values(), *NOT_COMPLETE.values())),
])
def test_replies_that_deny_tickets_are_recognised(reply, denies):
    assert lookups.denies_tickets(reply) is denies


@pytest.mark.parametrize("reply, every", [
    (NONE["ar"], True), ("لا توجد بلاغات مفتوحة أخرى.", False), (f"لا توجد بلاغات مفتوحة للجهاز {MON2}.", False),
    ("لا توجد بلاغات بأولوية حرجة.", False),
])
def test_only_an_unqualified_arabic_denial_contradicts_a_found_ticket(reply, every):
    assert lookups.denies_every_open_ticket_in_arabic(reply) is every
