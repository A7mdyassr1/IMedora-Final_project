"""Part details, photos, archive (migration 0011). PostgreSQL only."""
import uuid

from sqlalchemy import text

from app.core.database import get_session_factory
from tests.parts_scene import stock  # noqa: F401
from tests.scope_scene import scene  # noqa: F401
from tests.test_attachments_api import jpeg_with_gps, png
from tests.test_devices_flow import cat  # noqa: F401
from tests.test_logos_api import files
from tests.ticket_scene import tickets  # noqa: F401
from tests.world import API


def send(client, h, part_id, data, name="p.png"):
    return client.post(f"{API}/parts/{part_id}/photos", headers=h, files={"file": (name, data, "image/png")})


def test_details_models_and_archive(client, stock):
    h, sfx = stock["h"], stock["world"]["sfx"]
    model = stock["sql"]("SELECT device_model_id FROM devices WHERE id = :d", d=stock["d"]["icu"]["id"])[0][0]
    manufacturer = stock["sql"]("SELECT manufacturer_id FROM device_models WHERE id = :m", m=model)[0][0]
    body = {"name": "بطارية", "name_en": "Battery", "part_number": f"PN-D-{sfx}", "unit": "piece", "category": "battery",
            "manufacturer_id": str(manufacturer), "device_model_ids": [str(model)]}
    r = client.post(f"{API}/parts", headers=h["eng_h1"], json=body)
    assert r.status_code == 201, r.text
    part = r.json()
    assert (part["name_en"], part["category"], part["manufacturer"]["id"]) == ("Battery", "battery", str(manufacturer))
    assert [m["id"] for m in part["device_models"]] == [str(model)] and part["is_active"] and part["photos"] == []
    url = f"{API}/parts/{part['id']}"
    assert client.patch(url, headers=h["eng_h1"], json={"device_model_ids": [str(uuid.uuid4())]}).status_code == 400
    assert client.patch(url, headers=h["eng_h1"], json={"manufacturer_id": str(uuid.uuid4())}).status_code == 400
    assert client.patch(url, headers=h["eng_h1"], json={"category": "spaceship"}).status_code == 422
    assert client.patch(url, headers=h["eng_h1"], json={"device_model_ids": []}).json()["device_models"] == []
    for q in ("batt", "بطار"):
        found = client.get(f"{API}/parts", headers=h["tech_h1"], params={"q": q, "category": "battery", "page_size": 100}).json()
        assert part["id"] in [p["id"] for p in found["items"]]
    row = stock["stock_row"](part["id"], quantity=3)
    r = client.patch(url, headers=h["admin"], json={"is_active": False})
    assert r.json()["is_active"] is False
    assert part["id"] not in [p["id"] for p in client.get(f"{API}/parts", headers=h["tech_h1"],
                                                          params={"is_active": True, "q": sfx}).json()["items"]]
    r = client.post(f"{API}/inventory", headers=h["admin"], json={"part_id": part["id"], "hospital_id": stock["world"]["h2"]})
    assert r.status_code == 400 and "archived" in r.text
    assert client.get(f"{API}/inventory/{row['id']}", headers=h["tech_h1"]).json()["quantity_on_hand"] == 3  # still there


def test_photos_upload_main_replace_delete(client, stock):
    h, before = stock["h"], files()
    part = stock["part"]("Filter")
    assert send(client, h["tech_h1"], part["id"], png()).status_code == 403
    first = send(client, h["eng_h1"], part["id"], png()).json()
    assert len(first["photos"]) == 1 and first["photos"][0]["is_main"] and "local:" not in str(first)
    a = first["main_photo_id"]
    both = send(client, h["eng_h1"], part["id"], jpeg_with_gps(), "b.jpg").json()
    b = next(p["id"] for p in both["photos"] if p["id"] != a)
    assert both["main_photo_id"] == a
    r = client.get(f"{API}/parts/{part['id']}/photos/{b}", headers=h["tech_h1"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and b"GPS" not in r.content
    r = client.post(f"{API}/parts/{part['id']}/photos/{b}/main", headers=h["eng_h1"])
    assert r.json()["main_photo_id"] == b and sum(p["is_main"] for p in r.json()["photos"]) == 1
    r = client.put(f"{API}/parts/{part['id']}/photos/{b}", headers=h["eng_h1"], files={"file": ("c.png", png(), "image/png")})
    c = r.json()["main_photo_id"]
    assert c not in (a, b) and len(r.json()["photos"]) == 2 and len(files() - before) == 2
    assert client.get(f"{API}/parts/{part['id']}/photos/{b}", headers=h["eng_h1"]).status_code == 404
    r = client.delete(f"{API}/parts/{part['id']}/photos/{c}", headers=h["eng_h1"])
    assert r.json()["main_photo_id"] == a and len(files() - before) == 1  # the other photo became the main one
    row = stock["stock_row"](part["id"], quantity=0)
    assert row["part"]["main_photo_id"] == a


def test_invalid_photos_change_nothing(client, stock):
    h, before = stock["h"], files()
    part = stock["part"]("Sensor")
    for data in (b"", b"%PDF-1.4 not a picture", b"<svg xmlns='http://www.w3.org/2000/svg'/>", png()[:40]):
        assert send(client, h["eng_h1"], part["id"], data).status_code in (400, 415, 422), data[:10]
    assert send(client, h["eng_h1"], part["id"], b"\x89PNG\r\n\x1a\n" + b"0" * (11 * 1024 * 1024)).status_code == 413
    assert send(client, h["eng_h1"], uuid.uuid4(), png()).status_code == 404
    assert client.get(f"{API}/parts/{part['id']}", headers=h["eng_h1"]).json()["photos"] == [] and files() == before


def test_deleting_an_unused_part_removes_its_photos(client, stock):
    h, before = stock["h"], files()
    part = stock["part"]("Cable")
    send(client, h["eng_h1"], part["id"], png())
    assert client.delete(f"{API}/parts/{part['id']}", headers=h["eng_h1"]).status_code == 204
    assert files() == before
    with get_session_factory()() as db:
        assert db.scalar(text("SELECT count(*) FROM part_photos WHERE part_id = :p"), {"p": part["id"]}) == 0
