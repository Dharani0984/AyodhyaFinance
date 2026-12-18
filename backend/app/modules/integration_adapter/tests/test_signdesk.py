import base64
from decimal import Decimal
from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas
from app.modules.integration_adapter.services import signdesk as sd


@pytest.fixture
def pdf():
    out = BytesIO()
    canvas = Canvas(out)
    canvas.drawString(20, 600, "Sample")
    canvas.save()
    return out.getvalue()


def test_local_app_can_select_uat_without_production_fallback(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT", "UAT")
    monkeypatch.setenv("SIGNDESK_UAT_MODE", "SIGNDESK")
    for service, url in sd.UAT_URLS.items():
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_APPLICATION_ID", service+"-id")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REST_API_KEY", service+"-key")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REQUEST_URL", url)
    assert sd.signdesk_configuration()["start_ready"]
    assert not sd.signdesk_configuration()["ready"]
    assert sd._credentials("UAT", "ESTAMP") != sd._credentials("UAT", "ESIGN")
    assert "-key" not in str(sd.signdesk_configuration())
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert not sd.signdesk_configuration()["start_ready"]


def test_stamp_pending_and_pdf_validation(monkeypatch, pdf):
    data = sd.stamp_payload("REF", pdf, {"full_name":"Test Customer"}, "TS", 100, 6, 10000,
                            {"name":"Test Company", "address":{"street_address":"Test", "city":"Test", "state":"TS"}})
    assert base64.b64decode(data["content"]) == pdf
    monkeypatch.setattr(sd, "_post", lambda service, body: {"status":"success","reference_id":"REF","error_code":"ds-144"})
    assert sd.signdesk_stamp(data)["status"] == "STAMP_PENDING"
    monkeypatch.setattr(sd, "_post", lambda service, body: {"status":"success","reference_id":"REF","transaction_id":"T1",
                        "stamp_paper_number":["S1"],"content":base64.b64encode(pdf).decode()})
    assert sd.signdesk_stamp(data)["pdf"] == pdf
    monkeypatch.setattr(sd, "_post", lambda service, body: {"status":"success","reference_id":"OTHER"})
    with pytest.raises(RuntimeError, match="reference mismatch"):
        sd.signdesk_stamp(data)


def test_sign_request_two_distinct_pdfs_and_no_false_success(monkeypatch, pdf):
    docs = {"SANCTION_ORDER": pdf, "KFS":pdf}
    coords = {key:{"x1":100,"y1":100,"x2":200,"y2":150} for key in docs}
    request = sd.sign_payload("REF", docs, {"full_name":"Test Customer","email":"test@example.com","mobile":"9876543210"}, coords)
    assert len(request["documents"]) == len(request["signers_info"]) == 2
    rows = [{"signer_ref_id":s["signer_ref_id"],"reference_doc_id":s["document_to_be_signed"],
             "signer_id":"signer"+str(i),"document_id":"doc"+str(i)} for i,s in enumerate(request["signers_info"])]
    monkeypatch.setattr(sd, "_post", lambda service, body: {"status":"success","reference_id":"REF","docket_id":"D1","signer_info":rows})
    assert sd.signdesk_sign(request)["status"] == "SIGNING_PENDING"
    original_id = rows[1]["document_id"]
    rows[1]["document_id"] = rows[0]["document_id"]
    with pytest.raises(RuntimeError, match="identifiers missing"):
        sd.signdesk_sign(request)
    rows[1]["document_id"] = original_id
    rows.pop()
    with pytest.raises(RuntimeError, match="both documents"):
        sd.signdesk_sign(request)


def test_http_uses_service_specific_headers_and_documented_url(monkeypatch):
    import json
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT", "UAT")
    monkeypatch.setenv("SIGNDESK_UAT_MODE", "SIGNDESK")
    for service, url in sd.UAT_URLS.items():
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_APPLICATION_ID", service+"-id")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REST_API_KEY", service+"-key")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REQUEST_URL", url)
    calls = []
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self, size):
            return b'{"status":"success"}'
    class Opener:
        def open(self, req, timeout):
            calls.append((req.full_url, dict((k.lower(), v) for k,v in req.header_items()), json.loads(req.data), timeout))
            return Response()
    monkeypatch.setattr(sd, "build_opener", lambda *args: Opener())
    for service in sd.UAT_URLS:
        assert sd._post(service, {"reference_id":"REF"}) == {"status":"success"}
    for service, call in zip(sd.UAT_URLS, calls):
        assert call[0] == sd.UAT_URLS[service]
        assert call[1]["x-parse-application-id"] == service+"-id"
        assert call[1]["x-parse-rest-api-key"] == service+"-key"
        assert call[2] == {"reference_id":"REF"}


@pytest.mark.parametrize("amount,expected", [(100,100), ("100.01",101)])
def test_stamp_amount_encoded_as_documented_integer(pdf, amount, expected):
    data = sd.stamp_payload("REF", pdf, {"full_name":"Test Customer"}, "TS",
                            Decimal(str(amount)), 6, 10000,
                            {"name":"Test Company", "address":{"street_address":"Test","city":"Test","state":"TS"}})
    assert data["stamp_amount"] == expected
    assert type(data["stamp_amount"]) is int


@pytest.mark.parametrize("state,amount", [("ZZ",100), ("TS",0), ("TS",10_000_000_000)])
def test_invalid_stamp_inputs_rejected_locally(pdf, state, amount):
    with pytest.raises(ValueError):
        sd.stamp_payload("REF", pdf, {"full_name":"Test Customer"}, state, amount, 6, 10000,
                        {"name":"Test Company","address":{"street_address":"Test","city":"Test","state":"TS"}})


def test_invalid_and_encrypted_pdfs_rejected(pdf):
    from pypdf import PdfReader, PdfWriter
    encrypted = BytesIO()
    writer = PdfWriter()
    writer.append(PdfReader(BytesIO(pdf)))
    writer.encrypt("secret")
    writer.write(encrypted)
    for content in (b"%PDF-1.4\ncorrupt", encrypted.getvalue()):
        with pytest.raises(ValueError, match="PDF must be readable"):
            sd._pdf(content)
