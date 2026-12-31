"""POST /auth/logout: the token of that sign-in stops working at once (app/core/revoked_tokens.py). The first half needs
no database; the second runs against real PostgreSQL."""
import threading

import pytest

from app.core.revoked_tokens import RevokedTokens
from app.core.security import create_access_token, decode_token
from tests.world import API, auth, login

TOKEN = "aaaa.bbbb.cccA"


# ---- no database ------------------------------------------------------------------------
def test_a_token_is_remembered_until_it_would_have_expired():
    now = [100.0]
    revoked = RevokedTokens(clock=lambda: now[0])
    revoked.add(TOKEN, 200.0)
    assert TOKEN in revoked and "aaaa.bbbb2.cccA" not in revoked
    now[0] = 201.0
    revoked.add("x.y.z", 300.0)  # expired entries are dropped: the signature check refuses that token by itself
    assert len(revoked) == 1


def test_another_spelling_of_the_signature_is_the_same_token():
    revoked = RevokedTokens()
    revoked.add(TOKEN, 9e9)
    assert "aaaa.bbbb.cccB" in revoked


def test_the_list_is_bounded_and_holds_no_token():
    revoked = RevokedTokens(clock=lambda: 0.0, max_entries=2)
    for n, until in enumerate((30.0, 10.0, 20.0)):
        revoked.add(f"h.p{n}.s", until)
    assert len(revoked) == 2 and "h.p1.s" not in revoked and "h.p0.s" in revoked and "h.p2.s" in revoked
    assert not any("h.p" in key for key in revoked._until)


def test_it_can_be_used_from_many_threads():
    revoked = RevokedTokens()
    threads = [threading.Thread(target=lambda n=n: [revoked.add(f"h.{n}-{i}.s", 9e9) for i in range(200)]) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(revoked) == 1600


def test_two_sign_ins_of_the_same_second_have_different_tokens():
    import uuid
    uid = uuid.uuid4()
    (a, seconds), (b, _) = create_access_token(uid, "hash"), create_access_token(uid, "hash")
    assert a != b and decode_token(a).user_id == uid
    assert decode_token(a).expires_at > 0 and seconds > 0


# ---- real PostgreSQL --------------------------------------------------------------------
def _me(client, headers):
    return client.get(f"{API}/auth/me", headers=headers)


@pytest.mark.parametrize("who", ["admin", "tech", "staff"])
def test_signing_out_ends_that_sign_in_and_no_other(client, world, who):
    phone, tablet = auth(client, world[who]), auth(client, world[who])
    r = client.post(f"{API}/auth/logout", headers=phone)
    assert r.status_code == 204 and r.content == b""
    refused = _me(client, phone)
    assert refused.status_code == 401 and refused.json()["error"]["message"] == "Invalid or expired token."
    assert client.get(f"{API}/devices", headers=phone).status_code == 401
    assert _me(client, tablet).status_code == 200
    assert client.post(f"{API}/auth/logout", headers=phone).status_code == 401  # already signed out
    assert login(client, world[who]).status_code == 200                         # and may sign in again
    assert _me(client, auth(client, world[who])).status_code == 200


def test_signing_out_needs_a_valid_token(client, world):
    assert client.post(f"{API}/auth/logout").status_code == 401
    assert client.post(f"{API}/auth/logout", headers={"Authorization": "Bearer not.a.token"}).status_code == 401


def test_the_read_only_ai_token_cannot_sign_a_user_out(client, world):
    from app.core.database import get_session_factory
    from app.core.security import create_ai_token
    from app.models import User
    with get_session_factory()() as db:
        user = db.query(User).filter(User.email == world["tech"]).one()
        token = create_ai_token(user.id, user.password_hash, "bk-" + "a" * 32).token
    assert client.post(f"{API}/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_the_token_is_not_written_to_the_log(client, world, caplog):
    headers = auth(client, world["tech"])
    with caplog.at_level("DEBUG"):
        client.post(f"{API}/auth/logout", headers=headers)
        _me(client, headers)
    assert "signed out" in caplog.text and headers["Authorization"].split()[1] not in caplog.text
