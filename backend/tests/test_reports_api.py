"""POST /reports: who may issue which report, own scope only, figures equal to the database, numbering, audit,
prices hidden from technicians, Excel safety. PostgreSQL only (fixtures: tests/contract_scene.py)."""
import io
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.services import report_service
from tests.contract_scene import contracts  # noqa: F401
from tests.pdf_text import pages, text
from tests.parts_scene import stock  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API

STAFF_ONLY = ("maintenance_records", "preventive_schedule", "contracts")


def issue(client, headers, kind, fmt="pdf", language="en", **filters):
    return client.post(f"{API}/reports", headers=headers, json={"type": kind, "format": fmt, "language": language,
                                                                "timezone": "UTC", "filters": filters})


def ok(r):
    assert r.status_code == 200, r.text
    return r.content


def sheet(content, index=0):
    """(heading row as a dict of column numbers, data rows) of one sheet."""
    book = load_workbook(io.BytesIO(content))
    rows = [[c.value for c in row] for row in book.worksheets[index].iter_rows()]
    return rows


def table(content, first_heading, index=0):
    rows = sheet(content, index)
    at = next(i for i, row in enumerate(rows) if row[0] == first_heading)
    return rows[at], [r for r in rows[at + 1:] if any(v is not None for v in r)]


@pytest.fixture
def work(contracts, client):
    """Records in both hospitals, on different days, through the API."""
    h, d = contracts["h"], contracts["d"]
    kind = contracts["mtype"]("visit")
    now = datetime.now(timezone.utc)

    def record(device="icu", days=1, who="admin", description="Checked", **over):
        r = client.post(f"{API}/maintenance-records", headers=h[who], json={
            "device_id": d[device]["id"], "maintenance_type_id": over.pop("kind", kind), "description": description,
            "performed_at": (now - timedelta(days=days)).isoformat(), **over})
        assert r.status_code == 201, r.text
        return r.json()
    return dict(contracts, visit=record, kind=kind, now=now)


# ---- permissions and scope ----------------------------------------------------------------------------------------
def test_every_role_gets_only_its_own_reports(client, work):
    h, d = work["h"], work["d"]
    mine, c = work["visit"](), work["signed"]()
    for kind in STAFF_ONLY:
        assert [issue(client, h[w], kind).status_code for w in ("admin", "eng_h1", "tech_h1", "dept_icu")] == [200, 200, 200, 403], kind
    for kind, filters in (("maintenance_record", {"record_id": mine["id"]}), ("contract_performance", {"contract_id": c["id"]})):
        assert [issue(client, h[w], kind, **filters).status_code for w in ("admin", "eng_h1", "tech_h1", "eng_h2", "dept_icu")] == [
            200, 200, 200, 404, 403], kind
    assert [issue(client, h[w], "device_history", device_id=d["icu"]["id"]).status_code for w in ("tech_h1", "dept_icu", "eng_h2")] == [200, 200, 404]
    assert issue(client, h["dept_icu"], "device_history", device_id=d["lab"]["id"]).status_code == 404
    assert client.post(f"{API}/reports", json={"type": "tickets"}).status_code == 401


def test_a_report_never_crosses_the_hospital(client, work):
    h, d = work["h"], work["d"]
    work["visit"](description="Work in H1"), work["visit"](device="h2", description="Work in H2")
    all_rows = table(ok(issue(client, h["admin"], "maintenance_records", "xlsx")), "Performed at")[1]
    assert {r[5] for r in all_rows} == {"Work in H1", "Work in H2"}
    for who, expected in (("eng_h1", "Work in H1"), ("eng_h2", "Work in H2")):
        assert [r[5] for r in table(ok(issue(client, h[who], "maintenance_records", "xlsx")), "Performed at")[1]] == [expected]
    # another hospital's id: no rows, and its name is not revealed
    content = ok(issue(client, h["eng_h1"], "maintenance_records", hospital_id=work["world"]["h2"], device_id=d["h2"]["id"]))
    words = text(content)
    assert "No data" in words and "Work in H2" not in words and d["h2"]["name"] not in words


def test_department_users_see_their_own_requests_and_no_staff_names(client, work):
    h = work["h"]
    own = work["report"](h["dept_icu"], "icu", description="Reported by the ward").json()
    other = work["report"](h["admin"], "icu", description="Reported by someone else").json()
    client.post(f"{API}/tickets/{own['id']}/assignments", headers=h["admin"], json={"user_id": work["world"]["tech_id"]})
    name = work["sql"]("SELECT full_name FROM users WHERE id = :i", i=work["world"]["tech_id"])[0][0]
    for content in (ok(issue(client, h["dept_icu"], "tickets", "xlsx")), ok(issue(client, h["dept_icu"], "device_history", "xlsx", device_id=work["d"]["icu"]["id"]))):
        cells = " ".join(str(v) for row in sheet(content) for v in row if v is not None)
        assert own["number"] in cells and other["number"] not in cells and name not in cells
    assert len(table(ok(issue(client, h["eng_h1"], "tickets", "xlsx")), "Number")[1]) == 2


# ---- figures ---------------------------------------------------------------------------------------------------------
def test_record_totals_match_the_database(client, work):
    h, sql = work["h"], work["sql"]
    for days in (1, 5, 5, 40):
        work["visit"](days=days)
    work["visit"](device="lab", days=2)
    today = work["now"].date()
    window = {"date_from": str(today - timedelta(days=5)), "date_to": str(today)}
    rows = table(ok(issue(client, h["admin"], "maintenance_records", "xlsx", **window)), "Performed at")[1]
    expected = sql("SELECT count(*) FROM maintenance_records WHERE organization_id = :o AND performed_at >= CAST(:a AS timestamptz)",
                   o=work["world"]["org"], a=f"{window['date_from']} 00:00:00+00")[0][0]
    assert len(rows) == expected == 4
    assert sql("SELECT row_count FROM issued_reports ORDER BY created_at DESC LIMIT 1")[0][0] == 4
    first = " ".join(pages(ok(issue(client, h["admin"], "maintenance_records", **window))))
    assert "Records 4" in first and "Devices 2" in first
    one = table(ok(issue(client, h["admin"], "maintenance_records", "xlsx", date_from=window["date_from"], date_to=window["date_from"])), "Performed at")[1]
    assert len(one) == 2  # both ends of the period are included
    assert len(table(ok(issue(client, h["admin"], "maintenance_records", "xlsx", device_id=work["d"]["lab"]["id"])), "Performed at")[1]) == 1


def test_search_finds_what_the_page_finds(client, work):
    h = work["h"]
    t = work["report"](h["dept_icu"], "icu").json()
    work["sql"]("UPDATE maintenance_tickets SET created_at = :a WHERE id = :t", a=work["now"] - timedelta(hours=1), t=t["id"])
    work["visit"](description="100% cleaned"), work["visit"](device="lab", description="Calibrated", ticket_id=None)
    linked = work["visit"](description="Linked", days=0, ticket_id=t["id"])
    assert linked["ticket_number"] == t["number"]

    def found(term):
        rows = [r for r in table(ok(issue(client, h["admin"], "maintenance_records", "xlsx", search=term)), "Performed at")[1] if len(r) > 5]
        return {r[5] for r in rows}
    assert found("100%") == {"100% cleaned"} and found(t["number"]) == {"Linked"} and found("calibr") == {"Calibrated"}
    assert found(work["d"]["lab"]["device_code"]) == {"Calibrated"} and found("%") == {"100% cleaned"}


def test_schedule_report_states_and_compliance(client, work):
    h, d, sql = work["h"], work["d"], work["sql"]
    existing = sql("SELECT id::text FROM maintenance_types WHERE lower(name) = 'preventive'")
    prev = existing[0][0] if existing else client.post(f"{API}/maintenance-types", headers=h["admin"], json={"name": "preventive"}).json()["id"]
    try:
        for device, offset in (("icu", 5), ("lab", 60)):
            r = client.post(f"{API}/maintenance-schedules", headers=h["admin"], json={
                "device_id": d[device]["id"], "maintenance_type_id": prev, "frequency_days": 90, "next_due_date": work["day"](offset)})
            assert r.status_code == 201, r.text
        sql("UPDATE maintenance_schedules SET next_due_date = current_date - 7 WHERE device_id = :d", d=d["icu"]["id"])
        head, rows = table(ok(issue(client, h["eng_h1"], "preventive_schedule", "xlsx")), "Device")
        assert {(r[1], r[7], r[8]) for r in rows} == {(d["icu"]["device_code"], 7, "Overdue"), (d["lab"]["device_code"], None, "Upcoming")}
        for state, count in (("overdue", 1), ("upcoming", 1), ("active", 2)):
            assert len(table(ok(issue(client, h["eng_h1"], "preventive_schedule", "xlsx", schedule_state=state)), "Device")[1]) == count, state
        api = client.get(f"{API}/analytics/maintenance", headers=h["eng_h1"]).json()["preventive_compliance"]
        words = text(ok(issue(client, h["eng_h1"], "preventive_schedule")))
        assert api["compliance_rate_pct"] == 50.0 and "Compliance 50.0%" in words
        assert f"Overdue devices {api['counts']['overdue']}" in words
        assert "No data" in text(ok(issue(client, h["eng_h1"], "preventive_schedule", schedule_state="inactive")))
    finally:
        sql("DELETE FROM maintenance_schedules WHERE organization_id = :o", o=work["world"]["org"])
        if not existing:
            sql("DELETE FROM maintenance_records WHERE maintenance_type_id = :t", t=prev)
            sql("DELETE FROM maintenance_types WHERE id = :t", t=prev)


def test_performance_report_equals_the_api(client, work):
    h, sql = work["h"], work["sql"]
    c = work["signed"](start=-182, end=182)
    for days in (50, 20):
        t = work["report"](h["dept_icu"], "icu").json()["id"]
        start = work["now"] - timedelta(days=days)
        sql("UPDATE maintenance_tickets SET created_at = :a WHERE id = :t", a=start, t=t)
        if days == 50:
            work["visit"](contract_id=c["id"], ticket_id=t, days=0, performed_at=(start + timedelta(hours=2)).isoformat())
    api = client.get(f"{API}/maintenance-contracts/{c['id']}/performance", headers=h["tech_h1"]).json()
    words = text(ok(issue(client, h["tech_h1"], "contract_performance", contract_id=c["id"])))
    assert api["faults"] == 2 and api["response"]["average_hours"] == 2.0
    assert f"Faults reported {api['faults']}" in words and f"Faults visited {api['faults_visited']}" in words
    assert "Report to first visit 4 h 2 h 1 1" in words
    assert "250,000" not in words and "250000" not in words


# ---- prices ------------------------------------------------------------------------------------------------------------
def test_technicians_get_no_prices(client, work):
    h = work["h"]
    work["signed"]()
    for who, sees in (("eng_h1", True), ("tech_h1", False)):
        assert ("250,000.50" in text(ok(issue(client, h[who], "contracts")))) is sees
        head, rows = table(ok(issue(client, h[who], "contracts", "xlsx")), "Number")
        assert ("Value" in head) is sees and (any(isinstance(v, (float, Decimal)) for v in rows[0])) is sees


def test_contract_list_and_ending_soon(client, work):
    h = work["h"]
    a, b, draft = work["signed"](end=5), work["signed"](end=300, devices=("lab",)), work["contract"]()
    rows = table(ok(issue(client, h["admin"], "contracts", "xlsx")), "Number")[1]
    assert {r[0] for r in rows} == {a["contract_number"], b["contract_number"], draft["contract_number"]}
    content = ok(issue(client, h["admin"], "contracts", "xlsx", contract_status=["expiring_soon"]))
    rows = table(content, "Number")[1]
    assert [(r[0], r[7]) for r in rows] == [(a["contract_number"], 5)]
    assert sheet(content)[1][0] == "Contracts ending soon"


# ---- the service report --------------------------------------------------------------------------------------------------
def test_service_report_prints_the_whole_text_and_the_parts(client, work, stock):
    h = work["h"]
    part = stock["part"]()
    stock["stock_row"](part["id"])
    long_text = "Start. " + "Checked every connector and cable. " * 60 + "THE-END"
    r = work["visit"](description=long_text[:2000] if len(long_text) > 5000 else long_text, parts=[{"part_id": part["id"], "quantity": 2}])
    words = text(ok(issue(client, h["tech_h1"], "maintenance_record", record_id=r["id"])))
    assert "THE-END" in words and part["part_number"] in words and "Received by department" in words
    ar = issue(client, h["tech_h1"], "maintenance_record", language="ar", record_id=r["id"])
    assert len(pages(ok(ar))) >= 1


# ---- numbers, audit, refusals ------------------------------------------------------------------------------------------------
def test_each_report_has_its_own_number_and_one_audit_row(client, work, monkeypatch):
    h, sql = work["h"], work["sql"]
    replies = [issue(client, h["eng_h1"], "tickets", fmt) for fmt in ("pdf", "xlsx", "pdf")]
    numbers = [r.headers["X-Report-Number"] for r in replies]
    assert len(set(numbers)) == 3 and all(n.startswith(f"RPT-{work['now'].year}-") for n in numbers)
    assert numbers[0] in text(replies[0].content) and f'{numbers[1]}.xlsx' in replies[1].headers["Content-Disposition"]
    audit = sql("SELECT new_values->>'report_number', action::text FROM audit_logs WHERE table_name = 'issued_reports' "
                "AND organization_id = :o", o=work["world"]["org"])
    assert sorted(a[0] for a in audit) == sorted(numbers)

    def broken(report):
        raise RuntimeError("drawing failed")
    monkeypatch.setattr(report_service, "report_pdf", broken)
    with pytest.raises(RuntimeError):
        issue(client, h["eng_h1"], "tickets")
    assert sql("SELECT count(*) FROM issued_reports WHERE organization_id = :o", o=work["world"]["org"])[0][0] == 3


def test_empty_reports_say_so_in_both_languages(client, work):
    assert "No data" in text(ok(issue(client, work["h"]["eng_h1"], "contracts", search="nothing-like-this")))
    rows = sheet(ok(issue(client, work["h"]["eng_h1"], "contracts", "xlsx", "ar", search="nothing-like-this")))
    assert rows[-1][0] == "لا توجد بيانات"


def test_too_many_rows_are_refused_not_cut(client, work, monkeypatch):
    work["visit"](), work["visit"](days=2)
    monkeypatch.setitem(report_service.MAX_ROWS, "pdf", 1)
    r = issue(client, work["h"]["admin"], "maintenance_records")
    assert r.status_code == 422 and r.json()["error"]["code"] == "report_too_large"
    assert r.json()["error"]["details"] == [{"rows": 2, "limit": 1}]


def test_bad_requests(client, work):
    h = work["h"]["admin"]
    for kind, filters in (("maintenance_record", {}), ("tickets", {"record_id": str(uuid.uuid4())}), ("tickets", {"ticket_status": ["nope"]}),
                          ("tickets", {"date_from": "2026-02-02", "date_to": "2026-02-01"}), ("salaries", {}), ("tickets", {"x": 1})):
        assert issue(client, h, kind, **filters).status_code == 422, (kind, filters)
    assert client.post(f"{API}/reports", headers=h, json={"type": "tickets", "timezone": "Mars/Base"}).status_code == 422
    assert issue(client, h, "device_history", device_id=str(uuid.uuid4())).status_code == 404


def test_excel_text_is_never_a_formula(client, work):
    work["visit"](description='=HYPERLINK("http://evil.test","x")')
    book = load_workbook(io.BytesIO(ok(issue(client, work["h"]["admin"], "maintenance_records", "xlsx"))))
    cells = [c for row in book.worksheets[0].iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("=")]
    assert len(cells) == 1 and cells[0].data_type == "s"
