"""Integration contract: contexts signed by the BACKEND (backend/app/core/ai_context.py, B9 x AI-11.2) against
the AI's REAL verifier and HTTP service.

The backend module is loaded from its file (it depends on the standard library and `cryptography` only), so
this checks the two sides' actual code against each other:
- every backend role's context verifies under build_trusted_verifier() (canonical form, Ed25519, issuer,
  audience, lifetime) and yields exactly the scope the backend intends - never wider than its own rules;
- over HTTP a backend context is single-use, and the scope is enforced on real tool calls.

No network, no provider: mock LLM and spy data provider (ai/tests/test_http_service.py wiring); mock data has
org-1 with hospitals h1 (dev-001, a Philips Ventilator) and h2 (dev-005, an MRI Scanner).
"""
import importlib.util
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from ai.runtime.trust import build_trusted_verifier
from ai.security.errors import AuthorizationError
from ai.security.permissions import CROSS_HOSPITAL_READ, DOCUMENTS_READ, HOSPITAL_PERMISSIONS, KNOWLEDGE_READ
from ai.service.app import create_app
from ai.tests.test_http_service import NO_MORE_TOOLS, ask, hermetic, plan, settings, wiring  # noqa: F401

BACKEND_MODULE = Path(__file__).resolve().parents[2] / "backend" / "app" / "core" / "ai_context.py"
if not BACKEND_MODULE.exists():  # pragma: no cover - the AI package without the backend next to it
    pytest.skip("backend/app/core/ai_context.py is not present", allow_module_level=True)

_spec = importlib.util.spec_from_file_location("imedora_backend_ai_context", BACKEND_MODULE)
backend = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backend)

ORG, OWN, OTHER = "org-1", "h1", "h2"


@pytest.fixture
def signing_key(tmp_path, monkeypatch):
    """The backend's key pair: the AI is configured with the public half only (as in deployment)."""
    key = Ed25519PrivateKey.generate()
    pem = tmp_path / "backend_context_public.pem"
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo))
    monkeypatch.setenv("AI_AUTH_PUBLIC_KEY_FILE", str(pem))
    monkeypatch.setenv("AI_AUTH_ISSUER", "imedora-backend")      # the backend's AI_CONTEXT_ISSUER default
    monkeypatch.setenv("AI_AUTH_AUDIENCE", "imedora-ai")         # the backend's AI_CONTEXT_AUDIENCE default
    return key


def _signer(key, issuer="imedora-backend", audience="imedora-ai"):
    return backend.AiContextSigner(key, issuer, audience, 60)


def _token(key, role, **kw):
    return _signer(key, **kw.pop("signer", {})).token_for(role=role, user_id="user-1", organization_id=ORG,
                                                          own_hospital_id=OWN, organization_hospital_ids=[OWN, OTHER])


def test_the_two_sides_agree_on_the_permission_codes():
    assert set(backend.HOSPITAL_READ_PERMISSIONS) == set(HOSPITAL_PERMISSIONS)
    assert (backend.KNOWLEDGE_READ, backend.DOCUMENTS_READ, backend.CROSS_HOSPITAL_READ) == (
        KNOWLEDGE_READ, DOCUMENTS_READ, CROSS_HOSPITAL_READ)


@pytest.mark.parametrize("role, hospitals, org_permissions", [
    ("admin", {OWN, OTHER}, {KNOWLEDGE_READ, DOCUMENTS_READ, CROSS_HOSPITAL_READ}),
    ("biomedical_engineer", {OWN}, {KNOWLEDGE_READ, DOCUMENTS_READ}),
    ("technician", {OWN}, {KNOWLEDGE_READ, DOCUMENTS_READ}),
    ("department_user", set(), {KNOWLEDGE_READ, DOCUMENTS_READ}),
])
def test_every_backend_role_verifies_under_the_real_ai_verifier(signing_key, role, hospitals, org_permissions):
    verifier, _ = build_trusted_verifier()
    context = verifier.verify(_token(signing_key, role)).context
    assert (context.user_id, context.organization_id, context.user_status) == ("user-1", ORG, "active")
    assert set(context.authorized_hospital_ids) == hospitals
    assert all(set(context.permissions_in(h)) == set(HOSPITAL_PERMISSIONS) for h in hospitals)
    assert set(context.organization_permissions) == org_permissions


def test_a_backend_context_is_accepted_once(signing_key):
    verifier, _ = build_trusted_verifier()
    token = _token(signing_key, "technician")
    verifier.verify(token)
    with pytest.raises(AuthorizationError) as exc:
        verifier.verify(token)
    assert exc.value.detail == "replayed"


@pytest.mark.parametrize("signer, why", [({"issuer": "another-backend"}, "issuer"), ({"audience": "x"}, "audience")])
def test_a_misconfigured_backend_is_refused(signing_key, signer, why):
    verifier, _ = build_trusted_verifier()
    with pytest.raises(AuthorizationError):
        verifier.verify(_token(signing_key, "technician", signer=signer))
    with pytest.raises(AuthorizationError):                     # a key the AI does not trust
        verifier.verify(_token(Ed25519PrivateKey.generate(), "technician"))


# ---- over HTTP, against the real AI-11.2 service ---------------------------------------------------------
@pytest.fixture
def ai_service(signing_key, wiring):  # noqa: F811 - the imported fixture
    with TestClient(create_app(settings=settings()), raise_server_exceptions=False) as c:
        yield c


def test_the_backend_request_is_served_and_its_context_used_once(ai_service, signing_key, wiring):  # noqa: F811
    wiring.replies(NO_MORE_TOOLS, "Hello.")
    token = _token(signing_key, "technician")
    body = {"question": "Hello", "history": [{"role": "user", "content": "Hi"}]}   # exactly what the backend sends
    r = ask(ai_service, token, body)
    assert r.status_code == 200 and r.json()["response"]["message"]
    assert r.headers["X-Correlation-ID"].startswith("bk-")
    r = ask(ai_service, token, body)                              # a retry must be signed again
    assert (r.status_code, r.json()["error_code"]) == (401, "AUTH_CONTEXT_INVALID")


def test_hospital_staff_read_their_own_hospital_only(ai_service, signing_key, wiring):  # noqa: F811
    wiring.replies(plan(("get_device", {"device_id": "dev-001"})), NO_MORE_TOOLS, "DEV-001 is a Philips Ventilator.")
    r = ask(ai_service, _token(signing_key, "technician"), {"question": "Status of dev-001?"})
    assert r.status_code == 200 and any(name == "get_device" for name, _, _ in wiring.provider.calls)
    wiring.replies(plan(("get_device", {"device_id": "dev-005"})), NO_MORE_TOOLS, "I could not find it.")
    r = ask(ai_service, _token(signing_key, "technician"), {"question": "Status of dev-005?"})
    assert r.status_code in (200, 403)
    assert "MRI Scanner" not in wiring.prompts() and "MRI Scanner" not in r.text   # h2 never reaches the model


def test_department_users_get_no_hospital_data(ai_service, signing_key, wiring):  # noqa: F811
    wiring.replies(plan(("get_device", {"device_id": "dev-001"})), NO_MORE_TOOLS, "Not available.")
    r = ask(ai_service, _token(signing_key, "department_user"), {"question": "Status of dev-001?"})
    # the attempted hospital-data tool is refused (403 DENIED; the backend turns it into a plain answer)
    assert (r.status_code, r.json()["status"]) == (403, "DENIED")
    assert not any(name == "get_device" for name, _, _ in wiring.provider.calls)
    assert "Philips Ventilator" not in wiring.prompts()


def test_department_users_can_still_ask_general_questions(ai_service, signing_key, wiring):  # noqa: F811
    wiring.replies(NO_MORE_TOOLS, "A defibrillator delivers a controlled electric shock.")
    r = ask(ai_service, _token(signing_key, "department_user"), {"question": "What does a defibrillator do?"})
    assert r.status_code == 200 and r.json()["response"]["message"]
    assert wiring.provider.calls == []


def test_an_admin_reads_across_the_organizations_hospitals(ai_service, signing_key, wiring):  # noqa: F811
    wiring.replies(plan(("get_device", {"device_id": "dev-005"})), NO_MORE_TOOLS, "DEV-005 is an MRI Scanner.")
    r = ask(ai_service, _token(signing_key, "admin"), {"question": "Status of dev-005?"})
    assert r.status_code == 200 and any(name == "get_device" for name, _, _ in wiring.provider.calls)


def test_a_backend_correlation_id_survives_the_real_verifier_and_binds_the_data_token(signing_key):
    """Decision 7: the backend signs the context and mints the data token with ONE correlation id; the AI binds the
    data token to the VERIFIED context's id, which must therefore be exactly what the backend put in."""
    from ai.services.data.backend_provider import DataCredential
    verifier, _ = build_trusted_verifier()
    cid = "bk-" + "e" * 32
    token = _signer(signing_key).token_for(role="technician", user_id="user-1", organization_id=ORG,
                                           own_hospital_id=OWN, organization_hospital_ids=[OWN], correlation_id=cid)
    trusted = verifier.verify(token)
    assert trusted.correlation_id == cid
    assert DataCredential("a.b.c", trusted.correlation_id).correlation_id == cid
    # Without an explicit id the backend still generates one of the same form.
    generated = verifier.verify(_token(signing_key, "technician")).correlation_id
    assert DataCredential("a.b.c", generated).correlation_id == generated
