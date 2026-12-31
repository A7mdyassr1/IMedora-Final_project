"""The printed protocol: draft mark, missing data, the stored final version, amendments, no prices for technicians.
PostgreSQL only (fixtures: tests/contract_scene.py)."""
import pytest

from app.documents import layout
from app.services.attachment_service import AttachmentService
from tests.contract_scene import contracts  # noqa: F401
from tests.pdf_text import pages, text
from tests.scope_scene import scene  # noqa: F401
from tests.test_devices_flow import cat  # noqa: F401
from tests.ticket_scene import tickets  # noqa: F401

URL = "/api/v1/maintenance-contracts"


def pdf(client, headers, cid, **params):
    return client.get(f"{URL}/{cid}/protocol.pdf", headers=headers, params=params)


def test_a_draft_is_marked_and_lists_what_is_missing(client, contracts):
    h = contracts["h"]
    c = contracts["contract"](value=None)
    r = pdf(client, h["eng_h1"], c["id"], language="en")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    out = pages(r.content)
    assert all("DRAFT" in page for page in out) and f"Page {len(out)} of {len(out)}" in out[-1]
    assert "Missing data blocks the final version" in out[0] and "contract value" in out[0]
    assert "S-ICU" in out[-1] and f"MP-{c['contract_number']}" in out[0]
    assert pdf(client, h["eng_h1"], c["id"], language="ar").status_code == 200
    assert pdf(client, h["eng_h1"], c["id"], language="fr").status_code == 422
    assert [pdf(client, h[who], c["id"]).status_code for who in ("tech_h1", "dept_icu", "eng_h2")] == [403, 403, 404]


def test_signing_stores_one_final_version_that_never_changes(client, contracts):
    h = contracts["h"]
    c = contracts["contract"]()
    assert contracts["sign"](c["id"], protocol_language="en").status_code == 200
    docs = client.get(f"{URL}/{c['id']}/documents", headers=h["admin"]).json()
    assert [d["kind"] for d in docs] == ["final_protocol"] and docs[0]["mime_type"] == "application/pdf"
    final = pdf(client, h["admin"], c["id"], language="ar").content  # signed: always the stored file
    words = text(final)
    assert "DRAFT" not in words and "250,000.50 EGP" in words and "Clause 14" in words
    assert client.get(f"/api/v1/attachments/{docs[0]['id']}", headers=h["admin"]).content == final
    client.patch(f"/api/v1/maintenance-companies/{c['company']['id']}", headers=h["admin"], json={"phone": "999"})
    assert pdf(client, h["admin"], c["id"]).content == final
    assert client.delete(f"/api/v1/attachments/{docs[0]['id']}", headers=h["admin"]).status_code == 409
    assert client.get(f"/api/v1/attachments/{docs[0]['id']}", headers=h["tech_h1"]).status_code == 404

    a = client.post(f"{URL}/{c['id']}/amendments", headers=h["eng_h1"], json={
        "signed_date": contracts["day"](0), **contracts["signatures"], "description": "Higher value", "changes": {"value": "300000"}})
    assert a.status_code == 201, a.text
    docs = client.get(f"{URL}/{c['id']}/documents", headers=h["admin"]).json()
    amendment = next(d for d in docs if d["kind"] == "amendment")
    words = text(client.get(f"/api/v1/attachments/{amendment['id']}", headers=h["admin"]).content)
    assert amendment["amendment_number"] == 1 and "Amendment No. 1" in words and "300,000.00 EGP" in words and "Higher value" in words
    assert pdf(client, h["admin"], c["id"]).content == final


@pytest.mark.parametrize("step", ["draw", "store"])
def test_without_its_document_the_signature_is_not_recorded(client, contracts, monkeypatch, step):
    c = contracts["contract"]()

    def fail(*args, **kwargs):
        raise OSError("disk full")
    if step == "draw":
        monkeypatch.setattr("app.services.contract_service.protocol_pdf", fail)
    else:
        monkeypatch.setattr(AttachmentService, "_store", fail)
    with pytest.raises(OSError):
        contracts["sign"](c["id"])
    monkeypatch.undo()
    after = client.get(f"{URL}/{c['id']}", headers=contracts["h"]["admin"]).json()
    assert after["status"] == "draft" and after["signed_date"] is None
    assert contracts["sql"]("SELECT count(*) FROM attachments WHERE contract_id = :c", c=c["id"])[0][0] == 0


def test_a_broken_logo_never_stops_a_document():
    data = layout.render(lambda pages_: layout.Document(language="ar", title="تقرير", number="R-1", pages=pages_,
                                                        start=layout.Brand("مستشفى", b"not a picture")))
    assert len(pages(data)) == 1


def test_direction_follows_the_page_and_long_cells_are_cut():
    def build(total):
        doc = layout.Document(language="en", title="T", number="R-2", start=layout.Brand("H"), pages=total)
        doc.table(["A", "B"], [[i, "word " * 400] for i in range(24)], [10, 90])
        assert doc.direction_of("Exclusions: الكسر") == "ltr" and doc.direction_of("الكسر") == "rtl"
        return doc
    out = pages(layout.render(build))
    assert len(out) > 1 and all("…" in page and page.count("A B") for page in out)
