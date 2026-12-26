"""
"This device had no earlier maintenance" must be true (ai/agents/chatbot/lookups.py, agent.py, backend_provider.py).

Through the real agent, ToolSession, authorization and BackendDataProvider, with the synthetic backend of
test_chatbot_lookups.py. The model is scripted, including the false sentence seen in the live check of 2026-12-26.

Run with:
    python -m pytest ai/tests/test_maintenance_history.py -v
"""
import httpx
import pytest

from ai.agents.chatbot import lookups
from ai.models.verification import VerificationOutcome as O
from ai.tests.test_backend_data_provider import DEV1, DEV2, H1, H2, device, provider, record, schedule
from ai.tests.test_chatbot_lookups import MON1, MON2, MONITORS, NURSE, Backend, ask, of_mon2
from ai.tests.test_http_service import NO_MORE_TOOLS, plan

NEXT = {"en": f"When is the next maintenance of {MON2}?", "ar": f"ما موعد الصيانة القادمة للجهاز {MON2}؟"}
LAST = {"en": f"When was the last maintenance of {MON2}?", "ar": f"متى كانت آخر صيانة للجهاز {MON2}؟"}
DUE = {"en": f"The next maintenance of {MON2} is due on 2026-12-31.", "ar": f"الصيانة القادمة للجهاز {MON2} هي في 2026-12-31."}
SEEN_LIVE = {"en": "There is no date for the last maintenance performed.", "ar": "لا يوجد تاريخ لآخر صيانة منفذة."}
DONE = {"en": f"The last maintenance of {MON2} was performed on 2026-12-24.", "ar": f"آخر صيانة للجهاز {MON2} كانت في 2026-12-24."}
SHOWN = {"en": f"The last recorded maintenance of device {MON2} was performed on 2026-12-24.",
         "ar": f"آخر صيانة مسجلة للجهاز {MON2} كانت بتاريخ 2026-12-24."}
both = pytest.mark.parametrize("lang", ["en", "ar"])


def done(kind="preventive", day="2026-12-24", of=of_mon2):
    return of({**record(kind), "performed_at": f"{day}T15:25:34+00:00"})


class Records(Backend):
    """MON2 has a schedule whose `last_performed_date` is empty: no work was linked to it."""

    def __init__(self, records=(), **kw):
        super().__init__(**kw)
        self.records = list(records)

    def __call__(self, request):
        path, query = request.url.path[len("/api/v1"):], request.url.params
        answer = super().__call__(request)
        if answer.status_code != 200:
            return answer
        if path == "/maintenance-records":
            return self._ok([r for r in self.records if r["device"]["id"] == query["device_id"]])
        if path.endswith("/maintenance-schedules"):
            return self._ok([of_mon2({**schedule(due="2026-12-31"), "last_performed_date": None})] if DEV2 in path else [])
        return answer


def next_plan():
    return plan(("get_next_maintenance", {"device_id": MON2}))


def tools(turn):
    return [r.tool_name for r in turn.tool_results]


# ---- the false sentence ------------------------------------------------------------------------------------
@both
def test_the_model_is_not_shown_the_empty_field(lang):
    turn, llm = ask(NEXT[lang], Records([done()]), next_plan(), NO_MORE_TOOLS, DUE[lang])
    assert "next_due_date" in llm.calls[-1]["prompt"] and "last_performed_date" not in llm.calls[-1]["prompt"]
    assert turn.response.message == DUE[lang] and lookups.LAST_MAINTENANCE not in tools(turn)


def test_a_recorded_last_date_is_still_shown():
    _, llm = ask(NEXT["en"], Backend(), next_plan(), NO_MORE_TOOLS, DUE["en"])
    assert '"last_performed_date":"2026-09-01"' in llm.calls[-1]["prompt"].replace(": ", ":")


@both
def test_a_denial_is_checked_and_the_model_answers_again_from_the_record(lang):
    backend = Records([done("corrective", "2026-11-02"), done()])
    turn, llm = ask(NEXT[lang], backend, next_plan(), NO_MORE_TOOLS, f"{DUE[lang]}\n{SEEN_LIVE[lang]}",
                    f"{DUE[lang]}\n{DONE[lang]}")
    assert turn.response.message == f"{DUE[lang]}\n{DONE[lang]}"
    assert tools(turn) == ["search_devices", "get_next_maintenance", lookups.LAST_MAINTENANCE]
    assert dict(backend.requests[-1][1])["device_id"] == DEV2 and "2026-12-24" in llm.calls[-1]["prompt"]


@both
def test_a_model_that_repeats_the_denial_is_corrected_from_the_record(lang):
    wrong = f"{DUE[lang]}\n{SEEN_LIVE[lang]}"
    turn, _ = ask(NEXT[lang], Records([done()]), next_plan(), NO_MORE_TOOLS, wrong, wrong)
    assert turn.response.message == f"{DUE[lang]}\n{SHOWN[lang]}"


@both
def test_a_record_already_looked_up_is_not_denied(lang):
    turn, llm = ask(LAST[lang], Records([done()]), plan(("get_last_maintenance", {"device_id": MON2})), NO_MORE_TOOLS,
                    SEEN_LIVE[lang])
    assert turn.response.message == SHOWN[lang] and tools(turn) == ["search_devices", lookups.LAST_MAINTENANCE]


@both
def test_a_question_about_the_last_maintenance_answered_from_the_schedule_only(lang):
    turn, _ = ask(LAST[lang], Records([done()]), next_plan(), NO_MORE_TOOLS, SEEN_LIVE[lang], DONE[lang])
    assert turn.response.message == DONE[lang]


# ---- a history that is really empty ------------------------------------------------------------------------
@both
def test_a_true_denial_stays_after_one_lookup(lang):
    text = f"{DUE[lang]}\n{SEEN_LIVE[lang]}"
    turn, _ = ask(NEXT[lang], Records([]), next_plan(), NO_MORE_TOOLS, text)
    assert turn.response.message == text and tools(turn)[-1] == lookups.LAST_MAINTENANCE


CALLED_A_TICKET = {"en": "No maintenance ticket was found for this device.", "ar": "لم يتم العثور على بلاغ صيانة لهذا الجهاز."}


@both
def test_missing_records_that_the_model_calls_tickets(lang):  # seen with the real model on 2026-12-26
    turn, _ = ask(LAST[lang], Records([]), plan(("get_last_maintenance", {"device_id": MON2})), NO_MORE_TOOLS, CALLED_A_TICKET[lang])
    assert turn.response.message == {"en": f"No maintenance records are registered in IMedora for device {MON2}.",
                                     "ar": f"لا توجد سجلات صيانة مسجلة في IMedora للجهاز {MON2}."}[lang]


@both
def test_a_ticket_denial_stays_unproven_without_an_empty_history(lang):
    for question, backend, wanted in ((LAST[lang], Records([done()]), "get_last_maintenance"), (NEXT[lang], Records([]), "get_next_maintenance")):
        turn, _ = ask(question, backend, plan((wanted, {"device_id": MON2})), NO_MORE_TOOLS, CALLED_A_TICKET[lang], CALLED_A_TICKET[lang])
        assert turn.response.message == {"en": lookups.TICKETS_NOT_COMPLETE, "ar": lookups.TICKETS_NOT_COMPLETE_AR}[lang]


@both
def test_another_devices_record_is_never_used(lang):
    text = f"{DUE[lang]}\n{SEEN_LIVE[lang]}"
    backend = Records([done(of=lambda r: r)])  # DEV1 (MON1) was maintained, MON2 was not
    turn, _ = ask(NEXT[lang], backend, next_plan(), NO_MORE_TOOLS, text)
    assert turn.response.message == text
    assert {q["device_id"] for p, q in backend.requests if p == "/maintenance-records"} == {DEV2}


# ---- only one kind is denied -------------------------------------------------------------------------------
@pytest.mark.parametrize("records, stays", [([done("preventive")], True), ([done("preventive"), done("corrective", "2026-10-05")], False)])
@pytest.mark.parametrize("question, denial, shown", [
    (LAST["en"], "There are no corrective maintenance records.",
     f"The last recorded corrective maintenance of device {MON2} was performed on 2026-10-05."),
    (LAST["ar"], "لا توجد صيانة تصحيحية مسجلة.", f"آخر صيانة تصحيحية مسجلة للجهاز {MON2} كانت بتاريخ 2026-10-05.")])
def test_a_denial_of_one_kind_needs_the_whole_history(records, stays, question, denial, shown):
    turn, _ = ask(question, Records(records), plan(("get_last_maintenance", {"device_id": MON2})), NO_MORE_TOOLS, denial, denial)
    assert tools(turn)[-1] == lookups.MAINTENANCE_HISTORY
    assert turn.response.message == (denial if stays else shown)


# ---- authorization and hospital isolation ------------------------------------------------------------------
@both
def test_records_that_could_not_be_read_are_not_denied(lang):
    turn, _ = ask(NEXT[lang], Records([done()], down=("/maintenance-records",)), next_plan(), NO_MORE_TOOLS,
                  f"{DUE[lang]}\n{SEEN_LIVE[lang]}")
    text = {"en": lookups.MAINTENANCE_NOT_CHECKED.format(device=f"device {MON2}"),
            "ar": lookups.MAINTENANCE_NOT_CHECKED_AR.format(device=f"للجهاز {MON2}")}[lang]
    assert turn.response.message == f"{DUE[lang]}\n{text}"


@both
def test_a_record_of_another_hospital_is_neither_used_nor_mentioned(lang):
    foreign = {**done(), "hospital_id": H2}  # a backend that would leak it: the tool session still drops it
    turn, llm = ask(NEXT[lang], Records([foreign]), next_plan(), NO_MORE_TOOLS, f"{DUE[lang]}\n{SEEN_LIVE[lang]}",
                    f"{DUE[lang]}\n{SEEN_LIVE[lang]}")
    assert "2026-12-24" not in turn.response.message and all("2026-12-24" not in c["prompt"] for c in llm.calls)


@both
def test_a_user_without_maintenance_access_causes_no_lookup(lang):
    backend = Records([done()])
    turn, _ = ask(LAST[lang], backend, plan(("get_last_maintenance", {"device_id": MON2})), NO_MORE_TOOLS, SEEN_LIVE[lang],
                  SEEN_LIVE[lang], **NURSE)
    assert backend.requests == [] and "2026-12-24" not in turn.response.message


# ---- QVL is unchanged --------------------------------------------------------------------------------------
def test_the_corrected_reply_is_judged_like_any_other():
    wrong = SEEN_LIVE["ar"]
    turn, _ = ask(LAST["ar"], Records([done()]), next_plan(), NO_MORE_TOOLS, wrong, wrong)
    v = turn.response.verification
    assert (v.outcome, v.checked, v.rule_ids) == (O.REVIEW_REQUIRED, False, ["QVL-GRD-010"])  # Arabic is never "verified"
    turn, _ = ask(LAST["en"], Records([done()]), next_plan(), NO_MORE_TOOLS, SEEN_LIVE["en"],
                  f"The last maintenance of {MON2} was performed on 2026-12-20.")
    assert turn.response.verification.outcome != O.PASS  # a wrong date is still found


# ---- records of the hospital's own types --------------------------------------------------------------------
def test_a_record_of_another_type_is_not_lost():
    rows = [record("Calibration"), record("preventive")]
    p, _ = provider(lambda r: httpx.Response(200, json=Backend._ok(rows).json()) if r.url.path.endswith("/maintenance-records") else None)
    events = p.get_maintenance_history(DEV1)
    assert sorted((e.maintenance_type or "", e.type_name) for e in events) == [("", "Calibration"), ("preventive", None)]
    assert [e.maintenance_type for e in p.get_maintenance_history(DEV1, maintenance_type="preventive")] == ["preventive"]
    assert p.get_corrective_maintenance_history(DEV1) == []
    assert p.get_maintenance_statistics(H1) == {"total": 2, "preventive": 1, "corrective": 0, "other_types": 1}


@both
def test_a_device_with_only_another_type_has_a_history(lang):
    turn, llm = ask(LAST[lang], Records([done("Calibration")]), plan(("get_last_maintenance", {"device_id": MON2})),
                    NO_MORE_TOOLS, DONE[lang])
    assert turn.tool_results[-1].data["found"] is True and "Calibration" in llm.calls[-1]["prompt"]


# ---- wording -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    SEEN_LIVE["en"], SEEN_LIVE["ar"], "The last maintenance date is not available.", "It has never been serviced.",
    f"There are no maintenance records for {MON2}.", f"{MON2} has no previous maintenance.", "No past maintenance was found.",
    "Maintenance has not been performed on this device.", "The device has no maintenance history.",
    f"The next maintenance of {MON2} is due on 2026-12-31, and there is no record of a previous maintenance.",
    "There is no last performed date for maintenance on record.",
    "لا توجد سجلات صيانة سابقة لهذا الجهاز.", "لم يتم إجراء أي صيانة سابقة.", "تاريخ آخر صيانة غير متوفر.",
    "لم يخضع الجهاز لأي صيانة من قبل.", "آخر صيانة غير مسجلة.", "ليس لدى الجهاز صيانة سابقة.",
    f"موعد الصيانة القادمة هو 2026-12-31، ولا يوجد تاريخ لآخر صيانة."])
def test_denials_are_recognised(text):
    assert len(lookups.maintenance_denials(text)) == 1, text


@pytest.mark.parametrize("text", [
    DUE["en"], DUE["ar"], DONE["en"], DONE["ar"], "No maintenance is scheduled.", "There is no upcoming maintenance.",
    "No devices are under maintenance.", "There are no open maintenance tickets.", "No maintenance was done since 2026-11-01.",
    "The device is not under maintenance.", "There is no maintenance contract.", "No maintenance is overdue.",
    "The last maintenance was performed on 2026-12-24 by Demo Technician.", "",
    "لا توجد صيانة قادمة.", "لا توجد أجهزة تحت الصيانة.", "لا توجد بلاغات صيانة مفتوحة.", "لا يوجد عقد صيانة للجهاز.",
    "لا توجد صيانة متأخرة.", "لم تتم أي صيانة منذ 2026-11-01.", "الجهاز تحت الصيانة وغير متاح."])
def test_other_statements_are_left_alone(text):
    assert lookups.maintenance_denials(text) == [], text


def test_two_devices_are_told_apart():
    rows = [done(of=lambda r: {**r, "device": {**r["device"], "device_code": MON1}})]
    reply = f"{MON1} was maintained on 2026-12-24. {MON2} has no previous maintenance."
    turn, _ = ask(f"Compare the last maintenance of {MON1} and {MON2}.", Records(rows),
                  plan(("get_last_maintenance", {"device_id": MON1}), ("get_last_maintenance", {"device_id": MON2})),
                  NO_MORE_TOOLS, reply)
    assert turn.response.message == reply
    assert MONITORS[0]["id"] == DEV1 and device(DEV1)["id"] == DEV1
