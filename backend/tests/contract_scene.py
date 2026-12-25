"""Shared scene for companies, contracts and reports (tests only): the `tickets` scene, helpers and cleanup.
Its teardown runs BEFORE the fixtures it builds on and removes only the two test organizations' rows."""
import uuid

import pytest
from sqlalchemy import inspect, text

from app.core.database import get_session_factory
from tests.world import API

# children first; tables of later migrations are skipped until they exist
TABLES = ("issued_reports", "attachments", "maintenance_records", "contract_amendments", "contract_devices",
          "maintenance_contracts", "contract_protocol_templates", "maintenance_companies")


@pytest.fixture
def contracts(tickets, client):
    h, world = tickets["h"], tickets["world"]

    def company(headers=None, **over):
        body = {"name_ar": f"شركة النور {uuid.uuid4().hex[:6]}", "name_en": "Al Noor Demo", **over}
        return client.post(f"{API}/maintenance-companies", headers=headers or h["admin"], json=body)

    yield dict(tickets, company=company)
    with get_session_factory()() as db:
        orgs = [uuid.UUID(world["org"]), uuid.UUID(world["other"])]
        live = set(inspect(db.get_bind()).get_table_names())
        for table in TABLES:
            if table in live:
                db.execute(text(f"DELETE FROM {table} WHERE organization_id = ANY(:o)"), {"o": orgs})
        db.commit()
