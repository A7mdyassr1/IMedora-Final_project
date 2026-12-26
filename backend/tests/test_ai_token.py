"""Decision 7 - the AI service's read-only DATA token and the rules every AI callback must pass
(app/core/security.create_ai_token, app/core/ai_data_access.py, app/api/deps.check_ai_data_callback).

The unit tests run without a database. The API tests need TEST_DATABASE_URL (the `world` / `scene` fixtures
remove everything they create).
"""
import logging
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import select, text
from starlette.requests import Request

from app.api.deps import AiBudgetExceededError, AiRouteNotAllowedError, ReadOnlyTokenError, check_ai_data_callback
from app.core.ai_data_access import (
    CORRELATION_HEADER, DATA_TOKEN_AUDIENCE, AiTokenLedger, BudgetExceeded, LedgerFull, UnknownToken, allowed_routes,
    get_ledger, route_allowed,
)
from app.core.config import Settings, get_settings
from app.core.database import get_session_factory
from app.core.exceptions import UnauthorizedError
from app.core.security import (
    AUDIENCE_CLAIM, CID_CLAIM, JTI_CLAIM, READ_ONLY_SCOPE, SCOPE_CLAIM, STAMP_CLAIM, create_access_token,
    create_ai_token, decode_token, hash_password, password_stamp,
)
from app.models import User
from tests.scope_scene import scene  # noqa: F401  (pytest fixture)
from tests.test_devices_flow import cat  # noqa: F401  (pytest fixture)
from tests.world import API, PW, auth

HASH = hash_password("not-a-real-password-1")
CID = "bk-" + "a" * 32
PREFIX = "/api/v1"


def _sign(claims):
    s = get_settings()
    return jwt.encode(claims, s.jwt_secret_key.get_secret_value(), algorithm=s.jwt_algorithm)


def _claims(**over):
    now = datetime.now(timezone.utc)
    base = {"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(seconds=30), STAMP_CLAIM: password_stamp(HASH),
            SCOPE_CLAIM: READ_ONLY_SCOPE, AUDIENCE_CLAIM: DATA_TOKEN_AUDIENCE, JTI_CLAIM: uuid.uuid4().hex, CID_CLAIM: CID}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


# ---- unit: the token itself -----------------------------------------------------------------------------
def test_data_token_claims_and_lifetime():
    uid = uuid.uuid4()
    before = datetime.now(timezone.utc)
    minted = create_ai_token(uid, HASH, CID)
    payload = jwt.decode(minted.token, options={"verify_signature": False})
    assert payload["sub"] == str(uid)
    assert payload[SCOPE_CLAIM] == READ_ONLY_SCOPE == "read"
    assert payload[AUDIENCE_CLAIM] == DATA_TOKEN_AUDIENCE == "imedora-ai-data"
    assert payload[CID_CLAIM] == CID == minted.cid
    assert re.fullmatch(r"[0-9a-f]{32}", payload[JTI_CLAIM]) and payload[JTI_CLAIM] == minted.jti
    assert payload[STAMP_CLAIM] == password_stamp(HASH)               # mandatory: a password change ends it
    # default AI_DATA_TOKEN_TTL_SECONDS 60, bounded by AI_SERVICE_TIMEOUT_SECONDS 30
    assert minted.expires_in == 30
    lifetime = datetime.fromtimestamp(payload["exp"], timezone.utc) - before
    assert timedelta(seconds=25) <= lifetime <= timedelta(seconds=35)
    claims = decode_token(minted.token)
    assert (claims.user_id, claims.read_only, claims.jti, claims.cid) == (uid, True, minted.jti, CID)
    assert minted.token not in repr(minted)                           # never printed


def test_every_token_has_its_own_jti():
    assert len({create_ai_token(uuid.uuid4(), HASH, CID).jti for _ in range(50)}) == 50


def test_lifetime_follows_the_setting_but_never_outlives_the_ai_timeout(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_service_timeout_seconds", 120)
    monkeypatch.setattr(s, "ai_data_token_ttl_seconds", 60)
    assert create_ai_token(uuid.uuid4(), HASH, CID).expires_in == 60
    monkeypatch.setattr(s, "ai_service_timeout_seconds", 10)
    assert create_ai_token(uuid.uuid4(), HASH, CID).expires_in == 10


@pytest.mark.parametrize("cid", ["", "bk-1", "x" * 35, "bk-" + "A" * 32, None])
def test_a_token_is_only_minted_for_a_backend_correlation_id(cid):
    with pytest.raises(ValueError):
        create_ai_token(uuid.uuid4(), HASH, cid)


def test_login_tokens_are_unchanged():
    token, expires_in = create_access_token(uuid.uuid4(), HASH)
    payload = jwt.decode(token, options={"verify_signature": False})
    assert not {SCOPE_CLAIM, AUDIENCE_CLAIM, JTI_CLAIM, CID_CLAIM} & set(payload) and expires_in == 480 * 60
    claims = decode_token(token)
    assert (claims.scope, claims.read_only, claims.jti, claims.cid) == (None, False, None, None)


@pytest.mark.parametrize("claim", [AUDIENCE_CLAIM, JTI_CLAIM, CID_CLAIM])
def test_a_login_token_carrying_data_token_claims_is_rejected(claim):
    now = datetime.now(timezone.utc)
    value = {AUDIENCE_CLAIM: DATA_TOKEN_AUDIENCE, JTI_CLAIM: uuid.uuid4().hex, CID_CLAIM: CID}[claim]
    token = _sign({"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(minutes=5),
                   STAMP_CLAIM: password_stamp(HASH), claim: value})
    with pytest.raises(UnauthorizedError):
        decode_token(token)


@pytest.mark.parametrize("over", [
    {SCOPE_CLAIM: "admin"}, {SCOPE_CLAIM: ""}, {SCOPE_CLAIM: "READ"}, {SCOPE_CLAIM: ["read"]},
    {AUDIENCE_CLAIM: None}, {AUDIENCE_CLAIM: "imedora-ai"}, {AUDIENCE_CLAIM: [DATA_TOKEN_AUDIENCE, "x"]},
    {JTI_CLAIM: None}, {JTI_CLAIM: "1"}, {JTI_CLAIM: "G" * 32}, {JTI_CLAIM: 7},
    {CID_CLAIM: None}, {CID_CLAIM: "bk-1"}, {CID_CLAIM: "bk-" + "a" * 32 + "\n"},
    {"exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
], ids=lambda o: ",".join(f"{k}={v!r}"[:30] for k, v in o.items()))
def test_wrong_audience_scope_identifier_or_expiry_is_rejected(over):
    with pytest.raises(UnauthorizedError):
        decode_token(_sign(_claims(**over)))


def test_a_token_signed_with_another_key_is_rejected():
    token = jwt.encode(_claims(), "x" * 40, algorithm="HS256")
    with pytest.raises(UnauthorizedError):
        decode_token(token)


@pytest.mark.parametrize("field, value, ok", [
    ("ai_data_token_ttl_seconds", 4, False), ("ai_data_token_ttl_seconds", 5, True),
    ("ai_data_token_ttl_seconds", 120, True), ("ai_data_token_ttl_seconds", 121, False),
    ("ai_data_token_max_calls", 0, False), ("ai_data_token_max_calls", 1, True),
    ("ai_data_token_max_calls", 200, True), ("ai_data_token_max_calls", 201, False),
])
def test_data_token_settings_stay_bounded(field, value, ok):
    base = dict(database_url="postgresql+psycopg2://u:p@h/db", jwt_secret_key="k" * 40)
    if ok:
        assert getattr(Settings(**base, **{field: value}), field) == value
    else:
        with pytest.raises(ValidationError):
            Settings(**base, **{field: value})


def test_callbacks_are_off_by_default():
    assert Settings(database_url="postgresql+psycopg2://u:p@h/db", jwt_secret_key="k" * 40).ai_data_callbacks_enabled is False


# ---- unit: the ledger (budget, binding, revocation) ------------------------------------------------------
class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_budget_is_enforced_and_counted():
    ledger = AiTokenLedger()
    ledger.register("a" * 32, "u1", CID, 30, budget=3)
    assert [ledger.spend("a" * 32, "u1", CID) for _ in range(3)] == [2, 1, 0]
    with pytest.raises(BudgetExceeded):
        ledger.spend("a" * 32, "u1", CID)
    assert ledger.calls_made("a" * 32) == 3


def test_unknown_revoked_expired_or_rebound_identifiers_are_refused():
    clock = Clock()
    ledger = AiTokenLedger(clock=clock)
    with pytest.raises(UnknownToken):
        ledger.spend("b" * 32, "u1", CID)                                   # never issued by this process
    ledger.register("c" * 32, "u1", CID, 30, budget=5)
    with pytest.raises(UnknownToken):
        ledger.spend("c" * 32, "u2", CID)                                   # another user
    with pytest.raises(UnknownToken):
        ledger.spend("c" * 32, "u1", "bk-" + "b" * 32)                     # another correlation id
    with pytest.raises(UnknownToken):
        ledger.register("c" * 32, "u1", CID, 30, budget=5)                  # a jti is issued once
    ledger.revoke("c" * 32)
    with pytest.raises(UnknownToken):
        ledger.spend("c" * 32, "u1", CID)                                   # token reuse after the chat
    ledger.register("d" * 32, "u1", CID, 30, budget=5)
    clock.now += 31
    with pytest.raises(UnknownToken):
        ledger.spend("d" * 32, "u1", CID)                                   # expired
    assert len(ledger) == 0                                                 # expired entries are dropped


def test_the_budget_holds_under_concurrency():
    ledger = AiTokenLedger()
    ledger.register("e" * 32, "u1", CID, 30, budget=60)
    ok, refused = [], []

    def worker():
        for _ in range(10):
            try:
                ledger.spend("e" * 32, "u1", CID)
                ok.append(1)
            except BudgetExceeded:
                refused.append(1)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert (len(ok), len(refused)) == (60, 140)


def test_the_ledger_never_grows_without_bound():
    ledger = AiTokenLedger(max_entries=2)
    ledger.register("1" * 32, "u", CID, 30, 1)
    ledger.register("2" * 32, "u", CID, 30, 1)
    with pytest.raises(LedgerFull):
        ledger.register("3" * 32, "u", CID, 30, 1)


# ---- unit: the route allowlist against the real application ----------------------------------------------
EXCLUDED = ["/users", "/users/{user_id}", "/auth/me", "/notifications", "/attachments/{attachment_id}",
            "/tickets/mine", "/tickets/{ticket_id}/attachments", "/organizations/{organization_id}",
            "/parts", "/parts/{part_id}", "/inventory/{inventory_id}", "/inventory/{inventory_id}/movements",
            "/devices/qr/{qr_identifier}", "/devices/{device_id}/history", "/maintenance-types",
            "/maintenance-schedules", "/maintenance-records/{record_id}", "/qa-records/{record_id}",
            "/risk-assessments", "/risk-assessments/{assessment_id}", "/device-models", "/manufacturers"]


def test_every_allowed_route_and_parameter_exists_in_the_api(app):
    paths = app.openapi()["paths"]
    for template, params in allowed_routes(PREFIX).items():
        assert "get" in paths.get(template, {}), template
        real = {p["name"] for p in paths[template]["get"].get("parameters", []) if p["in"] == "query"}
        assert params <= real, (template, params - real)


@pytest.mark.parametrize("path", EXCLUDED)
def test_excluded_routes_are_not_allowed(path):
    concrete = re.sub(r"\{[^}]+\}", "3f9a1c2b-0000-0000-0000-000000000000", path)
    assert not route_allowed(PREFIX, path, PREFIX + concrete, [])
    assert not route_allowed(PREFIX, PREFIX + path, PREFIX + concrete, [])


def test_template_and_path_must_agree():
    dev = "3f9a1c2b-0000-0000-0000-000000000000"
    assert route_allowed(PREFIX, "/devices/{device_id}", f"{PREFIX}/devices/{dev}", [])
    assert route_allowed(PREFIX, PREFIX + "/devices/{device_id}",
                         f"{PREFIX}/devices/{dev}", [])                     # older FastAPI spelling
    assert not route_allowed(PREFIX, "/devices/{device_id}", f"/devices/{dev}", [])          # outside the API
    assert not route_allowed(PREFIX, "/devices/{device_id}", f"{PREFIX}/devices/{dev}/x", [])
    assert not route_allowed(PREFIX, "/devices", f"{PREFIX}/users", [])
    assert not route_allowed(PREFIX, None, f"{PREFIX}/devices", [])


def test_parameters_outside_a_routes_list_are_refused():
    assert route_allowed(PREFIX, "/devices", PREFIX + "/devices", ["q", "page_size"])
    for extra in ("include_archived", "hospital_id", "sort", "x"):
        assert not route_allowed(PREFIX, "/devices", PREFIX + "/devices", [extra]), extra
    assert not route_allowed(PREFIX, "/tickets", PREFIX + "/tickets", ["include_deleted"])
    assert not route_allowed(PREFIX, "/tickets", PREFIX + "/tickets", ["assigned_to"])


def test_no_excluded_route_is_on_the_list():
    allowed = set(allowed_routes(PREFIX))
    assert not allowed & {PREFIX + p for p in EXCLUDED}
    assert PREFIX + "/ai/chat" not in allowed


# ---- unit: the callback rules (check_ai_data_callback) ---------------------------------------------------
def _request(method="GET", template="/devices", query=b"", cid=CID, extra_headers=()):
    headers = [(b"authorization", b"Bearer TOKEN-SECRET-77")]
    if cid is not None:
        headers.append((CORRELATION_HEADER.lower().encode(), cid.encode()))
    headers.extend(extra_headers)
    path = PREFIX + re.sub(r"\{[^}]+\}", "3f9a1c2b-0000-0000-0000-000000000000", template)
    return Request({"type": "http", "method": method, "path": path, "query_string": query,
                    "headers": headers, "route": SimpleNamespace(path=template)})


def _user(role="technician"):
    return SimpleNamespace(id=uuid.uuid4(), role=SimpleNamespace(name=role))


def _issued(user, budget=3):
    jti = uuid.uuid4().hex
    get_ledger().register(jti, str(user.id), CID, 30, budget)
    return SimpleNamespace(read_only=True, jti=jti, cid=CID)


def test_a_valid_callback_passes_and_is_counted(caplog):
    user = _user()
    claims = _issued(user)
    with caplog.at_level(logging.INFO):
        check_ai_data_callback(_request(query=b"q=SECRET-QUERY-VALUE&page_size=5"), user, claims)
    assert get_ledger().calls_made(claims.jti) == 1
    assert "SECRET-QUERY-VALUE" not in caplog.text and "TOKEN-SECRET-77" not in caplog.text
    assert "params=page_size,q" in caplog.text and "route=/devices " in caplog.text


def test_forged_parameter_names_never_reach_the_log(caplog):
    user = _user()
    with caplog.at_level(logging.INFO):
        with pytest.raises(AiRouteNotAllowedError):
            check_ai_data_callback(_request(query=b"x%0Aoutcome%3Dallowed=1&q=a"), user, _issued(user))
    assert "outcome=allowed" not in caplog.text and "params=q,+1 invalid" in caplog.text


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def test_only_get_is_allowed(method):
    user = _user()
    with pytest.raises(ReadOnlyTokenError):
        check_ai_data_callback(_request(method=method), user, _issued(user))


def test_department_users_get_no_data_access():
    user = _user("department_user")
    with pytest.raises(AiRouteNotAllowedError):
        check_ai_data_callback(_request(), user, _issued(user))


@pytest.mark.parametrize("template, query", [("/users", b""), ("/auth/me", b""), ("/notifications", b""),
                                             ("/attachments/{attachment_id}", b""),
                                             ("/devices", b"include_archived=true"),
                                             ("/tickets", b"include_deleted=true")])
def test_routes_and_parameters_off_the_list_are_403(template, query):
    user = _user()
    claims = _issued(user)
    with pytest.raises(AiRouteNotAllowedError):
        check_ai_data_callback(_request(template=template, query=query), user, claims)
    assert get_ledger().calls_made(claims.jti) == 0                       # refused calls are not counted


@pytest.mark.parametrize("cid, extra", [(None, ()), ("bk-" + "b" * 32, ()), ("", ()),
                                        (CID, ((CORRELATION_HEADER.lower().encode(), CID.encode()),))])
def test_a_missing_wrong_or_repeated_correlation_id_is_401(cid, extra):
    user = _user()
    with pytest.raises(UnauthorizedError):
        check_ai_data_callback(_request(cid=cid, extra_headers=extra), user, _issued(user))


def test_unknown_revoked_and_exhausted_tokens():
    user = _user()
    with pytest.raises(UnauthorizedError):                              # never issued here
        check_ai_data_callback(_request(), user, SimpleNamespace(read_only=True, jti=uuid.uuid4().hex, cid=CID))
    claims = _issued(user, budget=1)
    check_ai_data_callback(_request(), user, claims)
    with pytest.raises(AiBudgetExceededError) as exc:
        check_ai_data_callback(_request(), user, claims)
    assert exc.value.status_code == 429
    claims = _issued(user)
    get_ledger().revoke(claims.jti)
    with pytest.raises(UnauthorizedError):                              # reuse after the chat ended
        check_ai_data_callback(_request(), user, claims)


def test_a_token_bound_to_another_user_is_refused():
    owner, other = _user(), _user()
    with pytest.raises(UnauthorizedError):
        check_ai_data_callback(_request(), other, _issued(owner))


# ---- API: what the token may and may not do (PostgreSQL) -------------------------------------------------
def _db_user(email):
    with get_session_factory()() as db:
        return db.scalar(select(User).where(User.email == email))


def _ai(email, budget=60):
    """Headers of an AI callback for `email`: a data token registered like AiChatService does."""
    u = _db_user(email)
    cid = f"bk-{uuid.uuid4().hex}"
    minted = create_ai_token(u.id, u.password_hash, cid)
    get_ledger().register(minted.jti, str(u.id), cid, minted.expires_in, budget)
    return {"Authorization": f"Bearer {minted.token}", CORRELATION_HEADER: cid}, minted


def _signed_in_routes(app):
    """(METHOD, path with placeholder ids) of every operation that requires sign-in (OpenAPI: the bearer
    scheme appears exactly on operations depending on get_current_user)."""
    for path, operations in app.openapi()["paths"].items():
        for method, op in operations.items():
            if any("HTTPBearer" in s for s in op.get("security", [])):
                yield method.upper(), path, re.sub(r"\{[^}]+\}", lambda _: str(uuid.uuid4()), path)


def _audit_rows(org):
    with get_session_factory()() as db:
        return db.scalar(text("SELECT count(*) FROM audit_logs WHERE organization_id = :o"), {"o": org})


def test_every_write_endpoint_refuses_the_ai_token(app, client, world):
    writes = [(m, p) for m, _, p in _signed_in_routes(app) if m != "GET"]
    assert len(writes) > 40 and ("POST", f"{API}/tickets") in writes
    before = _audit_rows(world["org"])
    for method, path in writes:
        headers, _ = _ai(world["admin"])
        r = client.request(method, path, headers=headers, json={})
        assert r.status_code == 403, (method, path, r.status_code, r.text)
        assert r.json()["error"]["code"] == "read_only_token", (method, path, r.text)
    assert _audit_rows(world["org"]) == before


def test_every_get_route_off_the_list_is_403(app, client, world):
    allowed = set(allowed_routes(API))
    refused = [(t, p) for m, t, p in _signed_in_routes(app) if m == "GET" and t not in allowed]
    assert len(refused) > 15 and any(t == f"{API}/users" for t, _ in refused)
    for template, path in refused:
        headers, _ = _ai(world["admin"])
        r = client.get(path, headers=headers)
        assert r.status_code == 403 and r.json()["error"]["code"] == "ai_route_not_allowed", (template, r.text)


def test_the_users_own_token_is_not_affected(client, world):
    r = client.get(f"{API}/auth/me", headers=auth(client, world["tech"]))
    assert r.status_code == 200


@pytest.mark.parametrize("who", ["admin", "tech_h1", "eng_h2"])
def test_allowed_reads_see_exactly_what_the_user_sees(client, scene, who):
    emails = {"admin": scene["world"]["admin"], "tech_h1": scene["world"]["tech"],
              "eng_h2": f"eng-h2-{scene['world']['sfx']}@b2.test"}
    own = scene["h"][who]
    d = scene["d"]
    for path in ("/devices?page_size=100", f"/devices/{d['icu']['id']}", f"/devices/{d['h2']['id']}",
                 f"/devices/{d['icu']['id']}/tickets", "/tickets?page_size=100", "/qa-records/summary",
                 "/risk-assessments/summary", "/inventory?low_stock=true"):
        headers, _ = _ai(emails[who])
        mine, theirs = client.get(f"{API}{path}", headers=own), client.get(f"{API}{path}", headers=headers)
        assert (theirs.status_code, theirs.json()) == (mine.status_code, mine.json()), (who, path)


def test_cross_hospital_and_guessed_ids_stay_invisible(client, scene):
    w, d = scene["world"], scene["d"]
    for path in (f"/devices/{d['h2']['id']}", f"/devices/{d['h2']['id']}/tickets", f"/devices/{uuid.uuid4()}",
                 f"/tickets/{uuid.uuid4()}", f"/devices/{d['h2']['id']}/qa-records"):
        headers, _ = _ai(w["tech"])                                    # technician of H1
        assert client.get(f"{API}{path}", headers=headers).status_code == 404, path
    headers, _ = _ai(w["tech"])
    r = client.get(f"{API}/devices?page_size=100", headers=headers)
    assert d["h2"]["id"] not in {i["id"] for i in r.json()["items"]}
    headers, _ = _ai(w["admin"])                                       # another organization's hospital
    r = client.get(f"{API}/inventory?hospital_id={w['oh']}", headers=headers)
    assert r.status_code in (403, 404) or r.json()["items"] == []


def test_department_user_tokens_are_refused(client, scene):
    headers, _ = _ai(scene["world"]["staff"])
    r = client.get(f"{API}/devices", headers=headers)
    assert r.status_code == 403 and r.json()["error"]["code"] == "ai_route_not_allowed"


def test_correlation_budget_and_revocation_over_http(client, world):
    headers, minted = _ai(world["tech"], budget=2)
    assert client.get(f"{API}/devices", headers={**headers, CORRELATION_HEADER: "bk-" + "0" * 32}).status_code == 401
    assert client.get(f"{API}/devices", headers=headers).status_code == 200
    assert client.get(f"{API}/devices", headers=headers).status_code == 200
    r = client.get(f"{API}/devices", headers=headers)
    assert r.status_code == 429 and r.json()["error"]["code"] == "ai_budget_exceeded"
    headers, minted = _ai(world["tech"])
    get_ledger().revoke(minted.jti)
    assert client.get(f"{API}/devices", headers=headers).status_code == 401


def test_it_ends_with_a_password_change(client, world):
    headers, _ = _ai(world["tech"])
    assert client.get(f"{API}/devices", headers=headers).status_code == 200
    with get_session_factory()() as db:
        db.execute(text("UPDATE users SET password_hash = :h WHERE email = :e"), {"h": hash_password(PW + "x"),
                                                                                  "e": world["tech"]})
        db.commit()
    assert client.get(f"{API}/devices", headers=headers).status_code == 401


def test_it_ends_with_deactivation(client, world):
    headers, _ = _ai(world["tech"])
    assert client.get(f"{API}/devices", headers=headers).status_code == 200
    with get_session_factory()() as db:
        db.execute(text("UPDATE users SET is_active = false WHERE email = :e"), {"e": world["tech"]})
        db.commit()
    assert client.get(f"{API}/devices", headers=headers).status_code == 401


def test_expired_wrong_audience_or_tampered_tokens_are_401_whatever_the_method(client, world):
    u = _db_user(world["admin"])
    cid = f"bk-{uuid.uuid4().hex}"
    jti = uuid.uuid4().hex
    get_ledger().register(jti, str(u.id), cid, 30, 60)
    now = datetime.now(timezone.utc)
    base = {"sub": str(u.id), "iat": now, "exp": now + timedelta(seconds=30), SCOPE_CLAIM: READ_ONLY_SCOPE,
            STAMP_CLAIM: password_stamp(u.password_hash), AUDIENCE_CLAIM: DATA_TOKEN_AUDIENCE, JTI_CLAIM: jti,
            CID_CLAIM: cid}
    bad = {
        "expired": _sign({**base, "exp": now - timedelta(seconds=1)}),
        "no stamp": _sign({k: v for k, v in base.items() if k != STAMP_CLAIM}),
        "wrong audience": _sign({**base, AUDIENCE_CLAIM: "imedora-ai"}),
        "scope raised": _sign({**base, SCOPE_CLAIM: "admin"}),
    }
    for name, token in bad.items():
        h = {"Authorization": f"Bearer {token}", CORRELATION_HEADER: cid}
        assert client.get(f"{API}/devices", headers=h).status_code == 401, name
        assert client.post(f"{API}/tickets", headers=h, json={}).status_code == 401, name
