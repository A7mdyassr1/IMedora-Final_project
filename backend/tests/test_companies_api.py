"""Maintenance companies: roles, organization isolation, search, archive, logo, audit. PostgreSQL only."""
import uuid

from tests.contract_scene import contracts  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_attachments_api import png
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API, auth

URL = f"{API}/maintenance-companies"


def test_roles(client, contracts):
    h = contracts["h"]
    made = contracts["company"](h["eng_h1"], phone="0100", email="info@noor.test", tax_number="  ")
    assert made.status_code == 201, made.text
    c = made.json()
    assert c["is_active"] and c["tax_number"] is None and c["logo_version"] is None
    assert contracts["company"](h["tech_h1"]).status_code == 403
    assert contracts["company"](h["dept_icu"]).status_code == 403
    one = f"{URL}/{c['id']}"
    assert client.get(one, headers=h["tech_h2"]).status_code == 200  # the whole organization
    assert client.get(one, headers=h["dept_icu"]).status_code == 403
    assert client.get(URL, headers=h["dept_icu"]).status_code == 403
    assert client.patch(one, headers=h["tech_h1"], json={"phone": "1"}).status_code == 403
    assert client.patch(one, headers=h["eng_h2"], json={"phone": "0111"}).json()["phone"] == "0111"
    assert client.patch(one, headers=h["eng_h1"], json={"is_active": False}).status_code == 403
    assert client.patch(one, headers=h["admin"], json={"is_active": False}).json()["is_active"] is False
    assert client.delete(one, headers=h["admin"]).status_code == 405  # never deleted
    n = contracts["sql"]("SELECT count(*) FROM audit_logs WHERE table_name='maintenance_companies' AND record_id=:i", i=c["id"])
    assert n[0][0] == 3


def test_other_organization_is_not_found(client, contracts, world):
    c = contracts["company"]().json()
    stranger = auth(client, f"stranger-{world['sfx']}@b2.test")
    assert client.get(f"{URL}/{c['id']}", headers=stranger).status_code == 404
    assert client.get(f"{URL}/{c['id']}/logo", headers=stranger).status_code == 404
    assert client.get(URL, headers=stranger).json()["total"] == 0


def test_names_search_and_validation(client, contracts):
    h = contracts["h"]
    a = contracts["company"](name_ar="شركة الأفق التجريبية", specialities="Imaging 100%").json()
    b = contracts["company"](name_ar="شركة البيان التجريبية").json()
    assert contracts["company"](name_ar=" شركة الأفق التجريبية ").status_code == 409
    assert client.patch(f"{URL}/{b['id']}", headers=h["admin"], json={"name_ar": a["name_ar"]}).status_code == 409
    for bad in ({"name_ar": "  "}, {"email": "not-an-email"}, {"organization_id": str(uuid.uuid4())}):
        assert contracts["company"](**bad).status_code == 422, bad
    assert client.patch(f"{URL}/{a['id']}", headers=h["admin"], json={"name_ar": None}).status_code == 422

    def found(**q):
        return [c["id"] for c in client.get(URL, headers=h["tech_h1"], params=q).json()["items"]]
    assert found(search="الأفق") == [a["id"]] and found(search="100%") == [a["id"]] and found(search="_") == []
    client.patch(f"{URL}/{b['id']}", headers=h["admin"], json={"is_active": False})
    assert found(is_active=True) == [a["id"]] and found(is_active=False) == [b["id"]] and len(found()) == 2


def test_logo(client, contracts):
    h = contracts["h"]
    url = f"{URL}/{contracts['company']().json()['id']}/logo"

    def send(who, data):
        return client.post(url, headers=h[who], files={"file": ("l.png", data, "image/png")})
    assert send("tech_h1", png()).status_code == 403
    assert send("eng_h1", b"<svg onload=x>").status_code == 415
    assert send("eng_h1", png()).json()["logo_version"]
    assert client.get(url, headers=h["tech_h2"]).headers["content-type"] == "image/png"
    assert client.get(url, headers=h["dept_icu"]).status_code == 403
    assert client.delete(url, headers=h["admin"]).json()["logo_version"] is None
