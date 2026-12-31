"""Demo contracts: every status, safe to run twice, deletes nothing, refuses the wrong database.
PostgreSQL only (fixtures: tests/contract_scene.py)."""
import uuid

import pytest
from sqlalchemy import select

from app.core.database import get_session_factory
from app.models import Hospital, User
from scripts.demo.seed_contracts import Seed, Stop, main
from tests.contract_scene import contracts  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat, make_device  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API

COUNTS = ("maintenance_companies", "maintenance_contracts", "contract_devices", "maintenance_records", "attachments", "contract_amendments", "audit_logs")


def seed(world, apply=True, **kw):
    with get_session_factory()() as db:
        admin = db.scalar(select(User).where(User.organization_id == uuid.UUID(world["org"]), User.email == world["admin"]))
        return Seed(db, admin, db.get(Hospital, uuid.UUID(world["h1"])), apply, say=lambda *_: None).run(**kw)


def test_every_status_and_a_second_run_changes_nothing(client, contracts):
    h, world, sql = contracts["h"], contracts["world"], contracts["sql"]
    kept = contracts["contract"]()  # something of the users' own
    make_device(client, h["admin"], world, contracts["cat"], name="Third", device_code="S-THIRD")
    prev = sql("SELECT id::text FROM maintenance_types WHERE lower(name) = 'preventive'") or sql(
        "INSERT INTO maintenance_types (name) VALUES ('preventive') RETURNING id::text")
    assert prev

    def counts():
        return {t: sql(f"SELECT count(*) FROM {t} WHERE organization_id = :o", o=world["org"])[0][0] for t in COUNTS}
    before = counts()
    assert seed(world, apply=False) == {"companies": 3, "contracts": 6, "visits": 9} and counts() == before
    assert seed(world) == {"companies": 3, "contracts": 6, "visits": 9}
    first = counts()
    assert first["maintenance_companies"] == before["maintenance_companies"] + 3
    summary = client.get(f"{API}/maintenance-contracts/summary", headers=h["admin"], params={"search": "DEMO-"}).json()
    assert summary["by_status"] == {"draft": 1, "upcoming": 1, "active": 1, "expiring_soon": 1, "expired": 1, "cancelled": 1}
    logos = client.get(f"{API}/maintenance-companies", headers=h["admin"], params={"search": "التجريبية"}).json()["items"]
    assert len(logos) == 3 and all(c["logo_version"] for c in logos)
    assert seed(world) == {"companies": 0, "contracts": 0, "visits": 0} and counts() == first
    assert client.get(f"{API}/maintenance-contracts/{kept['id']}", headers=h["admin"]).json() == kept


def test_stops_before_writing_when_something_is_missing(contracts):
    world, sql = contracts["world"], contracts["sql"]
    sql("UPDATE devices SET deleted_at = now() WHERE hospital_id = :h AND device_code <> 'S-ICU'", h=world["h1"])
    with pytest.raises(Stop):
        seed(world)
    assert sql("SELECT count(*) FROM maintenance_companies WHERE organization_id = :o", o=world["org"])[0][0] == 0


def test_the_command_refuses_another_database(contracts, capsys):
    world = contracts["world"]
    assert main(["--hospital", "x", "--admin", world["admin"], "--apply", "--database", "some_other_db"]) == 2
    assert "Stopped" in capsys.readouterr().err
    assert main(["--hospital", "x", "--admin", world["staff"]]) == 2
