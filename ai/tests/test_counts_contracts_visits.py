"""
Three answers seen in the live check of 2026-12-26 (ai/agents/chatbot/lookups.py, agent.py, ai/grounding/grounder.py):

- "How many devices do we have?": the model made no lookup and said the number is not available;
- a contract question: "No contract named ... was found", although no contract lookup exists;
- a correct maintenance history of two visits was withheld as if it contradicted itself.

Through the real agent, ToolSession, authorization and fact check, with synthetic records and a scripted model.

Run with:
    python -m pytest ai/tests/test_counts_contracts_visits.py -v
"""
import pytest

from ai.agents.chatbot import lookups
from ai.models.verification import VerificationOutcome as O
from ai.tests.test_backend_data_provider import DEV1, DEV2, H2, device
from ai.tests.test_chatbot_lookups import MON1, MON2, MONITORS, NURSE, Backend, ask
from ai.tests.test_http_service import NO_MORE_TOOLS, plan
from ai.tests.test_maintenance_history import Records, done

both = pytest.mark.parametrize("lang", ["en", "ar"])
COUNT = {"en": "How many devices do we have?", "ar": "كم عدد الأجهزة لدينا؟"}
TWO = {"en": "We have 2 devices in total.", "ar": "لدينا جهازان: العدد 2."}
NOT_LOOKED_UP = "No tool was called to retrieve device counts, so the number of devices is not available."


# ---- the number of devices ---------------------------------------------------------------------------------
@both
def test_the_devices_are_counted_even_if_the_model_makes_no_lookup(lang):
    turn, llm = ask(COUNT[lang], Backend(), NO_MORE_TOOLS, TWO[lang])
    assert [r.tool_name for r in turn.tool_results] == [lookups.DEVICE_COUNT] and turn.response.data_available
    assert '"total": 2' in llm.calls[-1]["prompt"] or "2" in str(turn.tool_results[0].data["result"])
    assert turn.response.verification.outcome == {"en": O.PASS, "ar": O.REVIEW_REQUIRED}[lang]


def test_a_wrong_number_is_still_withheld():
    turn, _ = ask(COUNT["en"], Backend(), NO_MORE_TOOLS, "We have 7 devices in total.")
    assert turn.response.verification.outcome != O.PASS


def test_the_model_s_own_lookup_is_not_repeated():
    for call in ((lookups.DEVICE_COUNT, {}), ("search_devices", {})):
        turn, _ = ask(COUNT["en"], Backend(), plan(call), NO_MORE_TOOLS, TWO["en"])
        assert [r.tool_name for r in turn.tool_results] == [call[0]]


def test_only_devices_of_the_user_s_hospital_are_counted():
    turn, _ = ask(COUNT["en"], Backend(devices=[*MONITORS, device("3" * 8 + "-3333-4333-8333-" + "3" * 12, H2)]), NO_MORE_TOOLS, TWO["en"])
    assert turn.response.verification.outcome == O.PASS


@both
def test_without_permission_or_data_no_number_is_given(lang):
    backend = Backend()
    turn, _ = ask(COUNT[lang], backend, NO_MORE_TOOLS, NOT_LOOKED_UP, **NURSE)
    assert turn.response.message == lookups.RECORDS_NOT_PERMITTED[lookups.DEVICE_RECORD_TOOLS][lang == "ar"]
    assert backend.requests == []
    turn, _ = ask(COUNT[lang], Backend(down=("/devices",)), NO_MORE_TOOLS, NOT_LOOKED_UP)
    assert turn.retrieval_failed and turn.response.message != NOT_LOOKED_UP


@pytest.mark.parametrize("question, wanted", [
    (COUNT["en"], True), ("How many medical devices are there?", True), ("What is the total number of devices?", True),
    ("What's the number of our devices?", True), ("how many devices are registered in the system", True),
    ("Hi, how many devices are in our hospital?", True), ("Total number of medical equipment", True),
    (COUNT["ar"], True), ("كم جهاز لدينا؟", True), ("ما عدد الأجهزة الطبية؟", True), ("ما هو إجمالي عدد الأجهزة في المستشفى؟", True),
    ("كم جهازًا طبيًا يوجد عندنا؟", True), ("عدد الأجهزة المسجلة في النظام", True),
    ("How many devices are under maintenance?", False), ("How many devices are in the ICU?", False),
    ("How many ventilators do we have?", False), ("How many devices need calibration?", False), ("Which devices do we have?", False),
    ("كم عدد الأجهزة المعطلة؟", False), ("كم عدد الأجهزة في قسم العناية المركزة؟", False), ("كم عدد البلاغات المفتوحة؟", False),
])
def test_only_a_question_about_all_devices_is_taken_for_the_count(question, wanted):
    assert lookups.device_count_question(question) is wanted


# ---- contracts ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("question, arabic", [
    ("What is the value of contract DEMO-LIVE-2026-01?", False), ("When does contract DEMO-LIVE-2026-01 end?", False),
    ("Does contract ABC-1 exist?", False), ("How many contracts do we have?", False), ("Which contracts expire this month?", False),
    ("Is DEMO-MON-01 under a contract?", False), ("When does the maintenance contract end?", False),
    ("ما قيمة العقد DEMO-LIVE-2026-01؟", True), ("متى ينتهي عقد الصيانة؟", True), ("كم عقد صيانة لدينا؟", True),
    ("ما تاريخ انتهاء العقد؟", True),
])
@pytest.mark.parametrize("context", [{}, NURSE])
def test_a_contract_is_never_said_to_be_missing(question, arabic, context):
    backend = Backend()
    turn, llm = ask(question, backend, NO_MORE_TOOLS, "No contract named 'DEMO-LIVE-2026-01' was found.", **context)
    assert turn.response.message == (lookups.CONTRACTS_NOT_READ_AR if arabic else lookups.CONTRACTS_NOT_READ)
    assert backend.requests == [] and llm.calls == []
    assert not turn.response.data_available and turn.response.verification.checked is False


@pytest.mark.parametrize("question", [
    "What is a maintenance contract?", "What should a service contract include?", "What types of service contracts are there?",
    "What is the difference between a full service contract and in-house maintenance?", "Why do we need a maintenance contract?",
    "ما هو عقد الصيانة؟", "ما الفرق بين عقد الصيانة الشامل والجزئي؟", "كيف أكتب عقد صيانة؟", "What devices do we have?",
    f"Show the maintenance history of {MON1}", "ما سجل الصيانة؟",
])
def test_general_questions_about_contracts_are_still_answered(question):
    assert not lookups.contract_question(question)


# ---- two visits are not a contradiction --------------------------------------------------------------------
def of_mon1(row):
    return {**row, "device": {**row["device"], "id": DEV1, "device_code": MON1}}


HISTORY = Records([done("corrective", "2026-12-25", of_mon1), done("corrective", "2026-12-24", of_mon1)])
LIST = (f"The maintenance history of {MON1} includes two entries:\n"
        f"- Inspected {MON1}, performed on 2026-12-24.\n- Replaced the battery of {MON1}, performed on {{}}.")
# the model passes the code itself, or finds the device first and passes its id
PATHS = {"code": [plan(("get_maintenance_history", {"device_id": MON1})), NO_MORE_TOOLS],
         "id": [plan(("search_devices", {"query": MON1})), plan(("get_maintenance_history", {"device_id": DEV1}))]}
paths = pytest.mark.parametrize("path", PATHS)


def outcome(path, reply, backend=HISTORY):
    turn, _ = ask(f"Show the maintenance history of {MON1}", backend, *PATHS[path], reply)
    return turn.response.verification.outcome, turn.response.message


@paths
@pytest.mark.parametrize("time", ["", " at 15:25:34"])
def test_a_correct_history_of_two_visits_is_shown(path, time):
    reply = LIST.format("2026-12-25" + time)
    assert outcome(path, reply) == (O.PASS, reply)


@paths
@pytest.mark.parametrize("reply", [
    LIST.format("2026-12-20"),                                                                       # a date no visit has
    f"The last maintenance of {MON1} was performed on 2026-12-24. The last maintenance of {MON1} was performed on 2026-12-25.",
    f"The last maintenance of {MON1}:\n- {MON1} maintenance was performed on 2026-12-24.\n- {MON1} maintenance was performed on 2026-12-25.",
    f"{MON1} is active. {MON1} is out of service.",                                                  # one fact, two values
    f"The maintenance of {MON1} was performed on 2026-11-02.",
])
def test_false_or_contradictory_answers_are_still_withheld(path, reply):
    result, message = outcome(path, reply)
    assert result == O.BLOCK and message != reply


@paths
def test_the_date_of_another_device_is_not_accepted(path):
    records = Records([done("corrective", "2026-12-25", of_mon1), done("corrective", "2026-12-24")])  # 12-24 is MON2's
    assert outcome(path, LIST.format("2026-12-25"), records)[0] != O.PASS


def test_records_found_by_id_name_the_device():
    turn, _ = ask(f"Show the maintenance history of {MON1}", HISTORY, *PATHS["id"], "Done.")
    assert {r["device_code"] for r in turn.tool_results[-1].data["items"]} == {MON1}
    turn, _ = ask("?", HISTORY, plan(("get_maintenance_history", {"device_id": DEV2})), NO_MORE_TOOLS, "Done.")
    assert turn.tool_results[0].tool_name == "get_maintenance_history"  # no search, no code to add
