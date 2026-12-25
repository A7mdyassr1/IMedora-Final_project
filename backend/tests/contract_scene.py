"""Shared scene for companies, contracts and reports (tests only): the `tickets` scene, helpers and cleanup.
Its teardown runs BEFORE the fixtures it builds on and removes only the two test organizations' rows."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import inspect, text

from app.core.database import get_session_factory
from tests.world import API

# children first; tables of later migrations are skipped until they exist
TABLES = ("issued_reports", "attachments", "stock_movements", "maintenance_records", "contract_amendments", "contract_devices",
          "maintenance_contracts", "contract_protocol_templates", "maintenance_companies")


@pytest.fixture
def contracts(tickets, client):
    h, world = tickets["h"], tickets["world"]

    def company(headers=None, **over):
        body = {"name_ar": f"شركة النور {uuid.uuid4().hex[:6]}", "name_en": "Al Noor Demo", **over}
        return client.post(f"{API}/maintenance-companies", headers=headers or h["admin"], json=body)

    # everything a contract needs to be signed, except devices
    full = dict(value="250000.50", payment_terms="Quarterly", preventive_visits_per_year=4, response_time_hours=4,
                repair_time_hours=48, penalties="1% per day of delay")
    today = tickets["sql"]("SELECT current_date")[0][0]

    def day(offset):
        return str(today + timedelta(days=offset))

    def contract(headers=None, devices=("icu",), hospital="h1", start=-10, end=300, status=201, **over):
        """A complete draft in H1 covering the ICU device; `start` / `end` are days from today."""
        if "company_id" not in over:
            over["company_id"] = company(address="1 Demo St", phone="0100", commercial_register="CR-1", tax_number="TX-1").json()["id"]
        tickets["sql"]("UPDATE hospitals SET address = 'Demo Avenue' WHERE id = :h", h=world[hospital])
        body = {"contract_number": f"C-{uuid.uuid4().hex[:8]}", "title": "ICU devices", "hospital_id": world[hospital],
                "contract_type": "full_service", "start_date": day(start), "end_date": day(end), **full,
                "device_ids": [tickets["d"][k]["id"] for k in devices], **over}
        r = client.post(f"{API}/maintenance-contracts", headers=headers or h["admin"], json=body)
        assert r.status_code == status, r.text
        return r.json()

    signatures = dict(first_party_name="Dr. Mona", first_party_title="Director", second_party_name="Eng. Ali",
                      second_party_title="Manager")

    def sign(cid, headers=None, **over):
        return client.post(f"{API}/maintenance-contracts/{cid}/sign", headers=headers or h["admin"],
                           json={"signed_date": day(-20), **signatures, **over})

    def signed(**over):
        c = contract(**over)
        r = sign(c["id"])
        assert r.status_code == 200, r.text
        return r.json()

    yield dict(tickets, company=company, contract=contract, sign=sign, signed=signed, day=day, signatures=signatures)
    with get_session_factory()() as db:
        orgs = [uuid.UUID(world["org"]), uuid.UUID(world["other"])]
        live = set(inspect(db.get_bind()).get_table_names())
        for table in TABLES:
            if table in live:
                db.execute(text(f"DELETE FROM {table} WHERE organization_id = ANY(:o)"), {"o": orgs})
        db.commit()
