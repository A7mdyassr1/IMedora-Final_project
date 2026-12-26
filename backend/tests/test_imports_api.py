"""B12 data import against REAL PostgreSQL: Upload -> Validate -> Errors -> Preview -> Confirm -> Import.
Skipped unless TEST_DATABASE_URL is set. Everything created here is removed again."""
import csv
import io
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text

from app.core.database import get_session_factory
from app.core.security import hash_password
from app.models import AuditLog, Device, DeviceCategory, DeviceModel, Hospital, Location, Manufacturer, Role, User
from tests.world import API, PW, auth

DEVICE_HEADER = ["Hospital Code", "Device Code", "Name", "Department", "Building", "Floor", "Room", "Manufacturer",
                 "Model", "Serial Number", "QR Identifier", "Status", "Criticality", "Installation Date",
                 "Warranty Expiry"]


def sql(query, **params):
    with get_session_factory()() as db:
        result = db.execute(text(query), params)
        rows = result.fetchall() if result.returns_rows else None
        db.commit()
        return rows


def csv_bytes(header, rows, delimiter=","):
    out = io.StringIO()
    w = csv.writer(out, delimiter=delimiter, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow([r.get(h, "") for h in header])
    return out.getvalue().encode("utf-8")


def dev_csv(*rows):
    return csv_bytes(DEVICE_HEADER, rows)


def upload(client, headers, kind, content, name="file.csv", ctype="text/csv"):
    return client.post(f"{API}/imports/{kind}/preview", headers=headers, files={"file": (name, content, ctype)})


def preview_ok(client, headers, kind, content, **kw):
    r = upload(client, headers, kind, content, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def rows_of(client, headers, preview_id, **params):
    r = client.get(f"{API}/imports/{preview_id}/rows", headers=headers, params={"page_size": 100, **params})
    assert r.status_code == 200, r.text
    return r.json()["items"]


def confirm(client, headers, preview_id):
    return client.post(f"{API}/imports/{preview_id}/confirm", headers=headers)


def devices(org):
    with get_session_factory()() as db:
        return {d.device_code: d for d in db.scalars(select(Device).where(Device.organization_id == uuid.UUID(org))).unique()}


def audits(org, table=None):
    with get_session_factory()() as db:
        stmt = select(AuditLog).where(AuditLog.organization_id == uuid.UUID(org))
        if table:
            stmt = stmt.where(AuditLog.table_name == table)
        return list(db.scalars(stmt.order_by(AuditLog.created_at, AuditLog.id)))


# ---- fixtures ---------------------------------------------------------------------------------------------
@pytest.fixture
def imp(world, client):
    """Catalog, a location, an engineer and a maintenance type; removes everything the tests import."""
    sfx = world["sfx"]
    factory = get_session_factory()
    with factory() as db:
        m = Manufacturer(name=f"Acme-{sfx}")
        c = DeviceCategory(name=f"Vent-{sfx}")
        c2 = DeviceCategory(name=f"Mon-{sfx}")
        db.add_all([m, c, c2])
        db.flush()
        model = DeviceModel(manufacturer_id=m.id, device_category_id=c.id, name="V-100")
        model2 = DeviceModel(manufacturer_id=m.id, device_category_id=c.id, name="V-200")
        loc = Location(hospital_id=uuid.UUID(world["h1"]), building="Main", floor="2", room="204")
        db.add_all([model, model2, loc])
        roles = {r.name: r.id for r in db.scalars(select(Role))}
        eng = User(organization_id=uuid.UUID(world["org"]), hospital_id=uuid.UUID(world["h1"]),
                   role_id=roles["biomedical_engineer"], full_name="Eng", email=f"eng-{sfx}@b2.test",
                   password_hash=hash_password(PW))
        eng2 = User(organization_id=uuid.UUID(world["org"]), hospital_id=uuid.UUID(world["h2"]),
                    role_id=roles["biomedical_engineer"], full_name="Eng2", email=f"eng2-{sfx}@b2.test",
                    password_hash=hash_password(PW))
        db.add_all([eng, eng2])
        db.commit()
        data = dict(manufacturer=m.name, category=c.name, category2=c2.name, model="V-100", model_id=str(model.id),
                    model2_id=str(model2.id), loc=str(loc.id), eng=eng.email, eng_id=str(eng.id), eng2=eng2.email,
                    mtype=f"Preventive-{sfx}")
    sql("INSERT INTO maintenance_types (name) VALUES (:n)", n=data["mtype"])
    yield data
    orgs = [world["org"], world["other"]]
    sql("DELETE FROM maintenance_records WHERE organization_id = ANY(CAST(:o AS uuid[]))", o=orgs)
    sql("DELETE FROM notifications WHERE organization_id = ANY(CAST(:o AS uuid[]))", o=orgs)
    with factory() as db:
        db.execute(delete(Device).where(Device.organization_id.in_([uuid.UUID(o) for o in orgs])))
        db.execute(delete(Location).where(Location.hospital_id.in_(
            select(Hospital.id).where(Hospital.organization_id.in_([uuid.UUID(o) for o in orgs])))))
        db.commit()
    sql("DELETE FROM maintenance_types WHERE name LIKE :p", p=f"%-{sfx}%")
    sql("DELETE FROM device_models WHERE manufacturer_id IN (SELECT id FROM manufacturers WHERE name LIKE :p)",
        p=f"%{sfx}%")
    sql("DELETE FROM device_models WHERE device_category_id IN (SELECT id FROM device_categories WHERE name LIKE :p)",
        p=f"%{sfx}%")
    sql("DELETE FROM manufacturers WHERE name LIKE :p", p=f"%{sfx}%")
    sql("DELETE FROM device_categories WHERE name LIKE :p", p=f"%{sfx}%")


def new_device(imp, code, **over):
    return {"Hospital Code": "H1", "Device Code": code, "Name": f"Ventilator {code}", "Department": "ICU",
            "Manufacturer": imp["manufacturer"], "Model": imp["model"], **over}


# ---- devices: create, preview, confirm ------------------------------------------------------------------------
def test_device_import_previews_then_creates_in_one_transaction_with_audit(client, world, imp):
    admin = auth(client, world["admin"])
    content = dev_csv(new_device(imp, "VEN-001", **{"Serial Number": "SN-1", "Status": "Under maintenance",
                                                    "Criticality": "HIGH", "Installation Date": "2024-03-10",
                                                    "Warranty Expiry": "2027-03-10", "Building": "main",
                                                    "Floor": "2", "Room": "204"}),
                      new_device(imp, "VEN-002", **{"QR Identifier": "imd-own-0002"}))
    p = preview_ok(client, admin, "devices", content, name="register.csv")
    assert p["summary"] == {"total": 2, "create": 2, "update": 0, "unchanged": 0, "error": 0}
    assert p["can_confirm"] is True and p["errors"] == [] and p["format"] == "csv" and p["file_name"] == "register.csv"
    assert devices(world["org"]) == {}                                       # the preview writes nothing
    rows = rows_of(client, admin, p["id"])
    assert [r["row"] for r in rows] == [2, 3] and rows[0]["key"] == "VEN-001"
    ch = rows[0]["changes"]
    assert ch["department"] == {"old": None, "new": "ICU"} and ch["model"]["new"] == f"{imp['manufacturer']} / V-100"
    assert ch["location"]["new"] == "Main - 2 - 204" and ch["status"]["new"] == "under_maintenance"
    assert ch["qr_identifier"]["new"] == "(generated)" and rows[1]["changes"]["qr_identifier"]["new"] == "IMD-OWN-0002"

    r = confirm(client, admin, p["id"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "imported" and r.json()["summary"]["create"] == 2
    got = devices(world["org"])
    d1, d2 = got["VEN-001"], got["VEN-002"]
    assert (d1.status.value, d1.criticality.value, d1.serial_number) == ("under_maintenance", "high", "SN-1")
    assert d1.installation_date == date(2024, 3, 10) and str(d1.location_id) == imp["loc"]
    assert d1.qr_identifier.startswith("IMD-") and d2.qr_identifier == "IMD-OWN-0002"
    inserts = [a for a in audits(world["org"], "devices") if a.action.value == "insert"]
    assert {a.record_id for a in inserts} == {d1.id, d2.id}
    batch = audits(world["org"], "imports")
    assert len(batch) == 1 and str(batch[0].record_id) == p["id"]
    assert batch[0].new_values["created"] == 2 and batch[0].new_values["kind"] == "devices"
    assert len(batch[0].new_values["file_sha256"]) == 64
    assert client.get(f"{API}/imports/{p['id']}", headers=admin).status_code == 404   # used up
    assert confirm(client, admin, p["id"]).status_code == 404


def test_existing_device_is_updated_only_where_cells_are_filled(client, world, imp):
    admin = auth(client, world["admin"])
    p = preview_ok(client, admin, "devices", dev_csv(new_device(imp, "VEN-010", **{"Serial Number": "SN-10",
                                                                                   "Criticality": "low"})))
    assert confirm(client, admin, p["id"]).status_code == 200
    before = devices(world["org"])["VEN-010"]

    # status + name + model change; empty serial number / criticality cells must keep the existing values
    p = preview_ok(client, admin, "devices", dev_csv({"Hospital Code": "h1", "Device Code": "ven-010",
                                                      "Name": "Renamed", "Status": "out_of_service",
                                                      "Manufacturer": imp["manufacturer"].lower(), "Model": "V-200"}))
    assert p["summary"]["update"] == 1
    row = rows_of(client, admin, p["id"])[0]
    assert row["action"] == "update" and set(row["changes"]) == {"name", "status", "model"}
    assert row["changes"]["status"] == {"old": "active", "new": "out_of_service"}
    assert row["changes"]["model"] == {"old": f"{imp['manufacturer']} / V-100", "new": f"{imp['manufacturer']} / V-200"}
    assert confirm(client, admin, p["id"]).status_code == 200
    after = devices(world["org"])["VEN-010"]
    assert (after.id, after.name, after.status.value, str(after.device_model_id)) == \
        (before.id, "Renamed", "out_of_service", imp["model2_id"])
    assert (after.serial_number, after.criticality.value, after.device_code) == ("SN-10", "low", "VEN-010")
    upd = [a for a in audits(world["org"], "devices") if a.action.value == "update" and a.record_id == after.id]
    assert len(upd) == 1
    assert upd[0].old_values == {"name": "Ventilator VEN-010", "status": "active", "device_model_id": imp["model_id"]}
    assert upd[0].new_values == {"name": "Renamed", "status": "out_of_service", "device_model_id": imp["model2_id"]}
    # same values again: unchanged, and confirming it writes nothing
    p = preview_ok(client, admin, "devices", dev_csv({"Hospital Code": "H1", "Device Code": "VEN-010", "Name": "Renamed"}))
    assert p["summary"] == {"total": 1, "create": 0, "update": 0, "unchanged": 1, "error": 0}
    n = len(audits(world["org"]))
    assert confirm(client, admin, p["id"]).status_code == 200
    assert len(audits(world["org"])) == n


def test_status_change_by_import_notifies_the_department_like_the_api(client, world, imp):
    admin = auth(client, world["admin"])
    assert confirm(client, admin, preview_ok(client, admin, "devices", dev_csv(new_device(imp, "VEN-020")))["id"]).status_code == 200
    p = preview_ok(client, admin, "devices", dev_csv({"Hospital Code": "H1", "Device Code": "VEN-020",
                                                      "Status": "out_of_service"}))
    assert confirm(client, admin, p["id"]).status_code == 200
    inbox = client.get(f"{API}/notifications", headers=auth(client, world["staff"])).json()["items"]
    assert any(n["type"] == "device_alert" and "VEN-020" in n["body"] for n in inbox)


@pytest.mark.parametrize("row, field, fragment", [
    ({"Department": "Nowhere"}, "department", "Department not found"),
    ({"Manufacturer": "No-such-maker"}, "manufacturer", "Manufacturer not found"),
    ({"Model": "V-999"}, "model", "Model not found"),
    ({"Building": "Annex"}, "building", "Location not found"),
    ({"Model": ""}, "model", "Required with a manufacturer"),
    ({"Name": ""}, "name", "Required for a new device"),
    ({"Status": "decommissioned"}, "status", "archive"),
    ({"Status": "broken"}, "status", "Use one of"),
    ({"Installation Date": "10/03/2024"}, "installation_date", "YYYY-MM-DD"),
    ({"Installation Date": "2024-03-10", "Warranty Expiry": "2023-01-01"}, "warranty_expiry", "before the installation"),
    ({"QR Identifier": "has space"}, "qr_identifier", "pattern"),
    ({"Hospital Code": "NOPE"}, "hospital_code", "does not exist"),
    ({"Name": "x" * 256}, "name", "255"),
])
def test_invalid_rows_are_reported_and_block_confirmation(client, world, imp, row, field, fragment):
    admin = auth(client, world["admin"])
    p = preview_ok(client, admin, "devices", dev_csv(new_device(imp, "BAD-1", **row), new_device(imp, "GOOD-1")))
    assert p["summary"]["error"] == 1 and p["summary"]["create"] == 1 and p["can_confirm"] is False
    assert [e["row"] for e in p["errors"]] == [2] and p["errors"][0]["field"] == field
    assert fragment.lower() in p["errors"][0]["message"].lower(), p["errors"]
    r = confirm(client, admin, p["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "import_has_errors"
    assert devices(world["org"]) == {}                                       # not even the valid row
    assert [r["row"] for r in rows_of(client, admin, p["id"], action="error")] == [2]


def test_repeated_device_codes_and_qr_codes_in_the_file_reject_every_repeated_row(client, world, imp):
    admin = auth(client, world["admin"])
    p = preview_ok(client, admin, "devices", dev_csv(
        new_device(imp, "DUP-1"), new_device(imp, "OK-1", **{"QR Identifier": "Q-1"}), new_device(imp, "dup-1"),
        new_device(imp, "OK-2", **{"QR Identifier": "q-1"})))
    errors = {(e["row"], e["field"]): e["message"] for e in p["errors"]}
    assert set(errors) == {(2, "device_code"), (4, "device_code"), (3, "qr_identifier"), (5, "qr_identifier")}
    assert "row 4" in errors[(2, "device_code")] and "row 2" in errors[(4, "device_code")]


def test_qr_of_another_device_rejects_the_row_even_in_another_organization(client, world, imp):
    admin = auth(client, world["admin"])
    assert confirm(client, admin, preview_ok(client, admin, "devices", dev_csv(
        new_device(imp, "QR-A", **{"QR Identifier": "TAKEN-1"})))["id"]).status_code == 200
    sql("INSERT INTO departments (hospital_id, name) VALUES (:h, 'Foreign Dept')", h=world["oh"])
    sql("""INSERT INTO devices (organization_id, hospital_id, department_id, device_model_id, device_code, name,
           qr_identifier) SELECT :o, :h, d.id, :m, 'F-1', 'Foreign', 'FOREIGN-QR' FROM departments d
           WHERE d.hospital_id = :h""", o=world["other"], h=world["oh"], m=imp["model_id"])
    p = preview_ok(client, admin, "devices", dev_csv(
        new_device(imp, "QR-B", **{"QR Identifier": "taken-1"}), new_device(imp, "QR-C", **{"QR Identifier": "foreign-qr"})))
    assert [(e["row"], e["field"]) for e in p["errors"]] == [(2, "qr_identifier"), (3, "qr_identifier")]
    assert all(e["message"] == "This QR identifier is already used by another device." for e in p["errors"])
    p = preview_ok(client, admin, "devices", dev_csv({"Hospital Code": "H1", "Device Code": "QR-A",
                                                      "QR Identifier": "taken-1"}))  # its own QR: fine
    assert p["summary"]["unchanged"] == 1


def test_archived_device_and_inactive_hospital(client, world, imp):
    admin = auth(client, world["admin"])
    assert confirm(client, admin, preview_ok(client, admin, "devices", dev_csv(new_device(imp, "ARC-1")))["id"]).status_code == 200
    d = devices(world["org"])["ARC-1"]
    assert client.delete(f"{API}/devices/{d.id}", headers=admin).status_code == 200
    sql("INSERT INTO departments (hospital_id, name) VALUES (:h, 'Ward')", h=world["h2"])
    sql("UPDATE hospitals SET is_active = false WHERE id = :h", h=world["h2"])
    try:
        p = preview_ok(client, admin, "devices", dev_csv({"Hospital Code": "H1", "Device Code": "ARC-1", "Name": "x"},
                                                         new_device(imp, "INA-1", **{"Hospital Code": "H2", "Department": "Ward"})))
        errs = {e["row"]: e["message"] for e in p["errors"]}
        assert "archived" in errs[2] and "inactive" in errs[3]
    finally:
        sql("UPDATE hospitals SET is_active = true WHERE id = :h", h=world["h2"])


def test_engineers_import_only_into_their_own_hospital_and_other_roles_cannot_import(client, world, imp):
    eng = auth(client, imp["eng"])
    p = preview_ok(client, eng, "devices", dev_csv(new_device(imp, "ENG-1", **{"Hospital Code": ""}),
                                                   new_device(imp, "ENG-2", **{"Hospital Code": "H2", "Department": "Radiology"})))
    assert [(e["row"], e["field"], e["message"]) for e in p["errors"]] == [
        (3, "hospital_code", "Hospital does not exist in your organization.")]
    assert rows_of(client, eng, p["id"])[0]["action"] == "create"
    for who in ("tech", "staff"):
        r = upload(client, auth(client, world[who]), "devices", dev_csv(new_device(imp, "X-1")))
        assert r.status_code == 403, (who, r.text)
        r = client.get(f"{API}/imports/templates/devices", headers=auth(client, world[who]))
        assert r.status_code == 403
    # an admin of a multi-hospital organization must say which hospital
    p = preview_ok(client, auth(client, world["admin"]), "devices", dev_csv(new_device(imp, "ADM-1", **{"Hospital Code": ""})))
    assert p["errors"][0]["field"] == "hospital_code"


def test_previews_are_private_to_their_uploader(client, world, imp):
    eng = auth(client, imp["eng"])
    p = preview_ok(client, eng, "devices", dev_csv(new_device(imp, "PRIV-1")))
    for other in (auth(client, world["admin"]), auth(client, imp["eng2"])):
        assert client.get(f"{API}/imports/{p['id']}", headers=other).status_code == 404
        assert client.get(f"{API}/imports/{p['id']}/rows", headers=other).status_code == 404
        assert confirm(client, other, p["id"]).status_code == 404
        assert client.delete(f"{API}/imports/{p['id']}", headers=other).status_code == 404
    assert client.get(f"{API}/imports/{p['id']}", headers=eng).json()["summary"]["create"] == 1
    assert client.delete(f"{API}/imports/{p['id']}", headers=eng).status_code == 204
    assert client.get(f"{API}/imports/{p['id']}", headers=eng).status_code == 404
    assert devices(world["org"]) == {}


def test_a_new_preview_replaces_the_users_previous_one_of_the_same_kind(client, world, imp):
    admin = auth(client, world["admin"])
    first = preview_ok(client, admin, "devices", dev_csv(new_device(imp, "R-1")))
    other_kind = preview_ok(client, admin, "catalog", csv_bytes(["Manufacturer"], [{"Manufacturer": f"M-{world['sfx']}"}]))
    second = preview_ok(client, admin, "devices", dev_csv(new_device(imp, "R-2")))
    assert client.get(f"{API}/imports/{first['id']}", headers=admin).status_code == 404
    assert client.get(f"{API}/imports/{second['id']}", headers=admin).status_code == 200
    assert client.get(f"{API}/imports/{other_kind['id']}", headers=admin).status_code == 200


def test_expired_previews_are_gone(client, world, imp):
    import json
    from app.core.config import get_settings
    admin = auth(client, world["admin"])
    p = preview_ok(client, admin, "devices", dev_csv(new_device(imp, "EXP-1")))
    path = get_settings().import_dir / f"{uuid.UUID(p['id']).hex}.json"
    doc = json.loads(path.read_text())
    doc["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    path.write_text(json.dumps(doc))
    assert confirm(client, admin, p["id"]).status_code == 404 and not path.exists()


# ---- re-preview when the data changed ---------------------------------------------------------------------------
def test_data_changed_after_the_preview_requires_a_new_preview(client, world, imp):
    admin = auth(client, world["admin"])
    assert confirm(client, admin, preview_ok(client, admin, "devices", dev_csv(new_device(imp, "STALE-1")))["id"]).status_code == 200
    d = devices(world["org"])["STALE-1"]
    p = preview_ok(client, admin, "devices", dev_csv({"Hospital Code": "H1", "Device Code": "STALE-1", "Name": "From file"},
                                                     new_device(imp, "STALE-2")))
    # someone renames the device in between: the old value shown in the preview is no longer true
    assert client.patch(f"{API}/devices/{d.id}", headers=admin, json={"name": "Edited meanwhile"}).status_code == 200
    n = len(audits(world["org"]))
    r = confirm(client, admin, p["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "import_preview_outdated"
    assert set(devices(world["org"])) == {"STALE-1"} and devices(world["org"])["STALE-1"].name == "Edited meanwhile"
    assert len(audits(world["org"])) == n
    assert client.get(f"{API}/imports/{p['id']}", headers=admin).status_code == 404   # preview again


def test_a_new_conflict_after_the_preview_is_caught(client, world, imp):
    admin = auth(client, world["admin"])
    p = preview_ok(client, admin, "devices", dev_csv(new_device(imp, "RACE-1", **{"QR Identifier": "RACE-QR"})))
    assert client.post(f"{API}/devices", headers=admin, json=dict(
        hospital_id=world["h1"], department_id=world["icu"], device_model_id=imp["model_id"], device_code="OTHER",
        name="Other", qr_identifier="RACE-QR")).status_code == 201
    r = confirm(client, admin, p["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "import_preview_outdated"
    assert "RACE-1" not in devices(world["org"])


def test_two_simultaneous_confirmations_import_once(app, world, imp):
    with TestClient(app) as c1, TestClient(app) as c2:
        admin = auth(c1, world["admin"])
        p = preview_ok(c1, admin, "devices", dev_csv(*[new_device(imp, f"PAR-{i}") for i in range(20)]))
        results = []
        barrier = threading.Barrier(2)

        def go(c):
            barrier.wait()
            results.append(confirm(c, admin, p["id"]).status_code)

        threads = [threading.Thread(target=go, args=(c,)) for c in (c1, c2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert sorted(results)[0] == 200 and sorted(results)[1] in (404, 409), results
    assert len([k for k in devices(world["org"]) if k.startswith("PAR-")]) == 20
    assert len(audits(world["org"], "imports")) == 1


def test_a_failure_during_the_import_leaves_nothing(client, world, imp, monkeypatch):
    from app.services.device_service import DeviceService
    admin = auth(client, world["admin"])
    p = preview_ok(client, admin, "devices", dev_csv(*[new_device(imp, f"ATOM-{i}") for i in range(5)]))
    calls = {"n": 0}
    real = DeviceService.insert

    def insert_then_fail(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 4:
            raise RuntimeError("disk on fire")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(DeviceService, "insert", insert_then_fail)
    with TestClient(client.app, raise_server_exceptions=False) as c:
        assert confirm(c, admin, p["id"]).status_code == 500
    assert calls["n"] == 4 and devices(world["org"]) == {} and audits(world["org"], "devices") == []
    assert audits(world["org"], "imports") == []
    monkeypatch.setattr(DeviceService, "insert", real)
    assert confirm(client, admin, p["id"]).status_code == 200     # the preview survived the failure
    assert len(devices(world["org"])) == 5


# ---- catalog ------------------------------------------------------------------------------------------------
def test_catalog_import_creates_once_reuses_existing_and_rejects_category_conflicts(client, world, imp):
    sfx = world["sfx"]
    eng = auth(client, imp["eng"])
    header = ["Manufacturer", "Category", "Model"]
    p = preview_ok(client, eng, "catalog", csv_bytes(header, [
        {"Manufacturer": f"Newco-{sfx}", "Category": f"Pump-{sfx}", "Model": "P1"},
        {"Manufacturer": f"newco-{sfx}", "Category": f"PUMP-{sfx}", "Model": "P2"},       # same new names, case
        {"Manufacturer": imp["manufacturer"].upper(), "Category": imp["category"], "Model": "v-100"},  # existing
        {"Manufacturer": imp["manufacturer"], "Category": imp["category2"], "Model": "V-100"},  # conflict
        {"Manufacturer": f"Newco-{sfx}", "Category": f"Other-{sfx}", "Model": "P1"},         # conflicts with row 2
        {"Category": f"Solo-{sfx}"},
        {"Model": "Orphan"},
    ]))
    by_row = {r["row"]: r for r in rows_of(client, eng, p["id"])}
    assert by_row[2]["action"] == "create" and set(by_row[2]["changes"]) == {"manufacturer", "category", "model"}
    assert by_row[3]["action"] == "create" and set(by_row[3]["changes"]) == {"model"}
    assert by_row[4]["action"] == "unchanged"
    assert by_row[5]["action"] == "error" and "already exists in the category" in by_row[5]["errors"][0]["message"]
    assert by_row[6]["action"] == "error" and "Row 2" in by_row[6]["errors"][0]["message"]
    assert by_row[7]["action"] == "create"
    assert {e["field"] for e in by_row[8]["errors"]} == {"manufacturer", "category"}

    p = preview_ok(client, eng, "catalog", csv_bytes(header, [
        {"Manufacturer": f"Newco-{sfx}", "Category": f"Pump-{sfx}", "Model": "P1"},
        {"Manufacturer": f"newco-{sfx}", "Category": f"PUMP-{sfx}", "Model": "P2"},
        {"Category": f"Solo-{sfx}"}]))
    assert confirm(client, eng, p["id"]).status_code == 200
    got = sql("""SELECT m.name, c.name, dm.name FROM device_models dm JOIN manufacturers m ON m.id = dm.manufacturer_id
                 JOIN device_categories c ON c.id = dm.device_category_id WHERE m.name = :m ORDER BY dm.name""",
              m=f"Newco-{sfx}")
    assert got == [(f"Newco-{sfx}", f"Pump-{sfx}", "P1"), (f"Newco-{sfx}", f"Pump-{sfx}", "P2")]
    assert sql("SELECT count(*) FROM device_categories WHERE name = :n", n=f"Solo-{sfx}")[0][0] == 1
    tables = sorted(a.table_name for a in audits(world["org"]) if a.action.value == "insert")
    assert tables == ["device_categories", "device_categories", "device_models", "device_models", "imports",
                      "manufacturers"]
    # again: everything exists, nothing to do
    p = preview_ok(client, eng, "catalog", csv_bytes(header, [{"Manufacturer": f"NEWCO-{sfx}", "Category": f"pump-{sfx}",
                                                                "Model": "p1"}]))
    assert p["summary"]["unchanged"] == 1


# ---- structure ----------------------------------------------------------------------------------------------
STRUCTURE_HEADER = ["Hospital Code", "Department", "Building", "Floor", "Room"]


def test_admin_structure_import_reuses_existing_and_creates_each_once(client, world, imp):
    admin = auth(client, world["admin"])
    header = STRUCTURE_HEADER
    p = preview_ok(client, admin, "structure", csv_bytes(header, [
        {"Hospital Code": "H1", "Department": "icu"},                                   # existing (case)
        {"Hospital Code": "H1", "Department": "Cardiology", "Building": "Main", "Floor": "2", "Room": "204"},
        {"Hospital Code": "H2", "Department": "Cardiology", "Building": "East"},
        {"Hospital Code": "h2", "Department": "cardiology", "Building": " east "},          # same as row 4
        {"Hospital Code": "H1"},
        {"Hospital Code": "OH", "Department": "Sneaky"},                                # another organization
    ]))
    by_row = {r["row"]: r for r in rows_of(client, admin, p["id"])}
    assert by_row[2]["action"] == "unchanged"
    assert by_row[3]["action"] == "create" and set(by_row[3]["changes"]) == {"department"}   # location exists
    assert by_row[4]["action"] == "create" and set(by_row[4]["changes"]) == {"department", "location"}
    assert by_row[5]["action"] == "unchanged"
    assert by_row[6]["errors"][0]["field"] == "row" and by_row[7]["errors"][0]["field"] == "hospital_code"
    p = preview_ok(client, admin, "structure", csv_bytes(header, [
        {"Hospital Code": "H1", "Department": "Cardiology", "Building": "Main", "Floor": "2", "Room": "204"},
        {"Hospital Code": "H2", "Department": "Cardiology", "Building": "East"},
        {"Hospital Code": "h2", "Department": "cardiology", "Building": " east "}]))
    assert confirm(client, admin, p["id"]).status_code == 200
    assert sql("SELECT count(*) FROM departments WHERE name = 'Cardiology' AND hospital_id = ANY(CAST(:h AS uuid[]))",
               h=[world["h1"], world["h2"]])[0][0] == 2
    assert sql("SELECT count(*) FROM locations WHERE hospital_id = :h AND building = 'East'", h=world["h2"])[0][0] == 1
    assert sorted(a.table_name for a in audits(world["org"]) if a.action.value == "insert") == \
        ["departments", "departments", "imports", "locations"]


def test_engineers_import_structure_into_their_own_hospital_only(client, world, imp):
    """Approved B12 permission: admin_engineer for every import type, structure included; engineers stay
    inside their own hospital (another hospital's code is the same row error as an unknown code)."""
    eng = auth(client, imp["eng"])                                                      # engineer of H1
    p = preview_ok(client, eng, "structure", csv_bytes(STRUCTURE_HEADER, [
        {"Department": "Oncology", "Building": "Tower", "Floor": "5", "Room": "501"},     # empty code: own hospital
        {"Hospital Code": "h1", "Department": "Dialysis"},
        {"Hospital Code": "H1", "Department": "ICU"},                                   # existing: unchanged
        {"Hospital Code": "H2", "Department": "Sneaky"},                                # another hospital
        {"Hospital Code": "OH", "Building": "Elsewhere"},                               # another organization
    ]))
    by_row = {r["row"]: r for r in rows_of(client, eng, p["id"])}
    assert by_row[2]["action"] == "create" and set(by_row[2]["changes"]) == {"department", "location"}
    assert by_row[3]["action"] == "create" and by_row[4]["action"] == "unchanged"
    for row in (5, 6):
        assert by_row[row]["errors"] == [{"field": "hospital_code",
                                          "message": "Hospital does not exist in your organization."}]
    r = confirm(client, eng, p["id"])                                                   # errors block everything
    assert r.status_code == 409 and r.json()["error"]["code"] == "import_has_errors"
    assert sql("SELECT count(*) FROM departments WHERE name IN ('Oncology', 'Dialysis', 'Sneaky')")[0][0] == 0

    p = preview_ok(client, eng, "structure", csv_bytes(STRUCTURE_HEADER, [
        {"Department": "Oncology", "Building": "Tower", "Floor": "5", "Room": "501"},
        {"Hospital Code": "h1", "Department": "Dialysis"}]))
    assert confirm(client, eng, p["id"]).status_code == 200
    created = sql("SELECT d.name, d.hospital_id::text FROM departments d WHERE d.name IN ('Oncology', 'Dialysis') "
                  "ORDER BY d.name")
    assert created == [("Dialysis", world["h1"]), ("Oncology", world["h1"])]
    assert sql("SELECT count(*) FROM locations WHERE building = 'Tower' AND hospital_id = :h", h=world["h1"])[0][0] == 1
    inserts = [a for a in audits(world["org"]) if a.action.value == "insert"]
    assert sorted(a.table_name for a in inserts) == ["departments", "departments", "imports", "locations"]
    assert {str(a.user_id) for a in inserts} == {imp["eng_id"]}

    # an engineer of H2 adds to H2 only, and cannot touch H1 even with an existing name
    eng2 = auth(client, imp["eng2"])
    p = preview_ok(client, eng2, "structure", csv_bytes(STRUCTURE_HEADER, [{"Department": "Oncology"},
                                                                            {"Hospital Code": "H1", "Department": "X"}]))
    assert [(e["row"], e["field"]) for e in p["errors"]] == [(3, "hospital_code")]
    p = preview_ok(client, eng2, "structure", csv_bytes(STRUCTURE_HEADER, [{"Department": "Oncology"}]))
    assert confirm(client, eng2, p["id"]).status_code == 200
    assert sql("SELECT hospital_id::text FROM departments WHERE name = 'Oncology' ORDER BY hospital_id::text = :h",
               h=world["h2"]) == [(world["h1"],), (world["h2"],)]


def test_nothing_is_added_to_an_inactive_hospital(client, world, imp):
    """Decision 6. An engineer of an inactive hospital cannot use the API at all (401, also with a token
    issued before); an administrator's rows for that hospital are rejected."""
    eng, admin = auth(client, imp["eng2"]), auth(client, world["admin"])    # H2 engineer; admin of H1
    sql("UPDATE hospitals SET is_active = false WHERE id = :h", h=world["h2"])
    try:
        assert upload(client, eng, "structure", csv_bytes(STRUCTURE_HEADER, [{"Department": "Closed ward"}])
                      ).status_code == 401
        p = preview_ok(client, admin, "structure", csv_bytes(STRUCTURE_HEADER, [
            {"Hospital Code": "H2", "Department": "Closed ward"}]))
        assert p["errors"][0]["field"] == "hospital_code" and "inactive" in p["errors"][0]["message"]
    finally:
        sql("UPDATE hospitals SET is_active = true WHERE id = :h", h=world["h2"])


def test_other_roles_still_cannot_import_structure(client, world, imp):
    admin_preview = preview_ok(client, auth(client, world["admin"]), "structure",
                               csv_bytes(STRUCTURE_HEADER, [{"Hospital Code": "H1", "Department": "Admins only"}]))
    for who in ("tech", "staff"):
        headers = auth(client, world[who])
        r = upload(client, headers, "structure", csv_bytes(STRUCTURE_HEADER, [{"Department": "X"}]))
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden", who
        assert confirm(client, headers, admin_preview["id"]).status_code == 404     # previews stay private
        assert client.get(f"{API}/imports/templates/structure", headers=headers).status_code == 403
    assert sql("SELECT count(*) FROM departments WHERE name IN ('X', 'Admins only')")[0][0] == 0


def test_structure_crud_api_stays_admin_only(client, world, imp):
    """Opening the structure IMPORT to engineers grants nothing on the structure API."""
    eng = auth(client, imp["eng"])
    loc = imp["loc"]
    checks = [
        ("post", "/departments", {"hospital_id": world["h1"], "name": "Via API"}),
        ("patch", f"/departments/{world['icu']}", {"name": "Renamed"}),
        ("delete", f"/departments/{world['icu']}", None),
        ("post", "/locations", {"hospital_id": world["h1"], "building": "Via API"}),
        ("patch", f"/locations/{loc}", {"room": "999"}),
        ("delete", f"/locations/{loc}", None),
        ("post", "/hospitals", {"name": "New", "code": "NEW"}),
        ("patch", f"/hospitals/{world['h1']}", {"name": "Renamed"}),
    ]
    for who in ("eng", "tech", "staff"):
        headers = eng if who == "eng" else auth(client, world[who])
        for method, path, body in checks:
            kwargs = {"json": body} if body is not None else {}
            r = getattr(client, method)(f"{API}{path}", headers=headers, **kwargs)
            assert r.status_code == 403, (who, method, path, r.status_code)
    assert sql("SELECT name FROM departments WHERE id = :d", d=world["icu"]) == [("ICU",)]
    assert sql("SELECT count(*) FROM locations WHERE id = :l", l=loc)[0][0] == 1
    admin = auth(client, world["admin"])                                                # unchanged for admins
    assert client.post(f"{API}/departments", headers=admin, json={"hospital_id": world["h1"],
                                                                   "name": "Via API"}).status_code == 201


# ---- maintenance history -------------------------------------------------------------------------------------
def test_maintenance_history_import(client, world, imp):
    admin = auth(client, world["admin"])
    assert confirm(client, admin, preview_ok(client, admin, "devices", dev_csv(new_device(imp, "MH-1")))["id"]).status_code == 200
    header = ["Hospital Code", "Device Code", "Maintenance Type", "Performed At", "Performed By", "Description"]
    good = {"Hospital Code": "H1", "Device Code": "mh-1", "Maintenance Type": imp["mtype"].lower(),
            "Performed At": "2025-06-01", "Performed By": world["tech"].upper(), "Description": "Replaced filter"}
    future = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    eng = auth(client, imp["eng"])
    p = preview_ok(client, eng, "maintenance_records", csv_bytes(header, [
        good,
        {**good, "Performed At": "2025-06-02 10:30", "Performed By": imp["eng"]},
        {**good, "Performed At": future},
        {**good, "Performed At": "2025-06-03", "Performed By": "nobody@nowhere.test"},
        {**good, "Performed At": "2025-06-04", "Performed By": world["staff"]},
        {**good, "Performed At": "2025-06-05", "Performed By": imp["eng2"]},        # works at another hospital
        {**good, "Performed At": "2025-06-06", "Maintenance Type": "Magic"},
        {**good, "Device Code": "NOPE"},
        {**good, "Performed At": "2025-06-02 10:30:00", "Performed By": imp["eng"]},  # same as row 3
        {**good, "Description": ""},
    ]))
    errs = {(e["row"], e["field"]) for e in p["errors"]}
    assert errs == {(4, "performed_at"), (5, "performed_by"), (6, "performed_by"), (7, "performed_by"),
                    (8, "maintenance_type"), (9, "device_code"), (3, "performed_at"), (10, "performed_at"),
                    (11, "description")}
    p = preview_ok(client, eng, "maintenance_records", csv_bytes(header, [
        good, {**good, "Performed At": "2025-06-02 10:30", "Performed By": imp["eng"]}]))
    assert p["summary"]["create"] == 2
    assert confirm(client, eng, p["id"]).status_code == 200
    recs = sql("""SELECT r.performed_by::text, r.description, (r.performed_at AT TIME ZONE current_setting('TimeZone'))
                  FROM maintenance_records r JOIN devices d ON d.id = r.device_id WHERE d.device_code = 'MH-1'
                  ORDER BY r.performed_at""")
    assert [(r[0], r[1]) for r in recs] == [(world["tech_id"], "Replaced filter"), (imp["eng_id"], "Replaced filter")]
    assert recs[0][2] == datetime(2025, 6, 1, 0, 0) and recs[1][2] == datetime(2025, 6, 2, 10, 30)  # local wall time
    assert len([a for a in audits(world["org"], "maintenance_records") if a.action.value == "insert"]) == 2
    # the same file again: already there, nothing to do
    p = preview_ok(client, eng, "maintenance_records", csv_bytes(header, [good]))
    assert p["summary"]["unchanged"] == 1 and p["summary"]["create"] == 0


# ---- files ----------------------------------------------------------------------------------------------------
def test_template_round_trip_as_xlsx(client, world, imp):
    from openpyxl import load_workbook
    admin = auth(client, world["admin"])
    r = client.get(f"{API}/imports/templates/devices", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "imedora-devices-template.xlsx" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Import", "Columns"]
    ws = wb["Import"]
    assert [c.value for c in ws[1]] == DEVICE_HEADER
    typed = {2: ["H1", "0012", "From Excel", "ICU", None, None, None, imp["manufacturer"], "V-100", 12345, None,
                 "active", "medium", datetime(2024, 1, 2), date(2026, 1, 2)],
             4: ["H1", "XL-2", "Formula", "ICU", None, None, None, imp["manufacturer"], "V-100", "=1+1"]}  # row 3 empty
    for row, values in typed.items():
        for col, value in enumerate(values, start=1):
            ws.cell(row=row, column=col, value=value)
    out = io.BytesIO()
    wb.save(out)
    p = preview_ok(client, admin, "devices", out.getvalue(), name="register.xlsx",
                   ctype="application/octet-stream")
    assert p["format"] == "xlsx" and p["summary"]["total"] == 2
    assert p["errors"] == [{"row": 4, "field": "serial_number", "message": "Formulas are not accepted; type the value itself."}]
    row = rows_of(client, admin, p["id"])[0]
    assert row["key"] == "0012" and row["changes"]["serial_number"]["new"] == "12345"
    assert row["changes"]["installation_date"]["new"] == "2024-01-02"
    r = client.get(f"{API}/imports/templates/maintenance_records?format=csv", headers=admin)
    assert r.content.startswith(b"\xef\xbb\xbfHospital Code,Device Code,Maintenance Type")


@pytest.mark.parametrize("content, status, code", [
    (b"", 422, "invalid_file"),
    (b"Device Code,Colour\nA,red\n", 422, "invalid_file"),
    (b"Name\nA\n", 422, "invalid_file"),                             # the required column is missing
    (b"Device Code\n", 422, "invalid_file"),                         # no data rows
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100, 415, "unsupported_file"),
    (b"\x89PNG\r\n\x1a\n\0\0\0", 415, "unsupported_file"),
    ("Device Code\nكود\n".encode("cp1256"), 422, "invalid_file"),
])
def test_unreadable_files_are_refused_with_a_clear_error(client, world, imp, content, status, code):
    r = upload(client, auth(client, world["admin"]), "devices", content)
    assert r.status_code == status and r.json()["error"]["code"] == code, r.text


def test_unknown_columns_are_listed(client, world, imp):
    r = upload(client, auth(client, world["admin"]), "devices", b"Device Code;Colour;Serial Nuber\nA;red;1\n")
    assert r.status_code == 422
    assert [d["field"] for d in r.json()["error"]["details"]] == ["colour", "serial_nuber"]


def test_size_and_row_limits(client, world, imp, monkeypatch):
    from app.core.config import get_settings
    admin = auth(client, world["admin"])
    monkeypatch.setattr(get_settings(), "import_max_rows", 3)
    r = upload(client, admin, "devices", dev_csv(*[new_device(imp, f"L-{i}") for i in range(4)]))
    assert r.status_code == 422 and "more than 3 data rows" in r.json()["error"]["message"]
    monkeypatch.setattr(get_settings(), "import_max_mb", 1)
    r = upload(client, admin, "devices", b"Device Code\n" + b"A\n" * 600_000)
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"


def test_a_large_register_imports_in_one_go(client, world, imp):
    admin = auth(client, world["admin"])
    n = 1000
    p = preview_ok(client, admin, "devices", dev_csv(*[new_device(imp, f"BULK-{i:04d}", **{"Serial Number": f"S{i}"})
                                                       for i in range(n)]))
    assert p["summary"]["create"] == n
    assert confirm(client, admin, p["id"]).status_code == 200
    assert len(devices(world["org"])) == n
    p = preview_ok(client, admin, "devices", dev_csv(*[{"Hospital Code": "H1", "Device Code": f"BULK-{i:04d}",
                                                        "Criticality": "critical"} for i in range(n)]))
    assert p["summary"]["update"] == n
    assert confirm(client, admin, p["id"]).status_code == 200
    assert {d.criticality.value for d in devices(world["org"]).values()} == {"critical"}
