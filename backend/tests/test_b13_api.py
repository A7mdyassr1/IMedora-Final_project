"""B13 against REAL PostgreSQL: assignable staff, audit review, device / record documents, risk-change
notifications and the reminders job. Skipped unless TEST_DATABASE_URL is set."""
import io
import zlib
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

from app.core.database import get_session_factory
from app.services.reminder_service import ReminderService
from tests.risk_scene import rq  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API


def pdf(body=b"BT /F1 12 Tf (Service report) Tj ET", extra=b""):
    return (b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R " + extra + b">> endobj\n"
            b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\n3 0 obj << /Length 44 >>\nstream\n" + body +
            b"\nendstream\nendobj\ntrailer << /Root 1 0 R >>\n%%EOF\n")


def png():
    out = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(out, "PNG")
    return out.getvalue()


def inbox(client, headers, kind=None):
    items = client.get(f"{API}/notifications", headers=headers, params={"page_size": 100}).json()["items"]
    return [n for n in items if kind is None or n["type"] == kind]


# ---- staff lookup ---------------------------------------------------------------------------------------------
def test_staff_lookup_scope_roles_and_workload(client, tickets):
    h, world = tickets["h"], tickets["world"]
    tickets["add_user"]("inactive-tech", "technician", "h1")
    tickets["sql"]("UPDATE users SET is_active = false WHERE email LIKE :e", e=f"inactive-tech-{world['sfx']}%")

    def staff(headers, **params):
        r = client.get(f"{API}/staff", headers=headers, params={"page_size": 100, **params})
        assert r.status_code == 200, r.text
        return r.json()

    everyone = staff(h["admin"])
    emails = {m["email"] for m in everyone["items"]}
    assert {world["tech"], f"eng-h1-{world['sfx']}@b2.test", f"eng-h2-{world['sfx']}@b2.test",
            f"tech-h2-{world['sfx']}@b2.test"} <= emails
    assert world["admin"] not in emails and world["staff"] not in emails                 # not assignable roles
    assert not any(e.startswith("inactive-tech") for e in emails)                       # cannot be assigned
    assert {m["role"] for m in everyone["items"]} == {"technician", "biomedical_engineer"}
    assert all(m["hospital_id"] in (world["h1"], world["h2"]) for m in everyone["items"])  # own organization

    h1_only = staff(h["eng_h1"])
    assert {m["hospital_id"] for m in h1_only["items"]} == {world["h1"]}
    assert staff(h["eng_h1"], hospital_id=world["h2"])["total"] == 0                    # filters never widen
    assert staff(h["admin"], hospital_id=world["h2"], role="technician")["items"][0]["email"] == \
        f"tech-h2-{world['sfx']}@b2.test"
    assert staff(h["admin"], q=world["tech"].split("@")[0].upper())["total"] == 1
    for who in ("tech_h1", "dept_icu"):
        assert client.get(f"{API}/staff", headers=h[who]).status_code == 403

    tech = next(m for m in h1_only["items"] if m["email"] == world["tech"])
    assert tech["open_assignments"] == 0
    t1 = tickets["report"](h["dept_icu"], "icu").json()["id"]
    t2 = tickets["report"](h["dept_icu"], "lab").json()["id"]
    for t in (t1, t2):
        assert client.post(f"{API}/tickets/{t}/assignments", headers=h["eng_h1"],
                           json={"user_id": tech["id"]}).status_code == 201
    tickets["sql"]("UPDATE maintenance_tickets SET status = 'cancelled' WHERE id = :t", t=t2)  # finished: not counted
    by_load = staff(h["eng_h1"], sort="workload")["items"]
    assert next(m for m in by_load if m["id"] == tech["id"])["open_assignments"] == 1
    assert by_load[-1]["id"] == tech["id"]                                                # the busiest last


# ---- audit review -------------------------------------------------------------------------------------------
def test_audit_review_is_admin_only_filtered_and_organization_scoped(client, tickets):
    h, world, d = tickets["h"], tickets["world"], tickets["d"]
    assert client.patch(f"{API}/devices/{d['icu']['id']}", headers=h["admin"], json={"name": "Renamed ICU"}).status_code == 200
    r = client.get(f"{API}/audit-logs", headers=h["admin"],
                   params={"table_name": "devices", "record_id": d["icu"]["id"], "action": "update"})
    assert r.status_code == 200
    entry = r.json()["items"][0]
    assert entry["old_values"] == {"name": "ICU ventilator"} and entry["new_values"] == {"name": "Renamed ICU"}
    assert entry["user_email"] == world["admin"]
    assert client.get(f"{API}/audit-logs/{entry['id']}", headers=h["admin"]).json() == entry
    mine = client.get(f"{API}/audit-logs", headers=h["admin"], params={"user_id": entry["user_id"], "page_size": 100}).json()
    assert mine["total"] >= 1 and all(i["user_id"] == entry["user_id"] for i in mine["items"])
    created = datetime.fromisoformat(entry["created_at"])
    window = {"created_from": (created - timedelta(seconds=1)).isoformat(), "created_to": (created + timedelta(seconds=1)).isoformat()}
    assert entry["id"] in [i["id"] for i in client.get(f"{API}/audit-logs", headers=h["admin"], params={**window, "page_size": 100}).json()["items"]]
    assert client.get(f"{API}/audit-logs", headers=h["admin"], params={"created_from": window["created_to"],
                                                                       "created_to": window["created_from"]}).status_code == 400
    times = [i["created_at"] for i in client.get(f"{API}/audit-logs", headers=h["admin"], params={"page_size": 50}).json()["items"]]
    assert times == sorted(times, reverse=True)
    for who in ("eng_h1", "tech_h1", "dept_icu"):
        assert client.get(f"{API}/audit-logs", headers=h[who]).status_code == 403
    # another organization's entries do not exist for this admin
    other = tickets["sql"]("INSERT INTO audit_logs (organization_id, table_name, record_id, action) VALUES "
                           "(:o, 'devices', gen_random_uuid(), 'insert') RETURNING id::text", o=world["other"])[0][0]
    assert client.get(f"{API}/audit-logs/{other}", headers=h["admin"]).status_code == 404
    assert other not in [i["id"] for i in client.get(f"{API}/audit-logs", headers=h["admin"], params={"page_size": 100}).json()["items"]]
    # there is no way to change it
    assert client.delete(f"{API}/audit-logs/{entry['id']}", headers=h["admin"]).status_code == 405
    assert client.patch(f"{API}/audit-logs/{entry['id']}", headers=h["admin"], json={}).status_code == 405


# ---- documents ----------------------------------------------------------------------------------------------
def upload(client, headers, path, content, name="report.pdf"):
    return client.post(f"{API}/{path}/attachments", headers=headers, files={"file": (name, content, "application/pdf")})


def test_device_documents(client, tickets):
    h, d = tickets["h"], tickets["d"]
    icu = f"devices/{d['icu']['id']}"
    r = upload(client, h["eng_h1"], icu, pdf(), name="../../Manual V1.pdf")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["file_name"] == "Manual V1.pdf" and doc["mime_type"] == "application/pdf"
    assert upload(client, h["eng_h1"], icu, png(), name="label.png").json()["mime_type"] == "image/png"
    # readers: everyone who sees the device, incl. its department's users
    for who in ("admin", "tech_h1", "dept_icu"):
        listed = client.get(f"{API}/{icu}/attachments", headers=h[who])
        assert listed.status_code == 200 and [a["id"] for a in listed.json()][0] == doc["id"], who
    got = client.get(f"{API}/attachments/{doc['id']}", headers=h["dept_icu"])
    assert got.status_code == 200 and got.content == pdf() and got.headers["content-disposition"].startswith("attachment;")
    for who in ("eng_h2", "dept_none"):
        assert client.get(f"{API}/{icu}/attachments", headers=h[who]).status_code in (403, 404)
        assert client.get(f"{API}/attachments/{doc['id']}", headers=h[who]).status_code == 404
    # writers: admin and the hospital's engineers only
    for who in ("tech_h1", "dept_icu"):
        assert upload(client, h[who], icu, pdf()).status_code == 403
    assert upload(client, h["eng_h2"], icu, pdf()).status_code == 404
    assert upload(client, h["eng_h1"], f"devices/{d['archived']['id']}", pdf()).status_code == 400
    assert client.delete(f"{API}/attachments/{doc['id']}", headers=h["tech_h1"]).status_code == 403
    assert client.delete(f"{API}/attachments/{doc['id']}", headers=h["eng_h1"]).status_code == 204
    assert client.get(f"{API}/attachments/{doc['id']}", headers=h["admin"]).status_code == 404
    audit = tickets["sql"]("SELECT action::text FROM audit_logs WHERE table_name = 'attachments' AND record_id = :i "
                           "ORDER BY created_at", i=doc["id"])
    assert [a[0] for a in audit] == ["insert", "delete"]


@pytest.mark.parametrize("content, fragment", [
    (pdf(extra=b"/OpenAction << /S /JavaScript /JS (app.alert(1)) >>"), "active content"),
    (pdf(extra=b"/OpenAction << /S /J#61vaScript >>"), "active content"),
    (pdf(extra=b"/Names << /EmbeddedFiles 4 0 R >>"), "active content"),
    (pdf(body=zlib.compress(b"<< /S /Launch /F (cmd.exe) >>")), "active content"),
    (pdf(extra=b"/Encrypt 5 0 R"), "Encrypted"),
    (pdf()[:-20], "incomplete"),
    (b"MZ\x90\x00 not a document", "Only PDF"),
    (b"<html><script>alert(1)</script></html>", "Only PDF"),
])
def test_unsafe_or_unknown_documents_are_refused(client, tickets, content, fragment):
    r = upload(client, tickets["h"]["eng_h1"], f"devices/{tickets['d']['icu']['id']}", content)
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_file", r.text
    assert fragment in r.json()["error"]["message"]
    assert tickets["sql"]("SELECT count(*) FROM attachments WHERE device_id = :d", d=tickets["d"]["icu"]["id"])[0][0] == 0


def test_document_limit_per_device(client, tickets, monkeypatch):
    from app.services import attachment_service
    monkeypatch.setattr(attachment_service, "MAX_PER_DOCUMENT_PARENT", 2)
    path = f"devices/{tickets['d']['lab']['id']}"
    for _ in range(2):
        assert upload(client, tickets["h"]["eng_h1"], path, pdf()).status_code == 201
    r = upload(client, tickets["h"]["eng_h1"], path, pdf())
    assert r.status_code == 409 and r.json()["error"]["code"] == "attachment_limit_reached"


def test_maintenance_record_documents(client, tickets):
    h = tickets["h"]
    ticket = tickets["report"](h["dept_icu"], "icu").json()["id"]
    record = tickets["record"](ticket)                       # performed by world["tech"]
    path = f"maintenance-records/{record}"
    r = upload(client, h["tech_h1"], path, pdf(), name="service-report.pdf")   # the person who did the work
    assert r.status_code == 201, r.text
    mine = r.json()["id"]
    other_tech = tickets["add_user"]("tech-b", "technician", "h1")
    assert upload(client, other_tech, path, pdf()).status_code == 403
    assert client.get(f"{API}/{path}/attachments", headers=other_tech).status_code == 200      # staff may read
    assert client.get(f"{API}/{path}/attachments", headers=h["dept_icu"]).status_code == 404   # records are staff-only
    assert client.get(f"{API}/attachments/{mine}", headers=h["dept_icu"]).status_code == 404
    by_eng = upload(client, h["eng_h1"], path, png(), name="photo.png").json()["id"]
    assert client.delete(f"{API}/attachments/{by_eng}", headers=h["tech_h1"]).status_code == 403  # not their upload
    assert client.delete(f"{API}/attachments/{mine}", headers=h["tech_h1"]).status_code == 204
    assert [a["id"] for a in client.get(f"{API}/{path}/attachments", headers=h["admin"]).json()] == [by_eng]


def test_document_upload_size_is_checked_before_reading(client, tickets):
    r = client.post(f"{API}/devices/{tickets['d']['icu']['id']}/attachments", headers={
        **tickets["h"]["eng_h1"], "content-length": str(50 * 1024 * 1024)}, content=b"x")
    assert r.status_code == 413


# ---- risk-change notifications ----------------------------------------------------------------------------------
def test_a_risk_level_change_notifies_the_biomedical_team(client, rq):
    h = rq["h"]
    assert rq["assess"](h["eng_h1"], "icu", "high").status_code == 201
    note = inbox(client, h["tech_h1"], "risk_level_changed")
    assert len(note) == 1 and "S-ICU" in note[0]["body"] and "not assessed -> high" in note[0]["body"]
    assert inbox(client, h["eng_h1"], "risk_level_changed") == []                       # not the assessor
    assert inbox(client, h["dept_icu"], "risk_level_changed") == []                     # not department users
    assert inbox(client, h["tech_h2"], "risk_level_changed") == []                      # not another hospital
    # a later assessment that leaves the current level unchanged sends nothing new
    older = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    assert rq["assess"](h["eng_h1"], "icu", "low", assessed_at=older).status_code == 201
    assert len(inbox(client, h["tech_h1"], "risk_level_changed")) == 1
    audit = rq["sql"]("SELECT count(*) FROM audit_logs WHERE table_name = 'notifications' AND organization_id = :o "
                      "AND new_values->>'notification_type' = 'risk_level_changed'", o=rq["world"]["org"])
    assert audit[0][0] >= 1


# ---- reminders ------------------------------------------------------------------------------------------------
def run_reminders(days=7, dry_run=False):
    with get_session_factory()() as db:
        return ReminderService(db).run(days, dry_run=dry_run)


def test_reminders_are_sent_once_per_due_date_and_stage(client, rq):
    h, d = rq["h"], rq["d"]
    today = rq["sql"]("SELECT current_date")[0][0]
    preventive = rq["mtype"]("Preventive")
    type_name = rq["sql"]("SELECT name FROM maintenance_types WHERE id = :i", i=preventive)[0][0]
    for key, due in (("icu", today + timedelta(days=3)), ("lab", today - timedelta(days=2)), ("h2", today + timedelta(days=30))):
        r = client.post(f"{API}/maintenance-schedules", headers=h["admin"], json={
            "device_id": d[key]["id"], "maintenance_type_id": preventive, "frequency_days": 90, "next_due_date": str(due)})
        assert r.status_code == 201, r.text
    r = rq["qa"](h["eng_h1"], "icu", "calibration", next_due_date=str(today + timedelta(days=1)),
                 performed_at=(datetime.now(timezone.utc) - timedelta(days=300)).isoformat())
    assert r.status_code == 201, r.text

    assert run_reminders(dry_run=True).notifications == 0 and inbox(client, h["tech_h1"]) == []
    first = run_reminders()
    assert first.notifications > 0
    tech = inbox(client, h["tech_h1"])
    bodies = sorted(n["body"] for n in tech if n["type"] in ("maintenance_due", "qa_due"))
    assert bodies == sorted([
        f"{type_name} of ICU ventilator (S-ICU) is due on {today + timedelta(days=3)}.",
        f"{type_name} of Lab analyser (S-LAB) was due on {today - timedelta(days=2)} and is overdue.",
        f"The calibration of ICU ventilator (S-ICU) is due on {today + timedelta(days=1)}.",
    ])
    assert {n["title"] for n in tech} >= {"Maintenance due", "Maintenance overdue", "Calibration due"}
    assert len(inbox(client, h["eng_h1"], "maintenance_due")) == 2
    assert inbox(client, h["dept_icu"], "maintenance_due") == []                        # not department users
    assert inbox(client, h["tech_h2"], "maintenance_due") == []                         # H2's item is 30 days away
    # read or not, a reminder is not repeated
    assert client.post(f"{API}/notifications/read-all", headers=h["tech_h1"]).status_code == 200
    assert run_reminders().notifications == 0
    # a longer horizon reaches H2's item; the due-soon item becomes overdue on a later day
    assert len(inbox(client, h["tech_h2"], "maintenance_due")) == 0
    assert run_reminders(days=31).notifications >= 1 and len(inbox(client, h["tech_h2"], "maintenance_due")) == 1
    with get_session_factory()() as db:
        later = ReminderService(db).run(7, today=today + timedelta(days=4))
    assert later.notifications >= 1
    assert any("S-ICU" in n["body"] and "overdue" in n["body"] for n in inbox(client, h["tech_h1"], "maintenance_due"))


def test_reminders_skip_archived_devices_inactive_hospitals_and_paused_schedules(client, rq):
    h, d = rq["h"], rq["d"]
    today = rq["sql"]("SELECT current_date")[0][0]
    t = rq["mtype"]("Check")
    for key in ("icu", "h2"):
        assert client.post(f"{API}/maintenance-schedules", headers=h["admin"], json={
            "device_id": d[key]["id"], "maintenance_type_id": t, "frequency_days": 30,
            "next_due_date": str(today)}).status_code == 201
    lab = client.post(f"{API}/maintenance-schedules", headers=h["admin"], json={
        "device_id": d["lab"]["id"], "maintenance_type_id": t, "frequency_days": 30, "next_due_date": str(today)})
    assert lab.status_code == 201
    rq["sql"]("UPDATE maintenance_schedules SET is_active = false WHERE id = :s", s=lab.json()["id"])  # paused
    rq["sql"]("UPDATE devices SET deleted_at = now(), status = 'decommissioned' WHERE id = :d", d=d["icu"]["id"])
    rq["set_hospital_active"]("h2", False)
    run_reminders()
    sent = rq["sql"]("SELECT count(*) FROM notifications WHERE organization_id = :o AND notification_type = 'maintenance_due'",
                     o=rq["world"]["org"])[0][0]
    assert sent == 0


def test_reminders_command_line(capsys, rq, monkeypatch):
    from scripts import run_reminders
    from scripts.run_reminders import main
    monkeypatch.setattr(run_reminders, "setup_logging", lambda *a, **k: None)  # keep the test session's logging
    assert main(["--dry-run", "--days-ahead", "3"]) == 0
    assert "(dry run)" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--days-ahead", "91"])
