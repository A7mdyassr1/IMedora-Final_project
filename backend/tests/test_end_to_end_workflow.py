"""One fault from the nurse's report to the closed ticket, only through the HTTP API and with each person's own token:
setup of an empty catalog, report, review, assignment, diagnosis, spare part, record, device status, closing, dashboard
and audit log. PostgreSQL only."""
from tests.parts_scene import stock  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API


def test_a_fault_from_report_to_closed_ticket(client, stock):
    h, d, world = stock["h"], stock["d"]["icu"], stock["world"]
    nurse, engineer, technician, admin = h["dept_icu"], h["eng_h1"], h["tech_h1"], h["admin"]

    def call(method, path, who, status=200, /, **body):
        r = client.request(method, API + path, headers=who, **({"json": body} if body else {}))
        assert r.status_code == status, (method, path, r.status_code, r.text)
        return r.json() if r.content else None

    def dashboard():
        o = call("GET", "/analytics/overview", engineer)
        return {"open": o["open_tickets"]["by_status"], "corrective": o["activity"]["corrective"],
                "resolved": o["activity"]["tickets_resolved"], "devices": o["devices"]["by_status"]}

    part = stock["part"]("Exhalation valve")
    shelf = stock["stock_row"](part["id"], quantity=5)
    corrective = stock["mtype"]("e2e-corrective")
    before = dashboard()

    # 1. the nurse reports; she can neither assign, nor record work, nor touch the device
    ticket = call("POST", "/tickets", nurse, 201, device_id=d["id"], category="Alarm/problem", description="Pressure alarm")
    path = f"/tickets/{ticket['id']}"
    assert ticket["status"] == "open" and ticket["hospital_id"] == world["h1"]
    call("POST", f"{path}/assignments", nurse, 403, user_id=world["tech_id"])
    call("PATCH", f"/devices/{d['id']}", nurse, 403, status="out_of_service")

    # 2. the engineer reviews and assigns; another hospital's engineer does not even see the ticket
    call("GET", path, h["eng_h2"], 404)
    assert ticket["id"] in {t["id"] for t in call("GET", "/tickets?status=open&page_size=100", engineer)["items"]}
    assert call("PATCH", path, engineer, priority="critical")["priority"] == "critical"
    call("PATCH", f"/devices/{d['id']}", engineer, status="out_of_service")
    assigned = call("POST", f"{path}/assignments", engineer, 201, user_id=world["tech_id"])
    assert assigned["status"] == "assigned" and [a["id"] for a in assigned["assignees"]] == [world["tech_id"]]
    assert ticket["id"] in {n["related_ticket_id"] for n in call("GET", "/notifications?page_size=100", technician)["items"]}

    # 3. diagnosis and waiting for the part; nothing can be resolved without a record of the work
    call("PATCH", f"{path}/status", technician, status="in_progress")
    call("PATCH", f"{path}/status", technician, status="waiting_for_parts")
    call("PATCH", f"{path}/status", technician, status="in_progress")
    refused = call("PATCH", f"{path}/status", technician, 409, status="resolved")
    assert refused["error"]["code"] == "maintenance_record_required"

    # 4. too many parts: refused as a whole, neither a record nor a stock change is left behind
    work = dict(device_id=d["id"], maintenance_type_id=corrective, ticket_id=ticket["id"], description="Replaced the exhalation valve")
    assert call("POST", "/maintenance-records", technician, 409, **work, parts=[{"part_id": part["id"], "quantity": 6}])["error"]["code"] == "insufficient_stock"
    assert stock["quantity"](shelf["id"]) == 5
    assert call("GET", f"/maintenance-records?ticket_id={ticket['id']}", technician)["total"] == 0

    # 5. the work with two valves: record, usage, stock and ledger agree
    record = call("POST", "/maintenance-records", technician, 201, **work, parts=[{"part_id": part["id"], "quantity": 2}])
    assert record["ticket_id"] == ticket["id"] and record["performed_by"]["id"] == world["tech_id"]
    assert [(p["part"]["id"], p["quantity"]) for p in record["parts"]] == [(part["id"], 2)]
    assert stock["quantity"](shelf["id"]) == 3
    move = stock["sql"]("SELECT kind, quantity_change, quantity_before, quantity_after, maintenance_record_id::text FROM stock_movements "
                        "WHERE inventory_id = :i ORDER BY created_at DESC LIMIT 1", i=shelf["id"])[0]
    assert tuple(move) == ("usage", -2, 5, 3, record["id"])

    # 6. resolved by the technician, closed only by the engineer, device back in service
    assert call("PATCH", f"{path}/status", technician, status="resolved")["resolved_at"]
    call("PATCH", f"{path}/status", technician, 403, status="closed")
    call("PATCH", f"/devices/{d['id']}", engineer, status="active")
    closed = call("PATCH", f"{path}/status", engineer, status="closed")
    assert closed["status"] == "closed"
    assert call("GET", path, nurse)["status"] == "closed"
    call("POST", "/maintenance-records", technician, 409, **work)      # a closed ticket takes no more work
    assert call("GET", f"/devices/{d['id']}", nurse)["status"] == "active"

    # 7. the dashboard moved by exactly this fault
    after = dashboard()
    assert after["resolved"] == before["resolved"] + 1 and after["open"] == before["open"]
    assert after["devices"] == before["devices"]
    history = [t["status"] for t in closed["timeline"]]
    assert history[0] == "open" and history[-1] == "closed" and {"assigned", "in_progress", "waiting_for_parts", "resolved"} <= set(history)

    # 8. the audit log names who did each step; only administrators read it
    call("GET", "/audit-logs", engineer, 403)
    def audit(table, record_id):
        return call("GET", f"/audit-logs?table_name={table}&record_id={record_id}&page_size=100", admin)["items"][::-1]
    steps = [(e["action"], (e["new_values"] or {}).get("status")) for e in audit("maintenance_tickets", ticket["id"])]
    assert steps[0] == ("insert", "open")
    assert [s for _, s in steps if s][1:] == ["assigned", "in_progress", "waiting_for_parts", "in_progress", "resolved", "closed"]
    assert audit("maintenance_records", record["id"])[0]["user_id"] == world["tech_id"]
    assert [(e["new_values"] or {}).get("status") for e in audit("devices", d["id"])][-2:] == ["out_of_service", "active"]
    assert any(e["action"] == "update" and e["new_values"].get("quantity_on_hand") == 3 for e in audit("part_inventory", shelf["id"]))
