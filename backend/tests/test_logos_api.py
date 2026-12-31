"""Logos of the organization and its hospitals (0007): administrators only, checked by content, private storage,
audited, replaced files removed, other organizations 404. PostgreSQL only."""
import io
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_session_factory
from tests.test_attachments_api import jpeg_with_gps, png
from tests.world import API, auth

ORG = f"{API}/organizations/current"


def files() -> set:
    root = Path(get_settings().storage_dir)
    return {p for p in root.rglob("*") if p.is_file()} if root.exists() else set()


def send(client, h, path, data, name="logo.png"):
    return client.post(f"{path}/logo", headers=h, files={"file": (name, data, "image/png")})


@pytest.fixture
def h(client, world):
    return {k: auth(client, world[k]) for k in ("admin", "tech", "staff", "stranger")} if "stranger" in world else {
        k: auth(client, world[k]) for k in ("admin", "tech", "staff")}


def test_upload_read_replace_remove(client, world, h):
    before = files()
    assert client.get(ORG, headers=h["admin"]).json()["logo_version"] is None
    assert client.get(f"{ORG}/logo", headers=h["admin"]).status_code == 404
    r = send(client, h["admin"], ORG, png())
    assert r.status_code == 200, r.text
    v1 = r.json()["logo_version"]
    assert v1 and "local:" not in r.text
    got = client.get(f"{ORG}/logo", headers=h["staff"])  # every member of the organization sees it
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert client.get(f"{ORG}/logo", headers={**h["staff"], "If-None-Match": got.headers["etag"]}).status_code == 304
    r = send(client, h["admin"], ORG, jpeg_with_gps(), "a.jpg")
    assert r.json()["logo_version"] not in (None, v1)
    body = client.get(f"{ORG}/logo", headers=h["admin"])
    assert body.headers["content-type"] == "image/jpeg" and not Image.open(io.BytesIO(body.content)).getexif()
    assert len(files() - before) == 1  # the replaced file is gone
    r = client.delete(f"{ORG}/logo", headers=h["admin"])
    assert r.status_code == 200 and r.json()["logo_version"] is None
    assert files() == before
    with get_session_factory()() as db:
        n = db.scalar(text("SELECT count(*) FROM audit_logs WHERE table_name = 'organizations' AND record_id = :i "
                           "AND new_values ? 'logo_url' OR (table_name = 'organizations' AND record_id = :i "
                           "AND old_values ? 'logo_url')"), {"i": uuid.UUID(world["org"])})
    assert n == 3


def test_large_logo_is_scaled_down(client, world, h):
    out = io.BytesIO()
    Image.new("RGB", (2400, 1200), "teal").save(out, "PNG")
    assert send(client, h["admin"], f"{API}/hospitals/{world['h1']}", out.getvalue()).status_code == 200
    img = Image.open(io.BytesIO(client.get(f"{API}/hospitals/{world['h1']}/logo", headers=h["tech"]).content))
    assert img.size == (1000, 500)
    client.delete(f"{API}/hospitals/{world['h1']}/logo", headers=h["admin"])


@pytest.mark.parametrize("data", [b"", b"GIF89a....", b"%PDF-1.4 x", b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                                  b"\x89PNG\r\n\x1a\nbroken"])
def test_invalid_files_are_refused(client, world, h, data):
    before = files()
    r = send(client, h["admin"], ORG, data)
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_file"
    assert files() == before


def test_too_large_is_refused(client, world, h):
    r = send(client, h["admin"], ORG, b"x" * (get_settings().max_upload_bytes + 100_000))
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"


def test_only_administrators_change_logos(client, world, h):
    for who in ("tech", "staff"):
        for path in (ORG, f"{API}/hospitals/{world['h1']}"):
            assert send(client, h[who], path, png()).status_code == 403
            assert client.delete(f"{path}/logo", headers=h[who]).status_code == 403


def test_other_hospitals_and_organizations_are_404(client, world, h):
    assert send(client, h["admin"], f"{API}/hospitals/{world['oh']}", png()).status_code == 404
    assert client.get(f"{API}/hospitals/{world['oh']}/logo", headers=h["admin"]).status_code == 404
    assert client.get(f"{API}/hospitals/{world['h2']}/logo", headers=h["tech"]).status_code == 404  # another hospital
