"""B14 profile pictures without a database: the file store (names, privacy, versions, leftovers), the
order of checks, and settling staged changes against the committed audit log - after failures in the
running process and after crashes at every step. The database side (row lock, audit rows, endpoints,
real process crashes) is in tests/test_avatar_api.py."""
import os
import time
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.core.enums import AuditAction
from app.services import avatar_service as av
from app.services.attachment_service import FileTooLargeError, UnsupportedFileError
from app.services.avatar_service import AvatarService, AvatarStore
from tests.test_attachments_api import jpeg_with_gps, png
from tests.test_imports_unit import _assert_owner_only


class FakeDb:
    """Just enough of a Session: audit rows become visible to _latest() only when commit() succeeds."""

    def __init__(self):
        self.pending, self.committed = [], []
        self.fail_commit = None          # an exception to raise on the next commit
        self.commit_then_fail = False    # the commit reaches the server, then the connection breaks
        self.fail_rollback = False
        self.execute = MagicMock()       # the row lock

    def add(self, row):
        self.pending.append(row)

    def commit(self):
        if self.fail_commit and not self.commit_then_fail:
            exc, self.fail_commit = self.fail_commit, None
            raise exc
        self.committed += self.pending
        self.pending = []
        if self.fail_commit:
            exc, self.fail_commit = self.fail_commit, None
            raise exc

    def rollback(self):
        self.pending = []
        if self.fail_rollback:
            raise RuntimeError("rollback failed too")


def _service(tmp_path, db=None):
    db = db or FakeDb()
    service = AvatarService(db, store=AvatarStore(tmp_path / "avatars"))
    service._latest = lambda uid: db.committed[-1] if db.committed else None
    return service


def _user():
    return SimpleNamespace(id=uuid.uuid4(), organization_id=uuid.uuid4())


def _files(tmp_path):
    return sorted(p.name for p in (tmp_path / "avatars").iterdir()) if (tmp_path / "avatars").exists() else []


def test_file_names_come_only_from_user_ids(tmp_path):
    store = AvatarStore(tmp_path)
    uid = uuid.uuid4()
    assert store.path(uid) == tmp_path / uid.hex and store.path(str(uid)) == tmp_path / uid.hex
    assert store.staged_new(uid) == tmp_path / f"{uid.hex}.new"
    assert store.staged_delete(uid) == tmp_path / f"{uid.hex}.del"
    for bad in ("../../etc/passwd", "a/b", "", "C:\\x"):
        with pytest.raises(ValueError):
            store.path(bad)


def test_store_privacy_versions_and_reads(tmp_path):
    store = AvatarStore(tmp_path / "avatars")
    uid = uuid.uuid4()
    assert store.version(uid) is None and store.read(uid) is None
    store.stage_new(uid, b"one")
    store.promote(uid)
    _assert_owner_only(tmp_path / "avatars", store.path(uid))   # POSIX 0700 / 0600; Windows: the real DACL
    v1 = store.version(uid)
    store.stage_new(uid, b"two")                                  # staged: the picture is unchanged
    assert store.read(uid) == b"one" and store.has_staged(uid)
    store.promote(uid)                                            # same size, new file: a new version
    assert store.read(uid) == b"two" and store.version(uid) != v1 and not store.has_staged(uid)
    assert _files(tmp_path) == [uid.hex]                          # no temporary file left


def test_sweep_removes_only_old_leftovers(tmp_path):
    store = AvatarStore(tmp_path)
    uid = uuid.uuid4()
    store.stage_new(uid, b"keep")
    store.promote(uid)
    old, fresh = tmp_path / ".avatar-old", tmp_path / ".avatar-fresh"
    old.write_bytes(b"crash")
    fresh.write_bytes(b"in progress")
    past = time.time() - 2 * 3600
    os.utime(old, (past, past))
    store.sweep()
    assert not old.exists() and fresh.exists() and store.read(uid) == b"keep"


def test_size_is_checked_before_the_image_is_decoded(tmp_path, monkeypatch):
    service = _service(tmp_path)
    monkeypatch.setattr(av, "sanitize", MagicMock(side_effect=AssertionError("must not decode")))
    with pytest.raises(FileTooLargeError):
        service.upload(_user(), b"\xff\xd8\xff" + b"\0" * service.settings.avatar_max_bytes)
    service.db.execute.assert_not_called()          # no lock taken, nothing written
    assert not (tmp_path / "avatars").exists()


def test_bad_images_are_refused_before_anything_is_locked_or_written(tmp_path):
    service = _service(tmp_path)
    for data in (b"", b"plain text", b"%PDF-1.4", jpeg_with_gps()[:200]):
        with pytest.raises(UnsupportedFileError):
            service.upload(_user(), data)
    service.db.execute.assert_not_called()
    assert not (tmp_path / "avatars").exists()


def test_upload_replace_delete_follow_the_committed_log(tmp_path):
    service, user = _service(tmp_path), _user()
    service.upload(user, jpeg_with_gps())
    stored = service.store.read(user.id)
    assert stored.startswith(b"\xff\xd8\xff") and b"SecretCam" not in stored     # metadata removed
    assert [r.action for r in service.db.committed] == [AuditAction.INSERT]
    assert service.url(user) == f"{av.AVATAR_PATH}?v={service.store.version(user.id)}"
    assert service.get(user).mime_type == "image/jpeg"
    service.upload(user, png())
    assert service.get(user).mime_type == "image/png" and _files(tmp_path) == [user.id.hex]
    assert service.delete(user) is True and service.store.read(user.id) is None and _files(tmp_path) == []
    assert [r.action for r in service.db.committed] == [AuditAction.INSERT, AuditAction.UPDATE, AuditAction.DELETE]
    assert service.delete(user) is False and len(service.db.committed) == 3


@pytest.mark.parametrize("had_picture", [False, True])
def test_failed_commit_keeps_the_previous_state(tmp_path, had_picture):
    service, user = _service(tmp_path), _user()
    if had_picture:
        service.upload(user, png())
    service.db.fail_commit = RuntimeError("connection lost")
    with pytest.raises(RuntimeError, match="connection lost"):
        service.upload(user, jpeg_with_gps())
    if had_picture:
        assert service.get(user).mime_type == "image/png"
    else:
        assert service.url(user) is None
    assert _files(tmp_path) == ([user.id.hex] if had_picture else [])


def test_failed_commit_on_delete_keeps_the_picture(tmp_path):
    service, user = _service(tmp_path), _user()
    service.upload(user, png())
    service.db.fail_commit = RuntimeError("connection lost")
    with pytest.raises(RuntimeError):
        service.delete(user)
    assert service.get(user).mime_type == "image/png" and _files(tmp_path) == [user.id.hex]


@pytest.mark.parametrize("op", ["upload", "delete"])
def test_a_commit_that_succeeded_despite_an_error_is_applied(tmp_path, op):
    """The server committed, then the connection broke: the audit log has the change, so the files follow."""
    service, user = _service(tmp_path), _user()
    service.upload(user, png())
    service.db.fail_commit, service.db.commit_then_fail = RuntimeError("connection reset"), True
    with pytest.raises(RuntimeError):
        service.upload(user, jpeg_with_gps()) if op == "upload" else service.delete(user)
    if op == "upload":
        assert service.get(user).mime_type == "image/jpeg"
    else:
        assert service.url(user) is None
    assert _files(tmp_path) == ([user.id.hex] if op == "upload" else [])


def test_when_even_settling_fails_the_next_access_repairs(tmp_path):
    """Database gone: rollback fails, settling fails. The picture stays as it was; staged file left over."""
    db = FakeDb()
    service, user = _service(tmp_path, db), _user()
    service.upload(user, png())
    db.fail_commit, db.fail_rollback = RuntimeError("connection lost"), True
    db.execute.side_effect = [None, RuntimeError("no database")]   # the first lock works, the re-lock fails
    with pytest.raises(RuntimeError, match="connection lost"):     # the original error, not a later one
        service.upload(user, jpeg_with_gps())
    assert service.store.read(user.id).startswith(b"\x89PNG") and service.store.has_staged(user.id)
    db.fail_rollback, db.execute.side_effect = False, None          # the database is back
    assert service.get(user).mime_type == "image/png" and _files(tmp_path) == [user.id.hex]


@pytest.mark.parametrize("op", ["upload", "delete"])
@pytest.mark.parametrize("step", ["staged", "committed"])
def test_crash_states_are_settled_from_the_log(tmp_path, op, step):
    """The files a crash can leave behind at each step, repaired by the next read."""
    service, user = _service(tmp_path), _user()
    service.upload(user, png())
    db = service.db
    if op == "upload":
        service.store.stage_new(user.id, jpeg_with_gps())   # crashed after staging ...
        if step == "committed":                             # ... or after the commit
            staged = service.store.staged_new(user.id).read_bytes()
            db.committed.append(SimpleNamespace(action=AuditAction.UPDATE, new_values=av._facts(staged)))
    else:
        service.store.stage_delete(user.id)
        if step == "committed":
            db.committed.append(SimpleNamespace(action=AuditAction.DELETE, new_values=None))
    committed = step == "committed"
    if op == "upload":
        assert service.get(user).mime_type == ("image/jpeg" if committed else "image/png")
    else:
        assert (service.url(user) is None) is committed
    assert _files(tmp_path) == ([] if op == "delete" and committed else [user.id.hex])


def test_a_staged_file_that_does_not_match_the_log_is_never_promoted(tmp_path):
    service, user = _service(tmp_path), _user()
    service.upload(user, png())
    service.store.stage_new(user.id, jpeg_with_gps())        # bytes the log never confirmed
    assert service.get(user).mime_type == "image/png" and _files(tmp_path) == [user.id.hex]


def test_a_foreign_file_is_never_served(tmp_path):
    service, user = _service(tmp_path), _user()
    service.store.stage_new(user.id, b"<svg onload=alert(1)>")
    service.store.promote(user.id)
    with pytest.raises(Exception) as exc:
        service.get(user)
    assert getattr(exc.value, "status_code", None) == 404


def test_settings_limits():
    base = dict(_env_file=None, database_url="postgresql+psycopg2://u:p@h/d", jwt_secret_key="x" * 40)
    assert Settings(**base).avatar_max_mb == 2 and Settings(**base).avatar_max_bytes == 2 * 1024 * 1024
    for bad in (0, 11):
        with pytest.raises(Exception):
            Settings(**base, avatar_max_mb=bad)


def test_oversized_avatar_upload_is_refused_before_the_body_is_read(client):
    r = client.post("/api/v1/auth/me/avatar", headers={"content-length": str(10 * 1024 * 1024)}, content=b"x")
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
