"""Local end-to-end smoke test: real backend + real AI service (scripted local mock model) + PostgreSQL
`imedora_integration_test`. Started by tests/e2e/run_e2e_smoke.ps1 with the backend venv; never run it by hand
against any other database (it refuses).

Synthetic data only (organizations, hospitals, users and devices named `E2E <suffix>`), created at the start and
removed at the end (also on failure), scoped to this run's suffix. Prints check names and outcomes only: no token,
password, URL or log line content beyond the matched metadata.

Environment (set by the orchestrator): DATABASE_URL (the integration database), E2E_BACKEND_URL, E2E_AI_URL,
E2E_BACKEND_LOG (the backend's log file).
"""
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402
from sqlalchemy import delete, or_, select, text  # noqa: E402

from tests.db_guard import APPROVED_TEST_DATABASE, check_test_database_url  # noqa: E402

PW = "E2e-Smoke-Pass-7"
MARKER = "E2E-SMOKE"
results: list = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{(' - ' + detail) if detail else ''}", flush=True)
    return ok


def seed(sfx: str) -> dict:
    from app.core.database import get_session_factory
    from app.core.security import hash_password
    from app.models import Department, DeviceCategory, DeviceModel, Hospital, Manufacturer, Organization, Role, User
    from app.repositories.role_repository import RoleRepository

    with get_session_factory()() as db:
        if db.execute(text("SELECT current_database()")).scalar_one() != APPROVED_TEST_DATABASE:
            raise SystemExit("refusing: not connected to the integration test database")
        RoleRepository(db).ensure_standard_roles()
        org, other = Organization(name=f"E2E Org {sfx}", code=f"E2E-{sfx}"), Organization(name=f"E2E Other {sfx}", code=f"E2EX-{sfx}")
        db.add_all([org, other])
        db.flush()
        h1, oh = Hospital(organization_id=org.id, name="E2E Hospital", code="E2EH"), Hospital(organization_id=other.id, name="E2E Foreign", code="E2EF")
        db.add_all([h1, oh])
        db.flush()
        icu, fward = Department(hospital_id=h1.id, name="E2E ICU"), Department(hospital_id=oh.id, name="E2E Foreign Ward")
        db.add_all([icu, fward])
        db.flush()
        roles = {r.name: r.id for r in db.scalars(select(Role))}

        def user(tag, role, o, h, dept=None):
            u = User(organization_id=o.id, hospital_id=h.id, department_id=dept.id if dept else None, role_id=roles[role],
                     full_name=f"E2E {tag}", email=f"{tag}-{sfx}@e2e.test", password_hash=hash_password(PW), is_active=True)
            db.add(u)
            db.flush()
            return u

        users = dict(admin=user("admin", "admin", org, h1), tech=user("tech", "technician", org, h1),
                     staff=user("staff", "department_user", org, h1, icu), foreign_admin=user("fadmin", "admin", other, oh),
                     stranger=user("stranger", "technician", other, oh))
        man, cat = Manufacturer(name=f"E2E-Acme-{sfx}"), DeviceCategory(name=f"E2E-Ventilator-{sfx}")
        db.add_all([man, cat])
        db.flush()
        model = DeviceModel(manufacturer_id=man.id, device_category_id=cat.id, name="E2E-Vent")
        db.add(model)
        db.commit()
        return dict(org=str(org.id), other=str(other.id), h1=str(h1.id), oh=str(oh.id), icu=str(icu.id), fward=str(fward.id),
                    model=str(model.id), **{f"{k}_email": u.email for k, u in users.items()},
                    **{f"{k}_id": str(u.id) for k, u in users.items()})


def cleanup(sfx: str, w: dict) -> None:
    from app.core.database import get_session_factory
    from app.models import AuditLog, Department, Device, Hospital, Organization, User

    with get_session_factory()() as db:
        orgs = [uuid.UUID(w["org"]), uuid.UUID(w["other"])]
        hosp_ids = select(Hospital.id).where(Hospital.organization_id.in_(orgs))
        user_ids = select(User.id).where(User.organization_id.in_(orgs))
        db.execute(delete(AuditLog).where(or_(AuditLog.organization_id.in_(orgs), AuditLog.user_id.in_(user_ids))))
        db.execute(delete(Device).where(Device.organization_id.in_(orgs)))
        db.execute(delete(User).where(User.organization_id.in_(orgs)))
        db.execute(delete(Department).where(Department.hospital_id.in_(hosp_ids)))
        db.execute(delete(Hospital).where(Hospital.organization_id.in_(orgs)))
        db.execute(delete(Organization).where(Organization.id.in_(orgs)))
        db.execute(text("DELETE FROM device_models WHERE manufacturer_id IN (SELECT id FROM manufacturers WHERE name = :m)"), {"m": f"E2E-Acme-{sfx}"})
        db.execute(text("DELETE FROM manufacturers WHERE name = :m"), {"m": f"E2E-Acme-{sfx}"})
        db.execute(text("DELETE FROM device_categories WHERE name = :c"), {"c": f"E2E-Ventilator-{sfx}"})
        db.commit()
        left = db.execute(text("SELECT count(*) FROM organizations WHERE code IN (:a, :b)"), {"a": f"E2E-{sfx}", "b": f"E2EX-{sfx}"}).scalar_one()
    check("cleanup removed every synthetic row of this run", left == 0)


def read_log(path: Path) -> list:
    """Both backend log files (uvicorn writes to stderr, the app may write to stdout), as one list of lines."""
    lines = []
    for f in sorted(path.parent.glob("backend.*.log")):
        lines += f.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines


def log_lines(path: Path, user_id: str, after: int) -> list:
    return [ln for ln in read_log(path)[after:] if f"user_id={user_id}" in ln]


def run(w: dict, backend: str, ai: str, log: Path) -> None:
    api = f"{backend}/api/v1"
    with httpx.Client(timeout=60) as c:
        check("backend /health is 200", c.get(f"{backend}/health").status_code == 200)
        check("AI /health/ready is 200", c.get(f"{ai}/health/ready").status_code == 200)

        def login(email, pw=PW):
            return c.post(f"{api}/auth/login", json={"identifier": email, "password": pw})

        check("wrong password is 401", login(w["tech_email"], "not-the-password-1").status_code == 401)
        tokens = {}
        for who in ("admin", "tech", "staff", "foreign_admin", "stranger"):
            r = login(w[f"{who}_email"])
            check(f"login {who}", r.status_code == 200, str(r.status_code))
            tokens[who] = {"Authorization": f"Bearer {r.json()['access_token']}"} if r.status_code == 200 else {}

        def make_device(who, **body):
            r = c.post(f"{api}/devices", headers=tokens[who], json=dict(device_model_id=w["model"],
                       device_code=f"E2E-{uuid.uuid4().hex[:6]}", name="E2E ventilator", **body))
            check(f"{who} creates a device through the API", r.status_code == 201, str(r.status_code))
            return r.json()["id"] if r.status_code == 201 else None

        dev = make_device("admin", hospital_id=w["h1"], department_id=w["icu"])
        foreign = make_device("foreign_admin", hospital_id=w["oh"], department_id=w["fward"])  # department_id is required
        if not (dev and foreign):
            return
        check("tenant isolation: another organization's device is 404",
              c.get(f"{api}/devices/{foreign}", headers=tokens["tech"]).status_code == 404)

        chat = f"{api}/ai/chat"
        question = f"{MARKER} device {dev}: what is its status?"
        check("AI chat without sign-in is 401", c.post(chat, json={"question": question}).status_code == 401)

        mark = len(read_log(log))
        r = c.post(chat, headers=tokens["tech"], json={"question": question, "device_id": dev})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        check("technician AI chat is 200 with the AI's answer", r.status_code == 200 and MARKER in body.get("text", ""),
              f"status={r.status_code} source_type={body.get('source_type')} data_available={body.get('data_available')}")
        verification = body.get("verification") if isinstance(body.get("verification"), dict) else {}
        check("QVL v1: the answer carries the AI service's verification (not the backend's missing-fallback)",
              verification.get("outcome") in ("PASS", "REVIEW_REQUIRED", "BLOCK")
              and verification.get("policy_version") == "qvl-1.0" and "QVL-SYS-003" not in verification.get("rule_ids", []),
              f"outcome={verification.get('outcome')} checked={verification.get('checked')} "
              f"rules={','.join(verification.get('rule_ids', [])) or '-'}")
        time.sleep(0.5)
        tech_lines = log_lines(log, w["tech_id"], mark)
        callback = [ln for ln in tech_lines if "AI data callback" in ln and f"/devices/" in ln and "outcome=allowed" in ln]
        check("Decision 7: the AI service read the device back through the backend with the data token", bool(callback))
        chat_line = [ln for ln in tech_lines if "AI chat user_id=" in ln]
        check("the chat log records one data read, outcome=ok and the verification outcome",
              bool(chat_line) and "ai_data_reads=1" in chat_line[-1] and "outcome=ok" in chat_line[-1]
              and f"verification={verification.get('outcome')}" in chat_line[-1],
              chat_line[-1].split("AI chat ", 1)[-1] if chat_line else "no chat line")

        mark = len(read_log(log))
        r = c.post(chat, headers=tokens["staff"], json={"question": question, "device_id": dev})
        check("department user AI chat is 200", r.status_code == 200, str(r.status_code))
        time.sleep(0.5)
        staff_lines = log_lines(log, w["staff_id"], mark)
        check("department users get no data token (no callback, ai_data_reads=off)",
              not any("AI data callback" in ln for ln in staff_lines)
              and any("AI chat user_id=" in ln and "ai_data_reads=off" in ln for ln in staff_lines))

        r = c.post(chat, headers=tokens["stranger"], json={"question": question, "device_id": dev})
        check("another organization's user cannot ask about the device (404 before the AI)", r.status_code == 404, str(r.status_code))
        check("no token or password in the backend log",
              not any(s in line for line in read_log(log) for s in ("Bearer ", "eyJ", PW)))


def main() -> int:
    check_test_database_url(os.environ["DATABASE_URL"], None)  # exactly imedora_integration_test, or it raises
    backend, ai, log = os.environ["E2E_BACKEND_URL"], os.environ["E2E_AI_URL"], Path(os.environ["E2E_BACKEND_LOG"])
    sfx = uuid.uuid4().hex[:8]
    w = seed(sfx)
    try:
        run(w, backend, ai, log)
    except Exception as exc:  # noqa: BLE001 - reported as a failed check; cleanup still runs
        check("smoke run completed without an exception", False, type(exc).__name__)
    finally:
        cleanup(sfx, w)
    failed = [n for n, ok in results if not ok]
    print(f"E2E SMOKE: {len(results) - len(failed)} passed, {len(failed)} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
