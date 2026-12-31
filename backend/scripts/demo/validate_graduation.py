"""Read-only check of the graduation dataset (scripts.demo.seed_graduation): the counts, and that the rows agree with each other.

    cd backend
    python -m scripts.demo.validate_graduation --hospital NKH --admin admin@example.com

Exit code 0: everything holds. The seed runs the same checks before it commits.
"""
import argparse
import sys

from sqlalchemy import func, select, text

from app.core.database import get_session_factory
from app.models import Hospital, User
from scripts.demo import refusal

COUNTS = {"departments": 6, "locations": 10, "devices": 14, "maintenance_schedules": 12, "maintenance_tickets": 14,
          "maintenance_records": 28, "maintenance_contracts": 5, "part_inventory": 12, "risk_assessments": 10, "qa_records": 14}
MIN_USERS = 6
# Each query returns the rows that break the rule: none may come back. :h = the hospital.
RULES = {
    "every role has a user": "SELECT r.name FROM roles r WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.role_id = r.id AND u.hospital_id = :h AND u.is_active)",
    "tickets, records, risk and QA belong to their device's hospital":
        " UNION ALL ".join(f"SELECT x.id FROM {t} x JOIN devices d ON d.id = x.device_id WHERE (x.hospital_id = :h OR d.hospital_id = :h) "
                           "AND (x.hospital_id <> d.hospital_id OR x.organization_id <> d.organization_id)"
                           for t in ("maintenance_tickets", "maintenance_records", "maintenance_schedules", "risk_assessments", "qa_records")),
    "resolved and closed tickets have a maintenance record":
        "SELECT id FROM maintenance_tickets t WHERE hospital_id = :h AND status IN ('resolved', 'closed') "
        "AND NOT EXISTS (SELECT 1 FROM maintenance_records r WHERE r.ticket_id = t.id)",
    "tickets in work have an assignee, open ones have none":
        "SELECT id FROM maintenance_tickets t WHERE hospital_id = :h AND status <> 'cancelled' AND (status = 'open') = "
        "EXISTS (SELECT 1 FROM ticket_assignments a WHERE a.ticket_id = t.id AND a.unassigned_at IS NULL)",
    "work is dated after its report and not in the future":
        "SELECT r.id FROM maintenance_records r LEFT JOIN maintenance_tickets t ON t.id = r.ticket_id WHERE r.hospital_id = :h "
        "AND (r.performed_at > clock_timestamp() OR r.performed_at < t.created_at OR r.device_id <> t.device_id)",
    "resolution follows the last recorded work":
        "SELECT t.id FROM maintenance_tickets t JOIN maintenance_records r ON r.ticket_id = t.id WHERE t.hospital_id = :h AND r.performed_at > t.resolved_at",
    "a device is out of service or under maintenance exactly while a ticket on it is in work":
        "SELECT id FROM devices d WHERE hospital_id = :h AND (status IN ('under_maintenance', 'out_of_service')) <> "
        "EXISTS (SELECT 1 FROM maintenance_tickets t WHERE t.device_id = d.id AND t.status IN ('in_progress', 'waiting_for_parts'))",
    "schedules follow their latest record":
        "SELECT s.id FROM maintenance_schedules s WHERE hospital_id = :h AND (last_performed_date IS DISTINCT FROM "
        "(SELECT max(r.performed_at::date) FROM maintenance_records r WHERE r.schedule_id = s.id) OR next_due_date <> last_performed_date + frequency_days)",
    "company visits lie inside their contract and on a covered device":
        "SELECT r.id FROM maintenance_records r JOIN maintenance_contracts c ON c.id = r.contract_id WHERE r.hospital_id = :h AND (r.performed_at::date "
        "NOT BETWEEN c.start_date AND c.end_date OR NOT EXISTS (SELECT 1 FROM contract_devices x WHERE x.contract_id = c.id AND x.device_id = r.device_id))",
    "the stock equals its ledger":
        "SELECT i.id FROM part_inventory i WHERE hospital_id = :h AND quantity_on_hand <> "
        "(SELECT COALESCE(sum(m.quantity_change), 0) FROM stock_movements m WHERE m.inventory_id = i.id)",
    "used parts equal the ledger's usage":
        "SELECT p.id FROM maintenance_parts p JOIN maintenance_records r ON r.id = p.maintenance_record_id WHERE r.hospital_id = :h AND p.quantity <> "
        "(SELECT COALESCE(-sum(m.quantity_change), 0) FROM stock_movements m WHERE m.maintenance_record_id = r.id AND m.part_id = p.part_id)",
    "a device's risk level is that of its latest assessment":
        "SELECT d.id FROM devices d JOIN LATERAL (SELECT risk_level FROM risk_assessments a WHERE a.device_id = d.id ORDER BY assessed_at DESC LIMIT 1) l ON true "
        "WHERE d.hospital_id = :h AND d.current_risk_level IS DISTINCT FROM l.risk_level",
    "every device, ticket and record is in the audit log":
        " UNION ALL ".join(f"SELECT x.id FROM {t} x WHERE hospital_id = :h AND NOT EXISTS (SELECT 1 FROM audit_logs l "
                           f"WHERE l.table_name = '{t}' AND l.record_id = x.id AND l.action = 'insert')"
                           for t in ("devices", "maintenance_tickets", "maintenance_records")),
}


def check(db, hospital_id) -> tuple[dict, list[str]]:
    """The counts found, and what is wrong in words. Only reads."""
    found = {t: db.scalar(text(f"SELECT count(*) FROM {t} WHERE hospital_id = :h"), {"h": hospital_id}) for t in (*COUNTS, "users")}
    wrong = [f"{t}: {found[t]} instead of {n}" for t, n in COUNTS.items() if found[t] != n]
    if found["users"] < MIN_USERS:
        wrong.append(f"users: {found['users']}, at least {MIN_USERS} expected")
    for rule, query in RULES.items():
        if n := len(db.execute(text(query), {"h": hospital_id}).all()):
            wrong.append(f"{n} rows break: {rule}")
    return found, wrong


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Checks the graduation dataset. Reads only.")
    p.add_argument("--hospital", required=True, help="code of the hospital")
    p.add_argument("--admin", required=True, help="email of a user of the same organization")
    args = p.parse_args(argv)
    if reason := refusal():
        print(f"Stopped: {reason}", file=sys.stderr)
        return 2
    with get_session_factory()() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        hospital_id = db.scalar(select(Hospital.id).join(User, User.organization_id == Hospital.organization_id)
                                .where(Hospital.code == args.hospital, func.lower(User.email) == args.admin.strip().lower()))
        if hospital_id is None:
            print("Stopped: no such hospital in this user's organization.", file=sys.stderr)
            return 2
        found, wrong = check(db, hospital_id)
        print(f"database {db.scalar(select(func.current_database()))}: " + ", ".join(f"{n} {t}" for t, n in found.items()))
    for line in wrong:
        print(f"WRONG  {line}")
    print("FAILED" if wrong else f"OK: all counts and {len(RULES)} rules hold")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
