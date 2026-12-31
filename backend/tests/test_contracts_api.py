"""Maintenance contracts: roles, prices hidden from technicians, hospital isolation, status limits, devices,
signing and locking, amendments, visits, performance, documents, history, reminders. PostgreSQL only."""
import json
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.contract_status import ContractStatus, contract_status, status_sql
from app.core.database import get_session_factory
from app.models import MaintenanceContract
from app.services.reminder_service import ReminderService
from tests.contract_scene import contracts  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_b13_api import inbox, pdf
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API, auth

URL = f"{API}/maintenance-contracts"


def code(r, status, name=None):
    assert r.status_code == status, r.text
    if name:
        assert r.json()["error"]["code"] == name, r.text
    return r


# ---- roles, scope, prices ----------------------------------------------------------------------------------
def test_roles_and_hospital_isolation(client, contracts, world):
    h = contracts["h"]
    c = contracts["contract"](headers=h["eng_h1"])
    assert (c["status"], c["device_count"], c["currency"], c["value"]) == ("draft", 1, "EGP", "250000.50")
    one = f"{URL}/{c['id']}"
    for who, status in (("admin", 200), ("eng_h1", 200), ("tech_h1", 200), ("eng_h2", 404), ("tech_h2", 404), ("dept_icu", 403)):
        for path in ("", "/devices", "/performance", "/history", "/amendments"):
            assert client.get(one + path, headers=h[who]).status_code == status, (who, path)
    stranger = auth(client, f"stranger-{world['sfx']}@b2.test")
    code(client.get(one, headers=stranger), 404)
    assert client.get(URL, headers=h["eng_h2"]).json()["total"] == 0
    code(client.get(URL, headers=h["dept_icu"]), 403)
    # writes: technicians and department users 403, engineers of another hospital 404 (or 400 for a new contract)
    contracts["contract"](headers=h["tech_h1"], status=403, company_id=c["company"]["id"])
    contracts["contract"](headers=h["eng_h2"], status=400, company_id=c["company"]["id"])
    writes = (("PATCH", "", {"title": "x"}), ("POST", "/cancel", {"reason": "x"}), ("POST", "/devices", {"device_ids": [contracts["d"]["lab"]["id"]]}),
              ("POST", "/sign", {"signed_date": contracts["day"](0), **contracts["signatures"]}))
    for method, path, body in writes:
        for who, status in (("tech_h1", 403), ("dept_icu", 403), ("eng_h2", 404)):
            assert client.request(method, one + path, headers=h[who], json=body).status_code == status, (who, path)
    for path in ("/documents", "/protocol", "/clauses"):
        code(client.get(one + path, headers=h["tech_h1"]), 403)
    code(client.delete(one, headers=h["admin"]), 405)


def test_prices_are_not_in_a_technicians_answers(client, contracts):
    h = contracts["h"]
    c = contracts["signed"](notes="Discount of 777.77 agreed")
    r = client.post(f"{URL}/{c['id']}/amendments", headers=h["admin"], json={
        "signed_date": contracts["day"](-1), **contracts["signatures"], "description": "Raise to 311111",
        "changes": {"value": "311111", "response_time_hours": 6}})
    code(r, 201)
    seen = "".join(client.get(f"{URL}{p}", headers=h["tech_h1"]).text for p in
                   ("", "/summary", *(f"/{c['id']}{x}" for x in ("", "/history", "/amendments", "/performance"))))
    seen += client.get(f"{API}/devices/{contracts['d']['icu']['id']}/contracts", headers=h["tech_h1"]).text
    for secret in ("250000", "311111", "777.77", "Quarterly", "1% per day"):
        assert secret not in seen, secret
    mine = client.get(f"{URL}/{c['id']}", headers=h["tech_h1"]).json()
    assert mine["commercial_hidden"] and mine["value"] is None and mine["response_time_hours"] == 6
    assert client.get(f"{URL}/summary", headers=h["tech_h1"]).json()["value_in_force"] is None
    assert client.get(f"{URL}/summary", headers=h["eng_h1"]).json()["value_in_force"] == {"EGP": "311111.00"}


# ---- status ----------------------------------------------------------------------------------------------
def test_status_at_the_date_limits_is_the_same_in_python_and_sql(contracts):
    cid = contracts["signed"](start=-10, end=300)["id"]
    with get_session_factory()() as db:
        c = db.get(MaintenanceContract, uuid.UUID(cid))
        cases = {c.start_date - timedelta(1): "upcoming", c.start_date: "active", c.end_date - timedelta(31): "active",
                 c.end_date - timedelta(30): "expiring_soon", c.end_date: "expiring_soon", c.end_date + timedelta(1): "expired"}
        for today, expected in cases.items():
            assert contract_status(c, today) == expected
            assert db.scalar(select(status_sql(today)).where(MaintenanceContract.id == c.id)) == expected, today


def test_list_filters_search_and_summary(client, contracts):
    h = contracts["h"]
    draft = contracts["contract"](title="Monitors 50%")
    soon, active = contracts["signed"](end=10), contracts["signed"](devices=("lab",))
    old, later = contracts["signed"](start=-400, end=-1), contracts["signed"](start=5)
    other = contracts["contract"](hospital="h2", devices=("h2",))
    gone = contracts["contract"]()
    code(client.post(f"{URL}/{gone['id']}/cancel", headers=h["admin"], json={"reason": " "}), 422)
    code(client.post(f"{URL}/{gone['id']}/cancel", headers=h["admin"], json={"reason": "Budget"}), 200)
    code(client.post(f"{URL}/{gone['id']}/cancel", headers=h["admin"], json={"reason": "Again"}), 409)
    code(client.post(f"{URL}/{old['id']}/cancel", headers=h["admin"], json={"reason": "Late"}), 409)
    s = client.get(f"{URL}/summary", headers=h["admin"]).json()
    assert s["by_status"] == {"draft": 2, "upcoming": 1, "active": 1, "expiring_soon": 1, "expired": 1, "cancelled": 1}
    assert s["total"] == 7 and s["value_in_force"] == {"EGP": "500001.00"}

    def ids(who="admin", **q):
        return {c["id"] for c in client.get(URL, headers=h[who], params=q).json()["items"]}
    assert ids(status=["expiring_soon", "active"]) == {soon["id"], active["id"]}
    assert ids(search="50%") == {draft["id"]} and ids(search=later["contract_number"]) == {later["id"]}
    assert ids(hospital_id=contracts["world"]["h2"]) == {other["id"]} and other["id"] not in ids("eng_h1")
    assert ids(device_id=contracts["d"]["lab"]["id"]) == {active["id"]} and ids(company_id=soon["company"]["id"]) == {soon["id"]}
    assert ids(ends_from=contracts["day"](0), ends_to=contracts["day"](10)) == {soon["id"]}
    page = client.get(URL, headers=h["admin"], params={"page_size": 2, "page": 2, "sort": "end_date"}).json()
    assert page["total"] == 7 and len(page["items"]) == 2
    assert client.get(f"{URL}/{soon['id']}", headers=h["admin"]).json()["days_remaining"] == 10


# ---- drafts and devices ------------------------------------------------------------------------------------
def test_draft_validation(client, contracts):
    h, C = contracts["h"], contracts["contract"]
    c = C(contract_number="N-1")
    cid = {"company_id": c["company"]["id"]}
    C(contract_number=" N-1 ", status=409, **cid)
    C(contract_number="N-1", hospital="h2", devices=(), **cid)  # unique per hospital
    C(start=5, end=4, status=400, **cid)
    C(start=5, end=5, **cid)
    for bad in ({"value": "-1"}, {"value": "1.234"}, {"response_time_hours": 0}, {"currency": "E"}, {"contract_type": "x"}, {"cancel_reason": "x"}):
        C(status=422, **{**cid, **bad})
    code(client.patch(f"{API}/maintenance-companies/{c['company']['id']}", headers=h["admin"], json={"is_active": False}), 200)
    C(status=400, **cid)  # archived company
    one = f"{URL}/{c['id']}"
    r = code(client.patch(one, headers=h["eng_h1"], json={"value": "99.90", "exclusions": " ", "contract_number": "N-2"}), 200).json()
    assert (r["value"], r["exclusions"], r["contract_number"]) == ("99.90", None, "N-2")
    code(client.patch(one, headers=h["eng_h1"], json={"end_date": contracts["day"](-300)}), 400)
    code(client.patch(one, headers=h["eng_h1"], json={"title": None}), 422)


def test_devices_of_another_hospital_are_refused_by_the_api_and_by_the_database(client, contracts):
    h, d = contracts["h"], contracts["d"]
    c = contracts["contract"](devices=())
    one = f"{URL}/{c['id']}/devices"
    code(client.post(one, headers=h["admin"], json={"device_ids": [d["h2"]["id"]]}), 400)
    code(client.post(one, headers=h["eng_h1"], json={"device_ids": [d["h2"]["id"]]}), 400)
    code(client.post(one, headers=h["admin"], json={"device_ids": [d["archived"]["id"]]}), 400)
    r = code(client.post(one, headers=h["eng_h1"], json={"device_ids": [d["icu"]["id"], d["lab"]["id"], d["icu"]["id"]]}), 200)
    assert r.json()["device_count"] == 2
    assert [x["device_code"] for x in client.get(one, headers=h["tech_h1"]).json()] == ["S-ICU", "S-LAB"]
    assert code(client.delete(f"{one}/{d['lab']['id']}", headers=h["eng_h1"]), 200).json()["device_count"] == 1
    code(client.delete(f"{one}/{d['lab']['id']}", headers=h["eng_h1"]), 404)
    assert code(client.post(one, headers=h["eng_h1"], json={"device_ids": [d["lab"]["id"]]}), 200).json()["device_count"] == 2
    w = contracts["world"]
    for hospital in (w["h1"], w["h2"]):  # either value of hospital_id breaks one of the two composite keys
        with pytest.raises(IntegrityError):
            contracts["sql"]("INSERT INTO contract_devices (organization_id, contract_id, device_id, hospital_id) VALUES (:o, :c, :d, :h)",
                             o=w["org"], c=c["id"], d=d["h2"]["id"], h=hospital)


# ---- signing, locking, amendments ----------------------------------------------------------------------------
def test_signing_needs_everything_and_locks_the_contract(client, contracts):
    h = contracts["h"]
    co = contracts["company"]().json()
    c = contracts["contract"](company_id=co["id"], devices=(), value=None, penalties=None)
    one = f"{URL}/{c['id']}"
    state = client.get(f"{one}/protocol", headers=h["eng_h1"]).json()
    assert not state["ready"] and [m["field"] for m in state["missing"]] == [
        "company_address", "company_phone", "company_commercial_register", "company_tax_number", "devices", "value", "penalties"]
    r = code(contracts["sign"](c["id"]), 409, "contract_incomplete")
    assert len(r.json()["error"]["details"]) == 7
    client.patch(f"{API}/maintenance-companies/{co['id']}", headers=h["admin"], json={
        "address": "A", "phone": "1", "commercial_register": "2", "tax_number": "3"})
    client.patch(one, headers=h["admin"], json={"value": "0", "penalties": "None"})
    client.post(f"{one}/devices", headers=h["admin"], json={"device_ids": [contracts["d"]["icu"]["id"]]})
    code(contracts["sign"](c["id"], signed_date=contracts["day"](1)), 400)
    code(contracts["sign"](c["id"], second_party_name=" "), 422)
    assert code(contracts["sign"](c["id"], headers=h["eng_h1"]), 200).json()["status"] == "active"
    code(contracts["sign"](c["id"]), 409, "contract_locked")
    for method, path, body in (("PATCH", "", {"value": "1"}), ("PATCH", "", {"notes": "n", "title": "t"}),
                               ("POST", "/devices", {"device_ids": [contracts["d"]["lab"]["id"]]}),
                               ("DELETE", f"/devices/{contracts['d']['icu']['id']}", None),
                               ("DELETE", "/clauses", None)):
        code(client.request(method, one + path, headers=h["admin"], json=body), 409, "contract_locked")
    assert code(client.patch(one, headers=h["eng_h1"], json={"notes": "internal"}), 200).json()["notes"] == "internal"
    with pytest.raises(IntegrityError):
        contracts["sql"]("UPDATE maintenance_contracts SET first_party_name = NULL WHERE id = :i", i=c["id"])
    with pytest.raises(IntegrityError):
        contracts["sql"]("UPDATE maintenance_contracts SET cancelled_at = now() WHERE id = :i", i=c["id"])


def test_amendments_are_numbered_and_change_the_contract(client, contracts):
    h, d, day, S = contracts["h"], contracts["d"], contracts["day"], contracts["signatures"]
    draft = contracts["contract"]()
    base = {"signed_date": day(-1), **S, "description": "Extension"}

    def amend(cid, **over):
        return client.post(f"{URL}/{cid}/amendments", headers=h["eng_h1"], json={**base, **over})
    code(amend(draft["id"], changes={"title": "x"}), 409)
    c = contracts["signed"]()
    one = f"{URL}/{c['id']}"
    code(amend(c["id"]), 422)
    code(amend(c["id"], changes={"value": None}), 422)
    code(amend(c["id"], changes={"title": c["title"]}), 400)  # nothing changes
    code(amend(c["id"], changes={"end_date": day(-11)}), 400)
    code(amend(c["id"], signed_date=day(-21), changes={"value": "1"}), 400)
    code(amend(c["id"], remove_device_ids=[d["icu"]["id"]]), 400)  # would cover nothing
    code(amend(c["id"], add_device_ids=[d["h2"]["id"]]), 400)
    assert client.get(one, headers=h["admin"]).json()["device_count"] == 1  # nothing of the refused ones stayed
    a = code(amend(c["id"], changes={"end_date": day(500), "value": "300000"}), 201).json()
    assert a["number"] == 1 and a["changes"]["fields"]["value"] == {"from": "250000.50", "to": "300000"}
    b = code(amend(c["id"], add_device_ids=[d["lab"]["id"]], remove_device_ids=[d["icu"]["id"]]), 201).json()
    assert b["number"] == 2 and b["changes"]["devices_added"][0]["device_code"] == "S-LAB"
    now = client.get(one, headers=h["admin"]).json()
    assert (now["end_date"], now["value"], now["device_count"]) == (day(500), "300000.00", 1)
    assert [x["number"] for x in client.get(f"{one}/amendments", headers=h["admin"]).json()] == [1, 2]
    code(client.post(f"{one}/cancel", headers=h["admin"], json={"reason": "Closed"}), 200)
    code(amend(c["id"], changes={"value": "5"}), 409)
    events = client.get(f"{one}/history", headers=h["admin"]).json()
    kinds = [e["event"] for e in events]
    assert kinds[0] == "created" and kinds.count("amended") == 2 and "signed" in kinds and kinds[-1] == "cancelled"
    assert "updated" not in kinds and {tuple(e["devices"]) for e in events if e["event"] == "devices_removed"} == {("S-ICU",)}


def test_two_amendments_at_the_same_time_get_two_numbers(client, contracts):
    c = contracts["signed"]()
    out = []

    def run(value):
        out.append(client.post(f"{URL}/{c['id']}/amendments", headers=contracts["h"]["admin"], json={
            "signed_date": contracts["day"](0), **contracts["signatures"], "description": "d", "changes": {"value": value}}).status_code)
    threads = [threading.Thread(target=run, args=(str(n),)) for n in (1, 2)]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    assert out == [201, 201]
    assert contracts["sql"]("SELECT array_agg(number ORDER BY number) FROM contract_amendments WHERE contract_id = :c", c=c["id"])[0][0] == [1, 2]


# ---- company visits ----------------------------------------------------------------------------------------------
def test_visits_only_for_covered_devices_and_inside_the_period(client, contracts):
    h, d = contracts["h"], contracts["d"]
    kind = contracts["mtype"]("visit")
    draft, c = contracts["contract"](), contracts["signed"](start=-10, end=300)

    def visit(cid=c["id"], device="icu", who="tech_h1", **over):
        return client.post(f"{API}/maintenance-records", headers=h[who], json={
            "device_id": d[device]["id"], "maintenance_type_id": kind, "description": "Checked", "contract_id": cid, **over})
    r = code(visit(external_technician="Eng. Sami"), 201).json()
    assert r["contract"]["id"] == c["id"] and r["company"]["id"] == c["company"]["id"] and r["external_technician"] == "Eng. Sami"
    code(visit(device="lab"), 409)
    code(visit(cid=draft["id"]), 409)
    code(visit(cid=str(uuid.uuid4())), 400)
    code(visit(cid=contracts["signed"](hospital="h2", devices=("h2",))["id"], who="eng_h1"), 400)  # another hospital's contract
    code(visit(company_id=contracts["company"]().json()["id"]), 400)
    code(visit(performed_at=(datetime.now(timezone.utc) - timedelta(days=12)).isoformat()), 409)
    code(client.patch(f"{API}/maintenance-records/{r['id']}", headers=h["eng_h1"],
                      json={"performed_at": (datetime.now(timezone.utc) - timedelta(days=12)).isoformat()}), 409)
    body = {"device_id": d["lab"]["id"], "maintenance_type_id": kind, "description": "x"}
    code(client.post(f"{API}/maintenance-records", headers=h["tech_h1"], json={**body, "external_technician": "A"}), 422)
    only = code(client.post(f"{API}/maintenance-records", headers=h["tech_h1"], json={**body, "company_id": c["company"]["id"]}), 201).json()
    assert only["contract"] is None and only["company"]["id"] == c["company"]["id"]
    plain = code(client.post(f"{API}/maintenance-records", headers=h["tech_h1"], json=body), 201).json()
    assert plain["company"] is None and plain["external_technician"] is None
    listed = client.get(f"{API}/maintenance-records", headers=h["tech_h1"], params={"contract_id": c["id"]}).json()
    assert listed["total"] == 1
    assert client.get(f"{API}/maintenance-records", headers=h["tech_h1"], params={"company_id": c["company"]["id"]}).json()["total"] == 2
    with pytest.raises(IntegrityError):  # the database refuses it too
        contracts["sql"]("UPDATE maintenance_records SET contract_id = :c, company_id = :k WHERE id = :r",
                         c=c["id"], k=c["company"]["id"], r=plain["id"])
    client.post(f"{URL}/{c['id']}/cancel", headers=h["admin"], json={"reason": "x"})
    code(visit(), 409)


def test_performance_matches_the_records(client, contracts):
    h, sql, d = contracts["h"], contracts["sql"], contracts["d"]
    c = contracts["signed"](start=-182, end=182, devices=("icu", "lab"))  # 365 days, 4 visits a year
    prev = (sql("SELECT id::text FROM maintenance_types WHERE lower(name) = 'preventive'") or
            sql("INSERT INTO maintenance_types (name) VALUES ('preventive') RETURNING id::text"))[0][0]
    now = datetime.now(timezone.utc).replace(hour=12)

    def visit(device, days, **over):
        code(client.post(f"{API}/maintenance-records", headers=h["eng_h1"], json={
            "device_id": d[device]["id"], "maintenance_type_id": prev, "description": "PM", "contract_id": c["id"],
            "performed_at": (now - timedelta(days=days)).isoformat(), **over}), 201)
    visit("icu", 30), visit("lab", 30), visit("icu", 90)  # two visits: one day served two devices
    kind = contracts["mtype"]("repair")
    for reported, came, resolved in ((50, 2, 10), (40, 9, 60), (20, None, None)):
        t = contracts["report"](h["dept_icu"], "icu").json()["id"]
        start = now - timedelta(days=reported)
        sql("UPDATE maintenance_tickets SET created_at = :a WHERE id = :t", a=start, t=t)
        if came:
            visit("icu", 0, maintenance_type_id=kind, ticket_id=t, performed_at=(start + timedelta(hours=came)).isoformat())
            sql("UPDATE maintenance_tickets SET status = 'resolved', resolved_at = :r WHERE id = :t", r=start + timedelta(hours=resolved), t=t)
    p = client.get(f"{URL}/{c['id']}/performance", headers=h["tech_h1"]).json()
    assert (p["visits_agreed_total"], p["visits_expected_to_date"], p["preventive_visits_done"], p["records_total"]) == (4, 2, 2, 5)
    assert (p["faults"], p["faults_visited"]) == (3, 2)
    assert p["response"] == {"agreed_hours": 4, "measured": 2, "average_hours": 5.5, "within": 1}
    assert p["repair"] == {"agreed_hours": 48, "measured": 2, "average_hours": 35.0, "within": 1}


def test_device_coverage_and_company_devices(client, contracts):
    h, d = contracts["h"], contracts["d"]
    contracts["contract"](), contracts["signed"](start=5), contracts["signed"](start=-400, end=-1)
    url = f"{API}/devices/{d['icu']['id']}/contracts"
    assert client.get(url, headers=h["tech_h1"]).json() == []
    c = contracts["signed"](end=20)
    got = client.get(url, headers=h["tech_h1"]).json()
    assert [(g["contract_id"], g["status"], g["days_remaining"], g["company"]["phone"]) for g in got] == [(c["id"], "expiring_soon", 20, "0100")]
    code(client.get(url, headers=h["dept_icu"]), 403)
    code(client.get(url, headers=h["eng_h2"]), 404)
    devices = f"{API}/maintenance-companies/{c['company']['id']}/devices"
    assert [x["device_code"] for x in client.get(devices, headers=h["eng_h1"]).json()["items"]] == ["S-ICU"]
    assert client.get(devices, headers=h["eng_h2"]).json()["total"] == 0


# ---- clauses and documents ------------------------------------------------------------------------------------------
def test_clauses_template_draft_and_frozen(client, contracts):
    h = contracts["h"]
    c = contracts["contract"]()
    one, template = f"{URL}/{c['id']}/clauses", f"{API}/protocol-template"
    got = client.get(one, headers=h["eng_h1"]).json()
    assert got["source"] == "default" and got["editable"] and len(got["clauses"]["ar"]) == len(got["clauses"]["en"]) == 14

    def clauses(word):
        return {"ar": [{"title": "بند", "text": f"{word} {{value}}"}], "en": [{"title": "Clause", "text": f"{word} {{value}}"}]}
    code(client.put(template, headers=h["eng_h1"], json=clauses("a")), 403)
    code(client.get(template, headers=h["tech_h1"]), 403)
    code(client.put(template, headers=h["admin"], json={**clauses("a"), "en": [{"title": "x", "text": "{password}"}]}), 422)
    code(client.put(template, headers=h["admin"], json={**clauses("a"), "en": []}), 422)
    code(client.put(template, headers=h["admin"], json=clauses("org")), 200)
    assert client.get(one, headers=h["eng_h1"]).json()["source"] == "organization"
    assert code(client.put(one, headers=h["eng_h1"], json=clauses("own")), 200).json()["source"] == "contract"
    assert code(client.delete(one, headers=h["eng_h1"]), 200).json()["source"] == "organization"
    code(contracts["sign"](c["id"]), 200)
    code(client.put(template, headers=h["admin"], json=clauses("later")), 200)
    after = client.get(one, headers=h["eng_h1"]).json()
    assert after["source"] == "contract" and not after["editable"] and after["clauses"]["en"][0]["text"] == "org {value}"


def test_documents_are_for_managers_and_kept(client, contracts):
    h = contracts["h"]
    c = contracts["contract"]()
    one = f"{URL}/{c['id']}"

    def send(who="eng_h1", kind="signed_scan", data=None):
        return client.post(f"{one}/attachments", headers=h[who], files={"file": ("scan.pdf", data or pdf(), "application/pdf")}, data={"kind": kind})
    code(send(), 409)  # not signed
    code(contracts["sign"](c["id"]), 200)
    code(send("tech_h1"), 403)
    code(send("eng_h2"), 404)
    code(send(data=b"MZ not a document"), 415)
    code(send(kind="final_protocol"), 422)
    docs = [x for x in code(send(), 201).json() if x["kind"] == "signed_scan"]
    file = f"{API}/attachments/{docs[0]['id']}"
    assert client.get(file, headers=h["admin"]).content.startswith(b"%PDF")
    for who in ("tech_h1", "dept_icu", "eng_h2"):
        code(client.get(file, headers=h[who]), 404)
        code(client.delete(file, headers=h[who]), 404)
    code(client.delete(file, headers=h["admin"]), 409)


# ---- reminders -------------------------------------------------------------------------------------------------------
def test_reminders_once_to_admins_and_the_hospitals_engineers(client, contracts):
    h = contracts["h"]
    soon = contracts["signed"](end=10)
    contracts["signed"](), contracts["contract"](end=5), contracts["signed"](start=-400, end=-31)
    ended = contracts["signed"](start=-400, end=-1)

    def run(**kw):
        with get_session_factory()() as db:
            return ReminderService(db).run(0, **kw)

    def got(who):
        return sorted((n["type"], n["body"]) for n in inbox(client, h[who]) if n["type"].startswith("contract"))
    run(dry_run=True)
    assert got("admin") == []
    run(), run()
    for who in ("admin", "eng_h1"):
        kinds = got(who)
        assert [k for k, _ in kinds] == ["contract_expired", "contract_expiring"], who
        assert ended["contract_number"] in kinds[0][1] and soon["contract_number"] in kinds[1][1] and "250000" not in json.dumps(kinds)
    assert got("eng_h2") == got("tech_h1") == got("dept_icu") == []
    run(today=date.today() + timedelta(days=11))  # it has ended meanwhile: one new message
    assert len(got("admin")) == 3


def test_every_change_is_audited(client, contracts):
    c = contracts["signed"]()
    rows = contracts["sql"]("SELECT action::text, count(*) FROM audit_logs WHERE table_name = 'maintenance_contracts' AND record_id = :i "
                            "AND user_id IS NOT NULL GROUP BY 1 ORDER BY 1", i=c["id"])
    assert [tuple(r) for r in rows] == [("insert", 1), ("update", 1)]
    assert ContractStatus(c["status"]) is ContractStatus.ACTIVE
