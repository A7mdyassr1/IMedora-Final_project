"""Demo inventory: 20 parts, safe to run twice, deletes nothing, the ledger explains every quantity.
PostgreSQL only (fixtures: tests/contract_scene.py, tests/parts_scene.py)."""
import uuid

import pytest
from sqlalchemy import select, text

from app.core.database import get_session_factory
from app.models import Hospital, User
from scripts.demo.seed_contracts import Stop
from scripts.demo.seed_inventory import PARTS, InventorySeed, main
from tests.contract_scene import contracts  # noqa: F401
from tests.parts_scene import stock  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat, make_device  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API

COUNTS = ("part_inventory", "stock_movements", "maintenance_records", "maintenance_companies", "stock_counts", "notifications", "audit_logs")


def seed(world, apply=True):
    with get_session_factory()() as db:
        admin = db.scalar(select(User).where(User.organization_id == uuid.UUID(world["org"]), User.email == world["admin"]))
        return InventorySeed(db, admin, db.get(Hospital, uuid.UUID(world["h1"])), apply, say=lambda *_: None).run()


@pytest.fixture
def demo(contracts, stock):
    if stock["sql"]("SELECT 1 FROM parts WHERE part_number LIKE 'DEMO-%' LIMIT 1"):
        pytest.skip("this database already has the demo parts")
    yield stock
    with get_session_factory()() as db:  # the global catalog: the test's rows only (there were none before)
        orgs = [uuid.UUID(stock["world"]["org"]), uuid.UUID(stock["world"]["other"])]
        for sql in ("DELETE FROM stock_movements WHERE organization_id = ANY(:o)", "DELETE FROM stock_counts WHERE organization_id = ANY(:o)",
                    "DELETE FROM maintenance_records WHERE organization_id = ANY(:o)", "DELETE FROM part_inventory WHERE organization_id = ANY(:o)"):
            db.execute(text(sql), {"o": orgs})
        db.execute(text("DELETE FROM parts WHERE part_number LIKE 'DEMO-%'"))
        db.commit()


def test_seed_twice(client, demo):
    h, world, sql = demo["h"], demo["world"], demo["sql"]
    own = demo["stock_row"](demo["part"]("Own part")["id"], quantity=3)
    make_device(client, h["admin"], world, demo["cat"], name="Third", device_code="S-THIRD")
    assert sql("SELECT 1 FROM maintenance_types WHERE lower(name) = 'corrective'") or sql(
        "INSERT INTO maintenance_types (name) VALUES ('corrective') RETURNING 1")

    def counts():
        return {t: sql(f"SELECT count(*) FROM {t} WHERE organization_id = :o", o=world["org"])[0][0] for t in COUNTS}
    before = counts()
    assert seed(world, apply=False)["parts"] == len(PARTS) == 20 and counts() == before
    assert seed(world)["stock rows"] == 20
    first = counts()
    assert seed(world) == {"parts": 0, "stock rows": 0, "receipts": 0, "uses": 0} and counts() == first
    s = client.get(f"{API}/inventory/summary", headers=h["admin"], params={"q": "DEMO-", "hospital_id": world["h1"]}).json()
    assert s["parts"] == 20 and s["low_stock"] >= 3 and s["out_of_stock"] >= 2 and s["unpriced"] == 1 and float(s["total_value"]) > 0
    assert sql("SELECT count(*) FROM part_inventory i WHERE organization_id = :o AND quantity_on_hand <> (SELECT COALESCE(sum(quantity_change), 0) "
               "FROM stock_movements m WHERE m.inventory_id = i.id)", o=world["org"]) == [(0,)]
    photos = client.get(f"{API}/parts", headers=h["admin"], params={"q": "DEMO-", "page_size": 100}).json()["items"]
    assert sum(bool(p["main_photo_id"]) for p in photos) == 17
    assert client.get(f"{API}/inventory/{own['id']}", headers=h["admin"]).json() == own


def test_stops_before_writing(contracts, demo, capsys):
    with pytest.raises(Stop):
        seed(demo["world"])
    assert demo["sql"]("SELECT count(*) FROM parts WHERE part_number LIKE 'DEMO-%'") == [(0,)]
    assert main(["--hospital", "x", "--admin", demo["world"]["admin"], "--apply", "--database", "some_other_db"]) == 2
