import base64
import json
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


@pytest.fixture
def uat_env(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT", "UAT")
    monkeypatch.setenv("SIGNDESK_UAT_MODE", "SIGNDESK")
    for service, url in sd.UAT_URLS.items():
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_APPLICATION_ID", service+"-id")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REST_API_KEY", service+"-key")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REQUEST_URL", url)
    # Synthetic test data only, not Ayodhya's vendor article codes or real coordinates.
    values = {
        "COMPANY_JSON": {"name": "Test Company", "address": {
            "street_address": "Test Street", "city": "Test City", "state": "TS"}},
        "KFS_CATEGORIES_JSON": {"TS": {"PERSONAL_EMPLOYEE": 987654}, "AP": {"OTHER": 987655}},
        "SIGNATURE_POSITIONS_JSON": {key: {"x1": 10, "y1": 20, "x2": 30, "y2": 40}
                                     for key in ("SANCTION_ORDER", "KFS")},
    }
    for key, value in values.items():
        monkeypatch.setenv("SIGNDESK_UAT_"+key, json.dumps(value))
    return values


def test_local_app_can_select_uat_without_production_fallback(monkeypatch, uat_env):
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


def test_http_uses_service_specific_headers_and_documented_url(monkeypatch, uat_env):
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


def test_missing_three_json_configs_block_start_without_leaking_values(monkeypatch, uat_env):
    for name in sd.UAT_JSON_FIELDS:
        monkeypatch.delenv("SIGNDESK_UAT_" + name)
    result = sd.signdesk_configuration("PERSONAL_EMPLOYEE")
    assert result["credentials_configured"] and result["endpoints_configured"]
    assert not result["start_ready"]
    assert {row["name"] for row in result["configuration_checks"] if row["status"] == "MISSING"} == {
        "SIGNDESK_UAT_" + key for key in sd.UAT_JSON_FIELDS}
    assert "ESIGN-key" not in str(result) and "Test Street" not in str(result)
    with pytest.raises(ValueError, match="not configured"):
        sd._post("ESTAMP", {})


@pytest.mark.parametrize("field,value", [
    ("COMPANY_JSON", '"private-invalid-value"'),
    ("COMPANY_JSON", '{"name":"Test","address":[]}'),
    ("COMPANY_JSON", '{"name":"Test","address":{"street_address":"Street","city":"City","state":"Telangana"}}'),
    ("KFS_CATEGORIES_JSON", '{"TS":{"PERSONAL_EMPLOYEE":true}}'),
    ("KFS_CATEGORIES_JSON", '{"TS":{"PERSONAL_EMPLOYEE":"12"}}'),
    ("KFS_CATEGORIES_JSON", '{"TS":{"PERSONAL_EMPLOYEE":0}}'),
    ("KFS_CATEGORIES_JSON", '{"TS":{"PERSONAL_EMPLOYEE":1},"TS":{"PERSONAL_EMPLOYEE":2}}'),
    ("KFS_CATEGORIES_JSON", '{"ZZ":{"PERSONAL_EMPLOYEE":1}}'),
    ("SIGNATURE_POSITIONS_JSON", '{}'),
    ("SIGNATURE_POSITIONS_JSON", '{"SANCTION_ORDER":{"x1":0,"y1":0,"x2":NaN,"y2":1},"KFS":{"x1":0,"y1":0,"x2":1,"y2":1}}'),
    ("SIGNATURE_POSITIONS_JSON", '{"SANCTION_ORDER":{"x1":2,"y1":0,"x2":1,"y2":1},"KFS":{"x1":0,"y1":0,"x2":1,"y2":1}}'),
])
def test_invalid_json_configuration_is_reported_safely(monkeypatch, uat_env, field, value):
    monkeypatch.setenv("SIGNDESK_UAT_"+field, value)
    status = sd.signdesk_configuration("PERSONAL_EMPLOYEE")
    assert not status["start_ready"]
    assert any(row["name"] == "SIGNDESK_UAT_"+field and row["status"] == "INVALID"
               for row in status["configuration_checks"])
    assert "private-invalid-value" not in str(status)


def test_exact_url_mismatch_and_missing_credential_are_distinguished(monkeypatch, uat_env):
    monkeypatch.setenv("SIGNDESK_UAT_ESIGN_REQUEST_URL", "https://unapproved.example/secret")
    monkeypatch.delenv("SIGNDESK_UAT_ESTAMP_REST_API_KEY")
    status = sd.signdesk_configuration()
    checks = {row["name"]: row["status"] for row in status["configuration_checks"]}
    assert checks["SIGNDESK_UAT_ESIGN_REQUEST_URL"] == "INVALID"
    assert checks["SIGNDESK_UAT_ESTAMP_REST_API_KEY"] == "MISSING"
    assert not status["start_ready"]
    assert "unapproved.example" not in str(status)


def test_state_mapping_is_scoped_to_the_current_product(uat_env):
    status = sd.signdesk_configuration("PERSONAL_EMPLOYEE")
    assert status["start_ready"] and status["configured_execution_states"] == ["TS"]
    assert "987654" not in str(status)
    company, category, positions = sd.signdesk_uat_inputs("PERSONAL_EMPLOYEE", "TS")
    assert company == uat_env["COMPANY_JSON"]
    assert category == uat_env["KFS_CATEGORIES_JSON"]["TS"]["PERSONAL_EMPLOYEE"]
    assert positions == uat_env["SIGNATURE_POSITIONS_JSON"]
    with pytest.raises(ValueError, match="No approved KFS"):
        sd.signdesk_uat_inputs("PERSONAL_EMPLOYEE", "AP")
    assert not sd.signdesk_configuration("UNMAPPED")["start_ready"]


def test_production_cannot_use_uat_or_production_transport(monkeypatch, uat_env):
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert sd.signdesk_configuration()["environment"] == "UNKNOWN"
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT", "PRODUCTION")
    monkeypatch.setenv("SIGNDESK_PRODUCTION_MODE", "SIGNDESK")
    assert not sd.signdesk_configuration()["start_ready"]
    with pytest.raises(ValueError, match="not configured"):
        sd._post("ESIGN", {})


def test_cli_reports_overrides_without_values(tmp_path, monkeypatch, capsys, uat_env):
    import sys
    from scripts import check_signdesk_config as cli

    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / ".env").write_text("SIGNDESK_UAT_ESIGN_REST_API_KEY=file-only-secret\n"
                                  "SIGNDESK_UAT_ESIGN_REQUEST_URL=https://unapproved.example/secret\n")
    monkeypatch.setattr(cli, "__file__", str(tmp_path / "scripts" / "check_signdesk_config.py"))
    monkeypatch.setattr(sys, "argv", ["check_signdesk_config", "--product", "PERSONAL_EMPLOYEE"])
    # The actual process takes precedence over a conflicting .env value.
    assert cli.main() == 0
    raw = capsys.readouterr().out
    result = json.loads(raw)
    assert set(result["process_overrides"]) == {
        "SIGNDESK_UAT_ESIGN_REST_API_KEY", "SIGNDESK_UAT_ESIGN_REQUEST_URL"}
    assert result["configuration"]["start_ready"]
    assert not any(secret in raw for secret in ("file-only-secret", "unapproved.example", "ESIGN-key", "Test Street", "987654"))


def test_approved_manifest_multi_signer_links_and_document_ids(monkeypatch, pdf):
    manifest = [{"id":1,"doc_code":"MITC","category":"SANCTION_TEMPLATE",
                 "signer_roles":["borrower","co_borrower","guarantor"]}]
    people = [{"role":role,"name":role,"email":f"{role}@example.com","mobile":"9876543210"}
              for role in manifest[0]["signer_roles"]]
    positions = {"MITC": {role:{"x1":10,"y1":20+50*i,"x2":30,"y2":40+50*i}
                          for i,role in enumerate(manifest[0]["signer_roles"])}}
    payload = sd.mapped_sign_payload("REF",{"DOC-1":pdf},manifest,people,positions)
    assert len(payload["documents"]) == 1 and len(payload["signers_info"]) == 3
    rows = [{"signer_ref_id":s["signer_ref_id"],"reference_doc_id":"DOC-1","signer_id":str(i+1),
             "document_id":"doc1","invitation_link":f"https://example.com/invite/{i}"}
             for i,s in enumerate(payload["signers_info"])]
    monkeypatch.setattr(sd,"_post",lambda *args:{"status":"success","reference_id":"REF","docket_id":"D1","signer_info":rows})
    result = sd.signdesk_sign(payload)
    assert result["status"] == "SIGNING_PENDING" and len(result["signers"]) == 3
    assert result["signers"][0]["invitation_link"].startswith("https://")
    rows[0]["invitation_link"] = "javascript:alert(1)"
    assert "invitation_link" not in sd.signdesk_sign(payload)["signers"][0]
    positions["MITC"]["guarantor"] = positions["MITC"]["borrower"]
    with pytest.raises(ValueError, match="coordinates"):
        sd.mapped_sign_payload("REF",{"DOC-1":pdf},manifest,people,positions)


def test_sign_only_readiness_does_not_require_unused_stamp_inputs(monkeypatch, uat_env):
    for field in ("COMPANY_JSON", "KFS_CATEGORIES_JSON", "ESTAMP_APPLICATION_ID", "ESTAMP_REST_API_KEY", "ESTAMP_REQUEST_URL"):
        monkeypatch.delenv("SIGNDESK_UAT_" + field)
    assert not sd.signdesk_configuration("PERSONAL_EMPLOYEE")["start_ready"]
    signing = sd.signdesk_configuration("PERSONAL_EMPLOYEE", require_stamp=False)
    assert signing["start_ready"] and not signing["requires_stamp"]
    assert all("ESTAMP" not in check["name"] and "KFS_CATEGORIES" not in check["name"] for check in signing["configuration_checks"])
    assert sd.signdesk_uat_inputs("PERSONAL_EMPLOYEE", None, require_stamp=False)[:2] == (None,None)
    with pytest.raises(ValueError):
        sd.signdesk_uat_inputs("PERSONAL_EMPLOYEE", "TS")
    monkeypatch.delenv("SIGNDESK_UAT_SIGNATURE_POSITIONS_JSON")
    assert not sd.signdesk_configuration("PERSONAL_EMPLOYEE", require_stamp=False)["start_ready"]
