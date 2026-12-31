"""The graduation dataset: complete and consistent, all or nothing, refused where data exists, readable by each role through
the API. Every write happens in one connection's transaction that is rolled back. PostgreSQL only."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db, get_engine
from app.models import Hospital, Organization, Role, User
from app.core.security import hash_password
from scripts.demo import seed_graduation as grad
from scripts.demo.seed_contracts import Stop
from scripts.demo.validate_graduation import COUNTS, check
from tests.world import API, world  # noqa: F401

PW = "Graduation-Horse-27"


@pytest.fixture
def empty(world):  # noqa: F811
    """A connection with an open transaction and a new, empty hospital with its administrator. Rolled back at the end."""
    sfx = uuid.uuid4().hex[:8]
    with get_engine().connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
            org = Organization(name=f"Grad {sfx}", code=f"GR-{sfx}")
            db.add(org)
            db.flush()
            hospital = Hospital(organization_id=org.id, name="Graduation", code=f"G{sfx}")
            db.add(hospital)
            db.flush()
            role = db.scalar(select(Role.id).where(Role.name == "admin"))
            admin = User(organization_id=org.id, hospital_id=hospital.id, role_id=role, full_name="Admin", is_active=True,
                         email=f"admin@{sfx}.example", password_hash=hash_password(PW))
            db.add(admin)
            db.commit()
            ids = dict(connection=connection, admin_id=admin.id, hospital_id=hospital.id, email_domain=f"{sfx}.example")
        yield ids
        transaction.rollback()


def rows(connection, query, **params):
    return connection.execute(text(query), params).all()


def stored_files():
    root = get_settings().storage_dir
    return {p for p in __import__("pathlib").Path(root).rglob("*") if p.is_file()}


def test_the_dataset_is_complete_consistent_and_readable(empty, app, client):
    c, hid = empty["connection"], empty["hospital_id"]
    before = stored_files()
    try:
        found = grad.seed(**empty, password=PW)
        assert {k: found[k] for k in COUNTS} == COUNTS and found["users"] == 6
        assert dict(rows(c, "SELECT status::text, count(*) FROM maintenance_tickets WHERE hospital_id = :h GROUP BY 1", h=hid)) == {
            "open": 2, "assigned": 2, "in_progress": 2, "waiting_for_parts": 1, "resolved": 2, "closed": 4, "cancelled": 1}
        assert rows(c, "SELECT count(*) FILTER (WHERE ticket_id IS NOT NULL), count(*) FILTER (WHERE schedule_id IS NOT NULL), "
                       "count(*) FILTER (WHERE contract_id IS NOT NULL) FROM maintenance_records WHERE hospital_id = :h", h=hid) == [(8, 14, 6)]
        # the story's times: spread over the past, none in the future, and the audit log follows them
        oldest, newest = rows(c, "SELECT min(created_at), max(created_at) FROM audit_logs WHERE organization_id = "
                                 "(SELECT organization_id FROM hospitals WHERE id = :h)", h=hid)[0]
        now = datetime.now(timezone.utc)
        assert now - oldest > timedelta(days=400) and newest < now - timedelta(hours=1)      # no row has the time of the seeding
        assert rows(c, "SELECT count(*) FROM maintenance_tickets t WHERE hospital_id = :h AND NOT EXISTS (SELECT 1 FROM audit_logs a "
                       "WHERE a.record_id = t.id AND a.action = 'insert' AND a.created_at = t.created_at)", h=hid) == [(0,)]
        # passwords are nowhere in the audit log
        assert rows(c, "SELECT count(*) FROM audit_logs WHERE new_values::text ILIKE '%password_hash%' OR new_values::text LIKE :p", p=f"%{PW}%") == [(0,)]

        def same_connection():
            with Session(bind=c, join_transaction_mode="create_savepoint", autoflush=False, expire_on_commit=False) as db:
                yield db
        app.dependency_overrides[get_db] = same_connection

        def get(who, path, status=200):
            r = client.post(f"{API}/auth/login", json={"identifier": f"{who}@{empty['email_domain']}", "password": PW})
            assert r.status_code == 200, r.text
            r = client.get(API + path, headers={"Authorization": f"Bearer {r.json()['access_token']}"})
            assert r.status_code == status, (who, path, r.text)
            return r.json()
        assert get("engineer", "/devices")["total"] == 14 and get("admin", "/maintenance-records")["total"] == 28
        assert 0 < get("nurse1", "/devices")["total"] < 14          # her own department only
        assert get("technician1", "/tickets/mine")["total"] == 0
        get("nurse1", "/maintenance-records", 403)
        overview = get("engineer", "/analytics/overview")
        assert overview["devices"]["total"] == 14 and overview["schedules"]["overdue"] == 1 and overview["inventory"]["out_of_stock_count"] == 1
        # a second run stops, and changes nothing
        count = rows(c, "SELECT count(*) FROM audit_logs")
        with pytest.raises(Stop, match="already has data"):
            grad.seed(**empty, password=PW)
        assert rows(c, "SELECT count(*) FROM audit_logs") == count
        # the check notices a broken row
        c.execute(text("UPDATE part_inventory SET quantity_on_hand = quantity_on_hand + 1 WHERE hospital_id = :h"), {"h": hid})
        with Session(bind=c, join_transaction_mode="create_savepoint") as db:
            assert check(db, hid)[1] == ["12 rows break: the stock equals its ledger"]
    finally:
        app.dependency_overrides.pop(get_db, None)
        for path in stored_files() - before:
            path.unlink()


def test_a_failed_check_leaves_no_file_behind(empty, monkeypatch):
    before = stored_files()
    monkeypatch.setattr(grad, "check", lambda *_: (len(stored_files() - before), ["made up"]) if stored_files() - before else ({}, []))
    with pytest.raises(Stop, match="made up"):
        grad.seed(**empty, password=PW)
    assert stored_files() == before


def test_the_command_writes_only_with_the_right_database_name(world, capsys):  # noqa: F811
    args = ["--hospital", "H1", "--admin", world["admin"]]
    assert grad.main([*args, "--apply", "--database", "some_other_db"]) == 2
    assert grad.main(args) == 1 and "already has data" in capsys.readouterr().err      # the shared hospital has a department
    assert grad.main(["--hospital", "none", "--admin", world["admin"]]) == 2
