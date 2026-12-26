"""Prices, average cost, movements, transfers, stock counts, purchase list, notifications and roles (migration 0012)
against real PostgreSQL. Fixtures: tests/parts_scene.py and tests/contract_scene.py."""
import threading
import time
import uuid
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import get_session_factory
from app.services.stock_costs import amount, blend, total
from tests.contract_scene import contracts  # noqa: F401
from tests.parts_scene import stock  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API

PRICE_FIELDS = ("average_cost", "value", "target_price")


def err(r, status, code=None):
    assert r.status_code == status, r.text
    assert code is None or r.json()["error"]["code"] == code, r.text
    return r.json()["error"]


@pytest.fixture
def inv(contracts, stock, client):
    """A supplier and helpers; everything at H1 is done by its engineer."""
    h = stock["h"]
    supplier = contracts["company"]().json()["id"]
    kind = stock["mtype"]("corrective-l")

    def receive(row, quantity, price, headers=None, **over):
        return client.post(f"{API}/inventory/{row['id']}/receipts", headers=headers or h["eng_h1"], json={
            "quantity": quantity, "unit_price": str(price), "supplier_id": supplier, "received_on": contracts["day"](0),
            "invoice_number": "INV-1", **over})

    def use(part, quantity, headers=None, device="icu"):
        return client.post(f"{API}/maintenance-records", headers=headers or h["eng_h1"], json={
            "device_id": stock["d"][device]["id"], "maintenance_type_id": kind, "description": "Replaced a part",
            "parts": [{"part_id": part["id"], "quantity": quantity}]})

    def get(row, headers=None):
        return client.get(f"{API}/inventory/{row['id']}", headers=headers or h["eng_h1"]).json()

    def moves(**params):
        r = client.get(f"{API}/stock-movements", headers=params.pop("headers", h["admin"]), params={"page_size": 100, "order": "asc", **params})
        assert r.status_code == 200, r.text
        return r.json()["items"]

    def adjust(row, kind, change, headers=None):
        return client.post(f"{API}/inventory/{row['id']}/adjustments", headers=headers or h["eng_h1"],
                           json={"kind": kind, "quantity_change": change, "reason": "test"})

    def notices():
        return stock["sql"]("SELECT u.email, n.title, n.body FROM notifications n JOIN users u ON u.id = n.user_id "
                            "WHERE n.organization_id = :o AND n.notification_type = 'part_low_stock' ORDER BY n.created_at",
                            o=stock["world"]["org"])
    yield dict(stock, supplier=supplier, receive=receive, use=use, get=get, moves=moves, adjust=adjust, notices=notices,
               day=contracts["day"], company=contracts["company"])
    # whatever a test did: the ledger explains every quantity in both test organizations
    bad = stock["sql"]("SELECT i.id FROM part_inventory i LEFT JOIN stock_movements m ON m.inventory_id = i.id "
                       "WHERE i.organization_id = ANY(CAST(:o AS uuid[])) GROUP BY i.id "
                       "HAVING i.quantity_on_hand <> COALESCE(sum(m.quantity_change), 0)",
                       o=[stock["world"]["org"], stock["world"]["other"]])
    assert bad == []


def test_cost_arithmetic():
    assert blend(10, D("100"), 10, D("200")) == D("150.0000")
    assert blend(0, None, 3, D("9.99")) == D("9.9900") and blend(0, D("50"), 2, D("70")) == D("70.0000")
    assert blend(3, D("10"), 4, D("10.01")) == D("10.0057")
    assert amount(3, D("10.0057")) == D("30.02") and amount(3, None) is None
    assert total([(2, D("1.005")), (1, None)]) == (D("2.01"), 1) and total([]) == (D("0.00"), 0)


def test_the_required_example(client, inv):
    part = inv["part"]("Pump")
    row = inv["stock_row"](part["id"], quantity=0)
    assert inv["receive"](row, 10, 100).json()["inventory"]["average_cost"] == "100.0000"
    r = inv["receive"](row, 10, 200).json()
    assert r["inventory"]["average_cost"] == "150.0000" and r["previous_average_cost"] == "100.0000"
    record = inv["use"](part, 4).json()
    now = inv["get"](row)
    assert (now["quantity_on_hand"], now["value"]) == (16, "2400.00")
    assert (record["parts"][0]["unit_cost"], record["parts"][0]["cost"], record["parts_cost"]) == ("150.0000", "600.00", "600.00")
    assert inv["receive"](row, 4, 900).json()["inventory"]["average_cost"] == "300.0000"
    again = client.get(f"{API}/maintenance-records/{record['id']}", headers=inv["h"]["eng_h1"]).json()
    assert again["parts_cost"] == "600.00" and again["parts"][0]["unit_cost"] == "150.0000"
    device = client.get(f"{API}/devices/{inv['d']['icu']['id']}/parts-cost", headers=inv["h"]["eng_h1"]).json()
    assert (device["total"], device["lines"], device["lines_without_price"]) == ("600.00", 1, 0)
    ledger = inv["moves"](inventory_id=row["id"])
    assert [(m["kind"], m["quantity_change"], m["quantity_before"], m["quantity_after"], m["unit_cost"]) for m in ledger] == [
        ("restock", 10, 0, 10, "100.0000"), ("restock", 10, 10, 20, "200.0000"), ("usage", -4, 20, 16, "150.0000"),
        ("restock", 4, 16, 20, "900.0000")]
    assert ledger[0]["supplier"]["id"] == inv["supplier"] and ledger[0]["invoice_number"] == "INV-1"
    assert ledger[2]["maintenance_record_id"] == record["id"] and ledger[2]["value"] == "-600.00" and ledger[2]["by"]


def test_correcting_usage_returns_units_at_their_saved_cost(client, inv):
    part = inv["part"]("Valve")
    row = inv["stock_row"](part["id"], quantity=10, )
    client.post(f"{API}/inventory/{row['id']}/opening-cost", headers=inv["h"]["eng_h1"], json={"unit_cost": "100", "reason": "invoice"})
    record = inv["use"](part, 4).json()
    inv["receive"](row, 6, 200)                       # 6 @ 100 + 6 @ 200 -> 150
    url = f"{API}/maintenance-records/{record['id']}/parts/{part['id']}"
    r = client.patch(url, headers=inv["h"]["eng_h1"], json={"quantity": 2})
    assert r.json()["parts_cost"] == "200.00"         # the saved cost did not change
    assert inv["get"](row)["average_cost"] == "142.8571" and inv["get"](row)["quantity_on_hand"] == 14
    assert client.delete(url, headers=inv["h"]["eng_h1"]).json()["parts_cost"] is None
    assert inv["get"](row)["quantity_on_hand"] == 16
    assert [m["kind"] for m in inv["moves"](inventory_id=row["id"])] == [
        "opening", "opening_cost", "usage", "restock", "usage_change", "usage_return"]


def test_unpriced_stock_is_never_zero(client, inv):
    h, part = inv["h"], inv["part"]("Hose")
    row = inv["stock_row"](part["id"], quantity=5)
    assert inv["get"](row)["average_cost"] is None and inv["get"](row)["value"] is None
    summary = client.get(f"{API}/inventory/summary", headers=h["eng_h1"]).json()
    assert summary["total_value"] == "0.00" and summary["unpriced"] == 1
    record = inv["use"](part, 1).json()
    assert record["parts"][0]["cost"] is None and record["parts_cost"] == "0.00" and record["parts_without_price"] == 1
    err(inv["receive"](row, 5, 10), 409, "opening_cost_required")
    url = f"{API}/inventory/{row['id']}/opening-cost"
    for value in ("0", "-1", "1.234", "NaN"):
        err(client.post(url, headers=h["eng_h1"], json={"unit_cost": value, "reason": "x"}), 422)
    err(client.post(url, headers=h["eng_h1"], json={"unit_cost": "20"}), 422)  # a reason is required
    err(client.post(url, headers=h["tech_h1"], json={"unit_cost": "20", "reason": "x"}), 403)
    assert client.post(url, headers=h["eng_h1"], json={"unit_cost": "20", "reason": "old invoice"}).json()["value"] == "80.00"
    err(client.post(url, headers=h["eng_h1"], json={"unit_cost": "30", "reason": "again"}), 409)
    audit = inv["sql"]("SELECT new_values->'movement'->>'reason' FROM audit_logs WHERE record_id = :i "
                       "AND new_values->'movement'->>'kind' = 'opening_cost'", i=row["id"])
    assert audit == [("old invoice",)]
    assert inv["receive"](row, 4, 40).json()["inventory"]["average_cost"] == "30.0000"
    old = client.get(f"{API}/maintenance-records/{record['id']}", headers=h["eng_h1"]).json()
    assert old["parts"][0]["unit_cost"] is None  # used before a price was known: stays "no price"


def test_receipt_rules_and_target_price_warning(client, inv):
    h, part = inv["h"], inv["part"]("Board")
    row = inv["stock_row"](part["id"], quantity=0)
    r = client.patch(f"{API}/inventory/{row['id']}", headers=h["eng_h1"], json={"target_price": "80", "store": " A ", "shelf": ""})
    assert r.json()["target_price"] == "80.00" and r.json()["store"] == "A" and r.json()["shelf"] is None
    r = inv["receive"](row, 1, 100).json()
    assert r["price_warning"] == {"target_price": "80.00", "unit_price": "100", "difference": "20.00", "percent": "25.0"}
    assert r["inventory"]["quantity_on_hand"] == 1  # a warning, not a refusal
    assert inv["receive"](row, 1, 80).json()["price_warning"] is None
    err(inv["receive"](row, 1, 10, received_on=inv["day"](2)), 422)
    err(inv["receive"](row, 1, 10, supplier_id=str(uuid.uuid4())), 400)
    err(inv["receive"](row, 1, 0), 422)
    err(inv["receive"](row, 0, 10), 422)
    err(client.post(f"{API}/inventory/{row['id']}/receipts", headers=h["eng_h1"],
                    json={"quantity": 1, "supplier_id": inv["supplier"], "received_on": inv["day"](0)}), 422)
    client.patch(f"{API}/maintenance-companies/{inv['supplier']}", headers=h["admin"], json={"is_active": False})
    err(inv["receive"](row, 1, 10), 400)
    r = client.patch(f"{API}/inventory/{row['id']}", headers=h["eng_h1"], json={"average_cost": "1"})
    err(r, 422)  # nobody types the average
    err(client.patch(f"{API}/inventory/{row['id']}", headers=h["eng_h1"], json={"reorder_threshold": 5, "target_quantity": 3}), 422)
    err(client.patch(f"{API}/inventory/{row['id']}", headers=h["eng_h1"], json={}), 422)


def test_loss_and_correction(client, inv):
    part = inv["part"]("Lamp")
    row = inv["stock_row"](part["id"], quantity=0)
    inv["receive"](row, 5, 10)
    err(inv["adjust"](row, "loss", 1), 422)
    assert inv["adjust"](row, "loss", -2).json()["value"] == "30.00"
    assert inv["adjust"](row, "correction", 1).json()["average_cost"] == "10.0000"
    err(inv["adjust"](row, "loss", -9), 409, "insufficient_stock")
    assert [m["value"] for m in inv["moves"](inventory_id=row["id"])] == ["50.00", "-20.00", None]


def test_transfer_moves_both_hospitals_or_neither(client, inv, monkeypatch):
    h, world, part = inv["h"], inv["world"], inv["part"]("Module")
    row = inv["stock_row"](part["id"], quantity=0)
    inv["receive"](row, 10, 100)
    body = {"inventory_id": row["id"], "to_hospital_id": world["h2"], "quantity": 4, "reason": "urgent"}
    url = f"{API}/inventory/transfers"
    for who in ("eng_h1", "tech_h1", "dept_icu"):
        err(client.post(url, headers=h[who], json=body), 403)
    err(client.post(url, headers=h["admin"], json={**body, "quantity": 11}), 409, "insufficient_stock")
    for bad in (world["h1"], world["oh"], str(uuid.uuid4())):
        err(client.post(url, headers=h["admin"], json={**body, "to_hospital_id": bad}), 400)
    assert client.get(f"{API}/inventory", headers=h["eng_h2"], params={"part_id": part["id"]}).json()["total"] == 0

    # a failure after the source changed: nothing of the transfer stays
    from app.services.inventory_service import StockLedger
    real = StockLedger.changed

    def broken(self, actor, stock_row, before, kind, *a, **k):
        if kind.value == "transfer_in":
            raise RuntimeError("boom")
        return real(self, actor, stock_row, before, kind, *a, **k)
    monkeypatch.setattr(StockLedger, "changed", broken)
    with TestClient(client.app, raise_server_exceptions=False) as c:
        assert c.post(url, headers=h["admin"], json=body).status_code == 500
    monkeypatch.setattr(StockLedger, "changed", real)
    assert inv["quantity"](row["id"]) == 10
    assert client.get(f"{API}/inventory", headers=h["eng_h2"], params={"part_id": part["id"]}).json()["total"] == 0
    assert len(inv["moves"](part_id=part["id"])) == 1

    source, dest = client.post(url, headers=h["admin"], json=body).json()
    assert (source["quantity_on_hand"], dest["quantity_on_hand"], dest["average_cost"]) == (6, 4, "100.0000")
    inv["receive"](dest, 4, 200, headers=h["eng_h2"])
    source, dest = client.post(url, headers=h["admin"], json=body).json()
    assert (source["quantity_on_hand"], dest["quantity_on_hand"], dest["average_cost"]) == (2, 12, "133.3333")
    pair = [m for m in inv["moves"](part_id=part["id"]) if m["kind"].startswith("transfer")]
    assert len({m["transfer_id"] for m in pair}) == 2 and [m["quantity_change"] for m in pair] == [-4, 4, -4, 4]
    assert pair[0]["other_hospital"]["id"] == world["h2"] and pair[1]["other_hospital"]["id"] == world["h1"]


def test_transfer_never_mixes_priced_and_unpriced_stock(client, inv):
    part = inv["part"]("Relay")
    a, b = inv["stock_row"](part["id"], quantity=5), inv["stock_row"](part["id"], "h2", quantity=5)
    body = {"inventory_id": a["id"], "to_hospital_id": inv["world"]["h2"], "quantity": 1, "reason": "x"}
    client.post(f"{API}/inventory/{a['id']}/opening-cost", headers=inv["h"]["admin"], json={"unit_cost": "9", "reason": "x"})
    err(client.post(f"{API}/inventory/transfers", headers=inv["h"]["admin"], json=body), 409, "opening_cost_required")
    assert (inv["quantity"](a["id"]), inv["quantity"](b["id"])) == (5, 5)


def test_two_people_taking_the_last_part(client, inv):
    part = inv["part"]("Fuse")
    row = inv["stock_row"](part["id"], quantity=1)
    results = [None] * 2
    with get_session_factory()() as holder:
        holder.execute(text("SELECT id FROM part_inventory WHERE id = :i FOR UPDATE"), {"i": row["id"]})

        def run(i, who):
            results[i] = inv["use"](part, 1, headers=inv["h"][who])
        threads = [threading.Thread(target=run, args=a) for a in ((0, "eng_h1"), (1, "admin"))]
        for t in threads:
            t.start()
        time.sleep(1)
        holder.rollback()
        for t in threads:
            t.join(30)
    assert sorted(r.status_code for r in results) == [201, 409]
    err(next(r for r in results if r.status_code == 409), 409, "insufficient_stock")
    assert inv["quantity"](row["id"]) == 0 and [m["kind"] for m in inv["moves"](inventory_id=row["id"])] == ["opening", "usage"]
    used = inv["sql"]("SELECT count(*) FROM maintenance_parts WHERE part_id = :p", p=part["id"])
    assert used == [(1,)]


def test_stock_count(client, inv):
    h, url = inv["h"], f"{API}/stock-counts"
    a, b, c = (inv["part"](n) for n in ("Alpha", "Beta", "Gamma"))
    ra, rb, rc = (inv["stock_row"](p["id"], quantity=0) for p in (a, b, c))
    inv["receive"](ra, 10, 100), inv["receive"](rb, 5, 20), inv["receive"](rc, 3, 7)
    lines = [{"inventory_id": ra["id"], "counted_quantity": 8}, {"inventory_id": rb["id"], "counted_quantity": 6},
             {"inventory_id": rc["id"], "counted_quantity": 3}]
    err(client.post(url, headers=h["tech_h1"], json={"lines": lines}), 403)
    err(client.post(url, headers=h["eng_h2"], json={"lines": lines}), 400)  # not that hospital's rows
    err(client.post(url, headers=h["eng_h1"], json={"lines": lines, "hospital_id": inv["world"]["h2"]}), 400)
    r = client.post(url, headers=h["eng_h1"], json={"lines": lines, "note": "December"})
    assert r.status_code == 201, r.text
    count = r.json()
    assert (count["lines_different"], count["surplus_value"], count["shortage_value"], count["net_value"]) == (2, "20.00", "200.00", "-180.00")
    assert inv["quantity"](ra["id"]) == 10  # a draft changes nothing
    err(client.get(f"{url}/{count['id']}", headers=h["eng_h2"]), 404)
    inv["use"](a, 1)
    assert [x["changed_since"] for x in client.get(f"{url}/{count['id']}", headers=h["eng_h1"]).json()["lines"]] == [True, False, False]
    details = err(client.post(f"{url}/{count['id']}/approve", headers=h["eng_h1"]), 409, "stock_changed")["details"]
    assert details == [{"inventory_id": ra["id"], "counted_when": 10, "now": 9}] and inv["quantity"](rb["id"]) == 5
    client.put(f"{url}/{count['id']}/lines", headers=h["eng_h1"], json={"lines": lines[:1]})
    done = client.post(f"{url}/{count['id']}/approve", headers=h["eng_h1"]).json()
    assert done["status"] == "approved" and done["approved_by"] and done["note"] == "December" and done["net_value"] == "-80.00"
    assert [inv["quantity"](r["id"]) for r in (ra, rb, rc)] == [8, 6, 3]
    made = [m for m in inv["moves"]() if m["stock_count_id"] == count["id"]]
    assert sorted((m["kind"], m["quantity_change"]) for m in made) == [("correction", -1), ("correction", 1)]
    for call in (client.post(f"{url}/{count['id']}/approve", headers=h["eng_h1"]), client.post(f"{url}/{count['id']}/cancel", headers=h["eng_h1"]),
                 client.put(f"{url}/{count['id']}/lines", headers=h["eng_h1"], json={"lines": lines})):
        err(call, 409)


def test_totals_filters_sorting_and_pages(client, inv):
    h, world = inv["h"], inv["world"]
    # The part numbers end in random hexadecimal digits, which can spell "a2" but never "p2": the search below finds one part.
    names = ["P1", "P2", "P3", "P4", "P5"]
    rows = {}
    for i, n in enumerate(names):
        rows[n] = inv["stock_row"](inv["part"](n)["id"], quantity=0, threshold=2)
        if i:
            inv["receive"](rows[n], i, D("33.33") * i)  # 1 @ 33.33, 2 @ 66.66, 3 @ 99.99, 4 @ 133.32
    inv["stock_row"](inv["part"]("H2only")["id"], "h2", quantity=7)
    client.patch(f"{API}/inventory/{rows['P5']['id']}", headers=h["eng_h1"], json={"store": "Main", "bin": "B-7"})
    expected = sum((i * D("33.33") * i for i in range(1, 5)), D(0))
    s = client.get(f"{API}/inventory/summary", headers=h["eng_h1"]).json()
    assert (s["parts"], s["available"], s["low_stock"], s["out_of_stock"]) == (5, 2, 2, 1)
    assert D(s["total_value"]) == expected and s["units"] == 10
    pages = [client.get(f"{API}/inventory", headers=h["eng_h1"], params={"page": p, "page_size": 2, "sort": "value", "order": "desc"}).json()
             for p in (1, 2, 3)]
    listed = [i for p in pages for i in p["items"]]
    assert {p["total"] for p in pages} == {5} and sum(D(i["value"] or 0) for i in listed) == expected
    assert [i["part"]["name"] for i in listed] == ["P5", "P4", "P3", "P2", "P1"]
    everything = client.get(f"{API}/inventory/summary", headers=h["admin"]).json()
    assert everything["parts"] == 6 and everything["unpriced"] == 1
    for params, n in (({"status": "low_stock"}, 2), ({"status": "out_of_stock"}, 1), ({"status": "available"}, 2), ({"low_stock": True}, 3),
                      ({"place": "b-7"}, 1), ({"q": "P2"}, 1), ({"category": "battery"}, 0), ({"hospital_id": world["h2"]}, 0), ({"unpriced": True}, 0)):
        listed = client.get(f"{API}/inventory", headers=h["eng_h1"], params=params).json()
        s = client.get(f"{API}/inventory/summary", headers=h["eng_h1"], params=params).json()
        assert listed["total"] == s["parts"] == n, params
        assert sum(D(i["value"] or 0) for i in listed["items"]) == D(s["total_value"]), params


def test_used_value_this_month(client, inv):
    part = inv["part"]("Disk")
    row = inv["stock_row"](part["id"], quantity=0)
    inv["receive"](row, 10, 50)
    record = inv["use"](part, 3).json()
    url = f"{API}/inventory/summary"
    assert client.get(url, headers=inv["h"]["eng_h1"]).json()["used_value_this_month"] == "150.00"
    client.patch(f"{API}/maintenance-records/{record['id']}/parts/{part['id']}", headers=inv["h"]["eng_h1"], json={"quantity": 1})
    assert client.get(url, headers=inv["h"]["eng_h1"]).json()["used_value_this_month"] == "50.00"


def test_purchase_list(client, inv):
    h, url = inv["h"], f"{API}/inventory/purchase-list"
    rows = {n: inv["stock_row"](inv["part"](n)["id"], quantity=0, threshold=2) for n in ("Pa", "Pb", "Pc", "Pd")}

    def limits(n, **body):
        assert client.patch(f"{API}/inventory/{rows[n]['id']}", headers=h["eng_h1"], json=body).status_code == 200
    inv["receive"](rows["Pa"], 1, 40, received_on=inv["day"](-1)), inv["receive"](rows["Pa"], 1, 60)
    limits("Pa", target_quantity=10)
    limits("Pb", target_quantity=5, target_price="12.50")
    limits("Pc", target_quantity=5)
    inv["receive"](rows["Pd"], 3, 5)  # above the minimum
    r = client.get(url, headers=h["eng_h1"]).json()
    got = {i["inventory"]["part"]["name"]: (i["suggested_quantity"], i["expected_price"] and D(i["expected_price"]), i["price_source"], i["line_total"])
           for i in r["items"]}
    assert got == {"Pa": (8, D(60), "last_purchase", "480.00"), "Pb": (5, D("12.50"), "target", "62.50"), "Pc": (5, None, None, None)}
    assert r["total"] == "542.50" and r["without_price"] == 1 and r["without_target"] == 0
    err(client.get(url, headers=h["tech_h1"]), 403)
    assert client.get(url, headers=h["eng_h2"]).json()["items"] == []


def test_low_stock_is_notified_once_and_again_after_a_restock(client, inv):
    part = inv["part"]("Belt")
    row = inv["stock_row"](part["id"], quantity=5, threshold=2)
    assert inv["notices"]() == []
    inv["adjust"](row, "loss", -3)
    first = inv["notices"]()
    assert len(first) == 1 and first[0][0].startswith("eng-h1-") and first[0][1] == "Low stock" and "2 on hand, minimum 2" in first[0][2]
    inv["use"](part, 1), inv["adjust"](row, "correction", -1)
    assert inv["quantity"](row["id"]) == 0 and len(inv["notices"]()) == 1  # still low: no second message
    inv["adjust"](row, "restock", 1)
    assert len(inv["notices"]()) == 1
    inv["adjust"](row, "restock", 5)
    inv["use"](part, 5)
    assert len(inv["notices"]()) == 2
    client.patch(f"{API}/inventory/{row['id']}", headers=inv["h"]["eng_h1"], json={"reorder_threshold": 0})
    assert len(inv["notices"]()) == 2


def test_technicians_never_receive_a_price(client, inv):
    h, part = inv["h"], inv["part"]("Probe")
    row = inv["stock_row"](part["id"], quantity=0)
    inv["receive"](row, 9, "123.45")
    client.patch(f"{API}/inventory/{row['id']}", headers=h["eng_h1"], json={"target_price": "100.01"})
    used = inv["use"](part, 1, headers=h["tech_h1"])
    assert used.status_code == 201, used.text
    paths = ["/inventory", f"/inventory/{row['id']}", f"/inventory/{row['id']}/movements", "/inventory/summary", "/stock-movements",
             "/parts", f"/parts/{part['id']}", "/part-usage", "/maintenance-records", f"/maintenance-records/{used.json()['id']}",
             f"/devices/{inv['d']['icu']['id']}/maintenance-records", f"/devices/{inv['d']['icu']['id']}/history"]
    for body in [used.text] + [client.get(API + p, headers=h["tech_h1"]).text for p in paths]:
        assert "123.45" not in body and "100.01" not in body and "987.60" not in body and "1111.05" not in body, body[:300]
    assert client.get(f"{API}/inventory/{row['id']}", headers=h["tech_h1"]).json()["prices_hidden"] is True
    assert used.json()["prices_hidden"] is True and used.json()["parts_cost"] is None
    assert "123.45" in client.get(f"{API}/inventory/{row['id']}", headers=h["eng_h1"]).text
    for path, params in (("/inventory", {"sort": "value"}), ("/inventory", {"sort": "average_cost"}), ("/inventory", {"unpriced": True}),
                         ("/inventory/summary", {"unpriced": True}), ("/inventory/purchase-list", {}), ("/stock-counts", {}),
                         (f"/devices/{inv['d']['icu']['id']}/parts-cost", {})):
        err(client.get(API + path, headers=h["tech_h1"], params=params), 403)
    err(inv["receive"](row, 1, 1, headers=h["tech_h1"]), 403)
    err(inv["adjust"](row, "loss", -1, headers=h["tech_h1"]), 403)
    err(client.patch(f"{API}/inventory/{row['id']}", headers=h["tech_h1"], json={"target_quantity": 3}), 403)


def test_department_users_and_other_hospitals(client, inv):
    h, part = inv["h"], inv["part"]("Clip")
    row = inv["stock_row"](part["id"], quantity=5)
    for path in ("/inventory", "/inventory/summary", "/inventory/purchase-list", "/stock-movements", "/stock-counts", "/parts",
                 f"/inventory/{row['id']}", f"/devices/{inv['d']['icu']['id']}/parts-cost"):
        err(client.get(API + path, headers=h["dept_icu"]), 403)
    err(client.get(f"{API}/inventory/{row['id']}", headers=h["eng_h2"]), 404)
    err(inv["receive"](row, 1, 1, headers=h["eng_h2"]), 404)
    err(client.post(f"{API}/inventory/{row['id']}/opening-cost", headers=h["eng_h2"], json={"unit_cost": "1", "reason": "x"}), 404)
    err(client.get(f"{API}/devices/{inv['d']['icu']['id']}/parts-cost", headers=h["eng_h2"]), 404)
    assert inv["moves"](headers=h["eng_h2"], inventory_id=row["id"]) == []


def test_the_database_refuses_an_impossible_ledger_row(inv):
    row = inv["stock_row"](inv["part"]("Nut")["id"], quantity=1)
    base = ("INSERT INTO stock_movements (organization_id, hospital_id, inventory_id, part_id, kind, quantity_change, quantity_before, "
            "quantity_after, unit_cost) SELECT organization_id, hospital_id, inventory_id, part_id, {} FROM stock_movements WHERE inventory_id = :i")
    for values in ("'loss', -1, 1, 1, NULL", "'loss', -2, 1, -1, NULL", "'restock', 1, 1, 2, 0", "'magic', 1, 1, 2, NULL",
                   "'transfer_in', 1, 1, 2, NULL", "'correction', 0, 1, 1, NULL"):
        with pytest.raises(Exception, match="ck_movement"):
            inv["sql"](base.format(values), i=row["id"])


def test_reports_match_the_api_and_hide_prices(client, inv):
    from tests.test_reports_api import issue
    from tests.pdf_text import text as pdf_text
    from openpyxl import load_workbook
    import io
    h = inv["h"]
    a, b = inv["part"]("Pump"), inv["part"]("Unpriced")
    row = inv["stock_row"](a["id"], quantity=0, threshold=20)
    inv["stock_row"](b["id"], quantity=2)
    client.patch(f"{API}/inventory/{row['id']}", headers=h["eng_h1"], json={"target_quantity": 30})
    inv["receive"](row, 10, "111.11")
    inv["use"](a, 4)
    count = client.post(f"{API}/stock-counts", headers=h["eng_h1"], json={"lines": [{"inventory_id": row["id"], "counted_quantity": 5}]}).json()

    def cells(kind, who="eng_h1", **filters):
        r = issue(client, h[who], kind, "xlsx", **filters)
        assert r.status_code == 200, r.text
        return [c for sheet in load_workbook(io.BytesIO(r.content)) for line in sheet.iter_rows(values_only=True) for c in line if c is not None]
    summary = client.get(f"{API}/inventory/summary", headers=h["eng_h1"]).json()
    assert summary["total_value"] == "666.66"
    expected = {"inventory_stock": 666.66, "stock_movements": 1111.10, "parts_usage": 444.44, "purchase_list": 2666.64}
    for kind, number in expected.items():
        found = cells(kind)
        assert any(isinstance(c, (int, float)) and abs(c - number) < 0.001 for c in found), (kind, found)
        for language in ("ar", "en"):
            assert issue(client, h["eng_h1"], kind, language=language).status_code == 200
    assert "No price" in cells("inventory_stock")
    only = " ".join(map(str, cells("inventory_stock", unpriced=True)))  # the "no price" card, printed
    assert "Unpriced" in only and a["part_number"] not in only and "Price No price" in only and "Parts 1 " in only
    err(issue(client, h["eng_h1"], "stock_movements", unpriced=True), 422)   # a filter that report does not have
    err(issue(client, h["tech_h1"], "inventory_stock", unpriced=True), 403)  # would reveal which parts have a price
    assert any(isinstance(c, (int, float)) and abs(c + 111.11) < 0.001 for c in cells("stock_count", stock_count_id=count["id"]))
    for kind in ("inventory_stock", "stock_movements"):   # a technician's copy: quantities, no prices
        shown = " ".join(map(str, cells(kind, "tech_h1"))) + pdf_text(issue(client, h["tech_h1"], kind).content)
        assert not any(x in shown for x in ("111.11", "666.66", "EGP", "444.44")), kind
    for kind, f in (("parts_usage", {}), ("purchase_list", {}), ("stock_count", {"stock_count_id": count["id"]})):
        err(issue(client, h["tech_h1"], kind, **f), 403)
    for kind in expected:
        err(issue(client, h["dept_icu"], kind), 403)
    err(issue(client, h["eng_h2"], "stock_count", stock_count_id=count["id"]), 404)
    assert "Pump" not in " ".join(map(str, cells("inventory_stock", "eng_h2")))


def test_every_stock_row_is_listed_with_a_valid_status(stock, client):
    """Also without a price, a minimum or any quantity; the filter and the totals agree with the listed status."""
    h, part = stock["h"], stock["part"]("Status Part")
    rows = [(0, None, "out_of_stock"), (0, 3, "out_of_stock"), (3, 3, "low_stock"), (4, 3, "available"), (4, None, "available")]
    parts = [stock["part"](f"Row{i} Part") for i in range(len(rows))]
    expected = {stock["stock_row"](p["id"], quantity=q, threshold=t)["id"]: s for p, (q, t, s) in zip(parts, rows)}
    assert part["id"] not in expected

    def listed(**params):
        r = client.get(f"{API}/inventory", headers=h["eng_h1"], params={"page_size": 100, **params})
        assert r.status_code == 200, r.text
        return {i["id"]: i["status"] for i in r.json()["items"]}

    everything = listed()
    assert expected.items() <= everything.items()
    assert set(everything.values()) <= {"available", "low_stock", "out_of_stock"}
    totals = client.get(f"{API}/inventory/summary", headers=h["eng_h1"]).json()
    for status in ("available", "low_stock", "out_of_stock"):
        found = listed(status=status)
        assert found == {i: s for i, s in everything.items() if s == status}
        assert totals[status] == len(found)
