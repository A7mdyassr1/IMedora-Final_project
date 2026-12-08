"""B14 - profile pictures against REAL PostgreSQL: upload / replace / view / delete your own avatar,
`avatar_url` on /auth/me, content checks (JPEG / PNG only, metadata removed, size limit), self-service
only (no way to reach another user's picture), read-only AI tokens, audit rows, and no stray file or
lost picture when the storage or the database fails. Skipped unless TEST_DATABASE_URL is set; users
come from tests/world.py, files live in the session's temporary AVATAR_DIR (tests/conftest.py).
"""
import hashlib
import io
import threading
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import text

from app.core.ai_data_access import CORRELATION_HEADER, get_ledger
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.security import create_ai_token
from app.models.user import User
from app.services.audit_service import AuditService
from app.services.avatar_service import AvatarStore
from tests.test_attachments_api import jpeg_with_gps, png
from tests.world import API, PW, auth

AVATAR = f"{API}/auth/me/avatar"


def _dir() -> Path:
    return Path(get_settings().avatar_dir)


def _all_files() -> set:
    return {p.name for p in _dir().iterdir()} if _dir().exists() else set()


def _leftovers() -> list:
    """Temporary or staged files (a finished change leaves none)."""
    return [n for n in _all_files() if n.startswith(".avatar-") or n.endswith((".new", ".del"))]


def _upload(client, headers, content, name="me.jpg", mime="image/jpeg"):
    return client.post(AVATAR, headers=headers, files={"file": (name, content, mime)})


def _err(r, status, code=None):
    assert r.status_code == status, r.text
    if code:
        assert r.json()["error"]["code"] == code, r.text


def _audit(user_id):
    with get_session_factory()() as db:
        return db.execute(text(
            "SELECT upper(action::text), old_values, new_values, user_id::text FROM audit_logs "
            "WHERE table_name = 'user_avatars' AND record_id = :u ORDER BY created_at, id"), {"u": user_id}).all()


def _me(client, h):
    r = client.get(f"{API}/auth/me", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def people(client, world):
    return {"tech": auth(client, world["tech"]), "admin": auth(client, world["admin"]),
            "staff": auth(client, world["staff"])}


def test_no_avatar_by_default(client, world, people):
    me = _me(client, people["tech"])
    assert "avatar_url" in me and me["avatar_url"] is None
    _err(client.get(AVATAR, headers=people["tech"]), 404, "not_found")
    assert client.delete(AVATAR, headers=people["tech"]).status_code == 204   # nothing to remove: still 204
    assert _audit(world["tech_id"]) == []                                     # ... and nothing audited
    # login's `user` stays the same object as /auth/me (the mobile app relies on it), avatar_url included
    r = client.post(f"{API}/auth/login", json={"identifier": world["tech"], "password": PW})
    assert r.status_code == 200 and r.json()["user"] == me


def test_upload_view_replace_delete(client, world, people):
    h, uid = people["tech"], world["tech_id"]
    r = _upload(client, h, jpeg_with_gps(), name="../../etc/passwd.jpg")
    assert r.status_code == 200, r.text
    url = r.json()["avatar_url"]
    assert url.startswith(f"{AVATAR}?v=") and r.json()["id"] == uid
    assert _me(client, h)["avatar_url"] == url
    login = client.post(f"{API}/auth/login", json={"identifier": world["tech"], "password": PW}).json()
    assert login["user"]["avatar_url"] == url and set(login) == {"access_token", "token", "token_type",
                                                                   "expires_in", "user"}
    # stored under the server's name only, in the avatar folder, not among the attachments
    assert (_dir() / uuid.UUID(uid).hex).is_file()
    assert not list(Path(get_settings().storage_dir).rglob(uuid.UUID(uid).hex))
    assert not any("passwd" in n for n in _all_files())

    g = client.get(url, headers=h)
    assert g.status_code == 200 and g.headers["content-type"] == "image/jpeg"
    assert g.headers["x-content-type-options"] == "nosniff" and "private" in g.headers["cache-control"]
    img = Image.open(io.BytesIO(g.content))
    assert img.format == "JPEG" and not img.getexif().get(0x8825) and not img.getexif().get(0x010F)  # no GPS, no maker
    etag = g.headers["etag"]
    nm = client.get(AVATAR, headers={**h, "If-None-Match": etag})
    assert nm.status_code == 304 and not nm.content

    (ins,) = _audit(uid)
    assert ins[0] == "INSERT" and ins[1] is None and ins[3] == uid
    assert ins[2] == {"mime_type": "image/jpeg", "size_bytes": len(g.content),
                      "sha256": hashlib.sha256(g.content).hexdigest()}

    r2 = _upload(client, h, png(), name="x.png", mime="image/png")
    assert r2.status_code == 200 and r2.json()["avatar_url"] != url
    g2 = client.get(AVATAR, headers=h)
    assert g2.headers["content-type"] == "image/png" and g2.headers["etag"] != etag
    assert client.get(AVATAR, headers={**h, "If-None-Match": etag}).status_code == 200   # old ETag: full answer
    assert [n for n in _all_files() if not n.startswith(".")].count(uuid.UUID(uid).hex) == 1
    upd = _audit(uid)[-1]
    assert upd[0] == "UPDATE" and upd[1]["sha256"] == ins[2]["sha256"] and upd[2]["mime_type"] == "image/png"

    assert client.delete(AVATAR, headers=h).status_code == 204
    assert not (_dir() / uuid.UUID(uid).hex).exists()
    assert _me(client, h)["avatar_url"] is None
    _err(client.get(AVATAR, headers=h), 404)
    dele = _audit(uid)[-1]
    assert dele[0] == "DELETE" and dele[1]["mime_type"] == "image/png" and dele[2] is None
    assert client.delete(AVATAR, headers=h).status_code == 204 and len(_audit(uid)) == 3
    assert not _leftovers()   # no temporary file left behind


@pytest.mark.parametrize("name,content,mime", [
    ("notes.jpg", b"just some text pretending to be a picture", "image/jpeg"),
    ("doc.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF", "application/pdf"),
    ("pic.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "image/svg+xml"),
    ("pic.gif", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;", "image/gif"),
    ("cut.jpg", None, "image/jpeg"),       # a truncated JPEG (malformed)
    ("empty.png", b"", "image/png"),
])
def test_unsupported_or_malformed_files_are_refused(client, world, people, name, content, mime):
    h = people["staff"]
    if content is None:
        content = jpeg_with_gps((256, 256))[:300]
    assert _upload(client, h, png(), "ok.png", "image/png").status_code == 200   # an existing picture ...
    before = client.get(AVATAR, headers=h).content
    _err(_upload(client, h, content, name, mime), 415, "unsupported_file")
    assert client.get(AVATAR, headers=h).content == before                       # ... is kept
    assert not _leftovers()
    client.delete(AVATAR, headers=h)


def test_size_limit(client, world, people):
    h = people["tech"]
    limit = get_settings().avatar_max_bytes
    too_big = b"\xff\xd8\xff" + b"\0" * limit
    _err(_upload(client, h, too_big), 413, "file_too_large")
    assert _me(client, h)["avatar_url"] is None and _audit(world["tech_id"]) == []
    # a decompression bomb (tiny file, huge picture) is refused as well
    buf = io.BytesIO()
    Image.new("1", (9000, 9000)).save(buf, "PNG")
    assert len(buf.getvalue()) < limit
    _err(_upload(client, h, buf.getvalue(), "bomb.png", "image/png"), 415, "unsupported_file")


def test_requires_authentication(client):
    for method in ("get", "delete"):
        _err(getattr(client, method)(AVATAR), 401)
    _err(client.post(AVATAR, files={"file": ("a.png", png(), "image/png")}), 401)
    _err(client.get(AVATAR, headers={"Authorization": "Bearer not-a-token"}), 401)


def test_only_your_own_picture(client, world, people):
    assert _upload(client, people["tech"], jpeg_with_gps()).status_code == 200
    mine = client.get(AVATAR, headers=people["tech"]).content
    # another user (even an administrator) sees and changes only their own
    assert _me(client, people["admin"])["avatar_url"] is None
    _err(client.get(AVATAR, headers=people["admin"]), 404)
    assert client.delete(AVATAR, headers=people["admin"]).status_code == 204
    assert client.get(AVATAR, headers=people["tech"]).content == mine
    # there is no path that names a user, and query parameters are ignored
    for path in (f"{API}/users/{world['tech_id']}/avatar", f"{API}/auth/users/{world['tech_id']}/avatar",
                 f"{AVATAR}/{world['tech_id']}"):
        assert client.get(path, headers=people["admin"]).status_code in (404, 405)
    _err(client.get(f"{AVATAR}?user_id={world['tech_id']}", headers=people["admin"]), 404)
    # the user list does not expose a picture path
    assert "avatar_url" not in client.get(f"{API}/users/{world['tech_id']}", headers=people["admin"]).json()
    client.delete(AVATAR, headers=people["tech"])


def test_ai_data_token_can_neither_view_nor_change_the_avatar(client, world, people):
    """Decision 7: the AI service's read-only data token reads only the allowlisted routes
    (app/core/ai_data_access.py); the profile picture is not one of them, and writes are refused first."""
    assert _upload(client, people["tech"], png(), "a.png", "image/png").status_code == 200
    cid = f"bk-{uuid.uuid4().hex}"
    with get_session_factory()() as db:
        u = db.get(User, uuid.UUID(world["tech_id"]))
        assert u is not None
        user_id = u.id
        minted = create_ai_token(user_id, u.password_hash, cid)
    get_ledger().register(minted.jti, str(user_id), cid, minted.expires_in, 60)
    ai = {"Authorization": f"Bearer {minted.token}", CORRELATION_HEADER: cid}
    try:
        _err(client.get(AVATAR, headers=ai), 403, "ai_route_not_allowed")
        _err(_upload(client, ai, jpeg_with_gps()), 403, "read_only_token")
        _err(client.delete(AVATAR, headers=ai), 403, "read_only_token")
    finally:
        get_ledger().revoke(minted.jti)
    assert client.get(AVATAR, headers=people["tech"]).headers["content-type"] == "image/png"
    client.delete(AVATAR, headers=people["tech"])


def test_storage_failure_keeps_the_previous_picture(app, world, people, monkeypatch):
    h, uid = people["tech"], world["tech_id"]
    with TestClient(app, raise_server_exceptions=False) as c:
        assert _upload(c, h, png(), "a.png", "image/png").status_code == 200
        before, audits = c.get(AVATAR, headers=h).content, len(_audit(uid))

        def broken_stage(self, user_id, content):
            raise OSError("disk full")
        monkeypatch.setattr(AvatarStore, "stage_new", broken_stage)
        _err(_upload(c, h, jpeg_with_gps()), 500, "internal_error")
        monkeypatch.undo()
        assert c.get(AVATAR, headers=h).content == before and len(_audit(uid)) == audits
        assert not _leftovers()

        def broken_mark(self, user_id):
            raise OSError("read-only file system")
        monkeypatch.setattr(AvatarStore, "stage_delete", broken_mark)
        _err(c.delete(AVATAR, headers=h), 500, "internal_error")
        monkeypatch.undo()
        assert c.get(AVATAR, headers=h).content == before and len(_audit(uid)) == audits
        c.delete(AVATAR, headers=h)


def test_database_failure_restores_the_file(app, world, people, monkeypatch):
    h, uid = people["tech"], world["tech_id"]
    original = AuditService.record

    def failing(self, **kw):
        if kw.get("table_name") == "user_avatars":
            raise RuntimeError("simulated database failure after the file was changed")
        return original(self, **kw)

    with TestClient(app, raise_server_exceptions=False) as c:
        # first picture: the failed upload leaves no picture at all
        monkeypatch.setattr(AuditService, "record", failing)
        _err(_upload(c, h, png(), "a.png", "image/png"), 500)
        monkeypatch.undo()
        assert not (_dir() / uuid.UUID(uid).hex).exists() and _me(c, h)["avatar_url"] is None

        # replacing: the previous picture comes back
        assert _upload(c, h, png(), "a.png", "image/png").status_code == 200
        before = c.get(AVATAR, headers=h).content
        monkeypatch.setattr(AuditService, "record", failing)
        _err(_upload(c, h, jpeg_with_gps()), 500)
        assert c.get(AVATAR, headers=h).content == before
        # deleting: the picture comes back
        _err(c.delete(AVATAR, headers=h), 500)
        monkeypatch.undo()
        assert c.get(AVATAR, headers=h).content == before
        assert [a[0] for a in _audit(uid)] == ["INSERT"]
        assert not _leftovers()
        c.delete(AVATAR, headers=h)


def test_concurrent_changes_end_consistent(app, world, people):
    """Uploads and deletes racing from several workers: the stored file always matches the last audit row."""
    h, uid = people["tech"], world["tech_id"]
    pictures = [png(), jpeg_with_gps(), jpeg_with_gps((40, 30), "Other")]
    errors = []

    def worker(i):
        try:
            with TestClient(app) as c:
                for j in range(4):
                    r = (c.delete(AVATAR, headers=h) if (i + j) % 3 == 2
                         else _upload(c, h, pictures[(i + j) % 3]))
                    assert r.status_code in (200, 204), r.text
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    last = _audit(uid)[-1]
    path = _dir() / uuid.UUID(uid).hex
    if last[0] == "DELETE":
        assert not path.exists()
    else:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == last[2]["sha256"]
    with TestClient(app) as c:
        c.delete(AVATAR, headers=h)


def test_changes_wait_for_the_user_row_lock(app, world, people):
    """A change locks the user's row first: while another transaction holds it, nothing is written. Its
    audit row is timed when the change is applied (under the lock), not when its transaction began, so
    audit rows sort in the order the changes really happened."""
    h, uid = people["tech"], world["tech_id"]
    result = {}
    with get_session_factory()() as other:
        other.execute(text("SELECT id FROM users WHERE id = :u FOR UPDATE"), {"u": uid})

        def upload():
            with TestClient(app) as c:
                result["status"] = _upload(c, h, png(), "a.png", "image/png").status_code
        t = threading.Thread(target=upload)
        t.start()
        t.join(1.5)
        assert t.is_alive() and not (_dir() / uuid.UUID(uid).hex).exists()   # waiting, nothing written
        released = other.execute(text("SELECT clock_timestamp()")).scalar()
        other.rollback()                                                       # lock released
    t.join(10)
    assert result["status"] == 200 and (_dir() / uuid.UUID(uid).hex).exists()
    with get_session_factory()() as db:
        stamped = db.execute(text("SELECT max(created_at) FROM audit_logs WHERE table_name = 'user_avatars' "
                                  "AND record_id = :u"), {"u": uid}).scalar()
    assert stamped >= released
    with TestClient(app) as c:
        c.delete(AVATAR, headers=h)


# ---- crashes (B14 review) ---------------------------------------------------------------------------------
# A child process runs the real service against the test database and dies with os._exit() - no exception
# handler, no cleanup, its connection simply drops (PostgreSQL rolls back what was not committed) - either
# just before the commit or just after it. The next access must leave the file matching the audit log.
_CRASH = r"""
import os, sys, uuid
from app.core.database import get_session_factory
from app.models.user import User
from app.services.avatar_service import AvatarService
op, when, uid, path = sys.argv[1:5]
with get_session_factory()() as db:
    user = db.get(User, uuid.UUID(uid))
    real_commit = db.commit
    def crash():
        if when == "after":
            real_commit()
        os._exit(17)
    db.commit = crash
    service = AvatarService(db)
    service.upload(user, open(path, "rb").read()) if op == "upload" else service.delete(user)
os._exit(3)   # the commit was never reached
"""


def _crash(op, when, uid, picture: bytes, tmp_path):
    import subprocess
    import sys
    src = tmp_path / "picture.bin"
    src.write_bytes(picture)
    r = subprocess.run([sys.executable, "-c", _CRASH, op, when, uid, str(src)],
                       cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=60)
    assert r.returncode == 17, r.stderr.decode()[-2000:]


def _consistent(uid):
    """The stored picture is exactly what the audit log says, and nothing is left half-done."""
    rows = _audit(uid)
    path = _dir() / uuid.UUID(uid).hex
    if not rows or rows[-1][0] == "DELETE":
        assert not path.exists()
    else:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == rows[-1][2]["sha256"]
    assert [n for n in _all_files() if n.startswith(uuid.UUID(uid).hex)] == ([path.name] if path.exists() else [])


@pytest.mark.parametrize("op,when", [("upload", "before"), ("upload", "after"),
                                     ("delete", "before"), ("delete", "after")])
def test_a_crash_around_the_commit_is_repaired_on_the_next_access(client, world, people, tmp_path, op, when):
    h, uid = people["tech"], world["tech_id"]
    assert _upload(client, h, png(), "a.png", "image/png").status_code == 200
    first = client.get(AVATAR, headers=h).content
    audits = len(_audit(uid))

    _crash(op, when, uid, jpeg_with_gps(), tmp_path)
    committed = when == "after"
    assert len(_audit(uid)) == audits + (1 if committed else 0)

    me = _me(client, h)                     # the next access repairs
    _consistent(uid)
    if op == "upload":
        g = client.get(AVATAR, headers=h)
        assert g.status_code == 200 and me["avatar_url"]
        assert (g.headers["content-type"] == "image/jpeg") is committed and (g.content == first) is not committed
    else:
        assert (me["avatar_url"] is None) is committed
        assert client.get(AVATAR, headers=h).status_code == (404 if committed else 200)
    client.delete(AVATAR, headers=h)
    _consistent(uid)
