"""Demo devices: safe to run twice, nothing existing changes, and the contract and inventory seeds then use them.
PostgreSQL only (fixtures: tests/contract_scene.py)."""
import uuid

import pytest
from sqlalchemy import select

from app.core.database import get_session_factory
from app.models import Hospital, User
from scripts.demo.seed_devices import DEVICES, DeviceSeed, main
from tests.contract_scene import contracts  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat, make_device  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API

CODES = [row[0] for row in DEVICES]


def seed(world, apply=True):
    with get_session_factory()() as db:
        admin = db.scalar(select(User).where(User.organization_id == uuid.UUID(world["org"]), User.email == world["admin"]))
        return DeviceSeed(db, admin, db.get(Hospital, uuid.UUID(world["h1"])), apply, say=lambda *_: None).run()


def test_seed_twice(client, contracts):
    h, world, sql = contracts["h"], contracts["world"], contracts["sql"]
    assert sql("SELECT 1 FROM maintenance_types WHERE lower(name) = 'preventive'") or sql(
        "INSERT INTO maintenance_types (name) VALUES ('preventive') RETURNING 1")

    def rows(table):
        return {str(i): text for i, text in sql(f"SELECT id, t::text FROM {table} t WHERE organization_id = :o", o=world["org"])}
    before = {t: rows(t) for t in ("devices", "maintenance_schedules")}
    assert seed(world, apply=False) == {"devices": 4, "schedules": 4} and {t: rows(t) for t in before} == before
    assert seed(world) == {"devices": 4, "schedules": 4}
    first = {t: rows(t) for t in before}
    for table, old in before.items():
        assert len(first[table]) == len(old) + 4 and old.items() <= first[table].items()  # what was there is unchanged
    assert seed(world) == {"devices": 0, "schedules": 0} and {t: rows(t) for t in before} == first
    found = client.get(f"{API}/devices", headers=h["admin"], params={"q": "DEMO-DEV-", "page_size": 100}).json()["items"]
    assert sorted(d["device_code"] for d in found) == CODES and all(d["qr_identifier"] and d["next_maintenance_due_date"] for d in found)


def test_another_database_name_stops_before_writing(contracts):
    assert main(["--hospital", "x", "--admin", contracts["world"]["admin"], "--apply", "--database", "some_other_db"]) == 2
    assert contracts["sql"]("SELECT count(*) FROM devices WHERE organization_id = :o AND device_code LIKE 'DEMO-DEV-%'",
                            o=contracts["world"]["org"]) == [(0,)]


def test_the_codes_sort_before_the_existing_demo_monitors():
    assert CODES == sorted(CODES) and all(code < "DEMO-MON-01" for code in CODES)
