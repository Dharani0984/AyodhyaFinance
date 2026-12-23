from hashlib import sha256
from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.modules.integration_adapter.public import signdesk_configuration
from app.modules.los.services.sanction_execution import (
    execution_pair, mock_stamp_pdf, mock_sign_pdf, verify_source,
)


def state():
    docs = [{"id": i, "category": kind, "template_code": f"{kind}_{lang}", "sha256": str(i)}
            for i, (kind, lang) in enumerate(
                [(kind, lang) for kind in ("SANCTION_ORDER", "KFS") for lang in ("EN", "TE")], 1)]
    return {"documents": docs, "sanction": {"approved_at": "2026-12-18", "document_ids": [1, 2, 3, 4],
            "document_review": {"reviewed_by": 9, "documents": {str(d["id"]): d["sha256"] for d in docs}}}}


@pytest.mark.parametrize("language,ids", [("English", [1, 3]), ("Telugu", [2, 4])])
def test_execution_uses_exactly_one_reviewed_language_pair(language, ids):
    assert [d["id"] for d in execution_pair(state(), language)] == ids


def test_tampered_review_or_duplicate_language_is_blocked():
    value = state()
    value["documents"][0]["sha256"] = "changed"
    with pytest.raises(ValueError, match="Review"):
        execution_pair(value, "English")
    value = state()
    value["documents"][1]["template_code"] = "SANCTION_ORDER_EN"
    with pytest.raises(ValueError, match="Exactly one"):
        execution_pair(value, "English")


def test_mock_kfs_stamp_and_both_signatures_preserve_original_pdf():
    output = BytesIO()
    pdf = canvas.Canvas(output)
    pdf.drawString(50, 700, "Original approved terms")
    pdf.save()
    original = output.getvalue()
    digest = sha256(original).hexdigest()
    verify_source(original, digest)
    with pytest.raises(ValueError):
        verify_source(original, "bad hash")
    stamped = mock_stamp_pdf(original, "test-stamp")
    kfs = PdfReader(BytesIO(mock_sign_pdf(stamped, "test-kfs")))
    order = PdfReader(BytesIO(mock_sign_pdf(original, "test-order")))
    assert len(kfs.pages) == 2 and len(order.pages) == 1
    assert "MOCK E-STAMP - TEST ONLY" in kfs.pages[0].extract_text()
    for page in [*kfs.pages, *order.pages]:
        assert "MOCK ESIGN - NOT LEGALLY SIGNED" in page.extract_text()
    assert "Original approved terms" in kfs.pages[1].extract_text()
    assert "Original approved terms" in order.pages[0].extract_text()
    assert sha256(original).hexdigest() == digest


def test_environment_isolation_and_production_guard(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("SIGNDESK_LOCAL_MODE", "MOCK")
    monkeypatch.setenv("SIGNDESK_UAT_MODE", "SIGNDESK")
    for service in ("ESIGN", "ESTAMP"):
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_APPLICATION_ID", "test-app-id")
        monkeypatch.setenv(f"SIGNDESK_UAT_{service}_REST_API_KEY", "test-secret")
    assert signdesk_configuration()["ready"]
    assert not signdesk_configuration()["credentials_configured"]
    monkeypatch.setenv("ENVIRONMENT", "UAT")
    status = signdesk_configuration()
    assert not status["ready"] and status["credentials_configured"]
    assert "test-secret" not in str(status) and "test-app-id" not in str(status)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SIGNDESK_PRODUCTION_MODE", "MOCK")
    assert not signdesk_configuration()["ready"]
    monkeypatch.setenv("ENVIRONMENT", "unexpected")
    assert not signdesk_configuration()["ready"]


def test_manual_form_pdf_integrity_distinct_from_digital_suitability():
    from io import BytesIO
    from hashlib import sha256
    from reportlab.pdfgen.canvas import Canvas
    from app.modules.los.services.sanction_execution import verify_pdf_integrity
    buffer = BytesIO()
    canvas = Canvas(buffer)
    canvas.acroForm.textfield(name="signature_note", x=50, y=50, width=120, height=20)
    canvas.showPage()
    canvas.save()
    content = buffer.getvalue()
    digest = sha256(content).hexdigest()
    verify_pdf_integrity(content, digest)
    with pytest.raises(ValueError):
        verify_source(content, digest)
    with pytest.raises(ValueError):
        verify_pdf_integrity(content + b"changed", digest)


def test_private_storage_is_stable_across_legacy_launch_directories(monkeypatch, tmp_path):
    from app.modules.los.services import document_storage as storage
    backend = tmp_path / "repo" / "backend"
    backend.mkdir(parents=True)
    monkeypatch.setattr(storage, "BACKEND_ROOT", backend)
    monkeypatch.delenv("LOS_PRIVATE_DOCUMENT_ROOT", raising=False)
    monkeypatch.delenv("LOS_S3_BUCKET", raising=False)
    monkeypatch.chdir(backend.parent)
    legacy = backend.parent / "private-documents" / "application" / "old.pdf"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"legacy bytes")
    new = storage.put_private_object("application/new.pdf", b"new bytes", "application/pdf")
    monkeypatch.chdir(backend)
    assert storage.get_private_object(str(legacy))[0] == b"legacy bytes"
    assert storage.get_private_object(new)[0] == b"new bytes"
    unscoped = tmp_path / "unscoped.pdf"
    unscoped.write_bytes(b"not a document object")
    with pytest.raises(FileNotFoundError):
        storage.get_private_object(str(unscoped))
    monkeypatch.setenv("LOS_PRIVATE_DOCUMENT_ROOT", str(tmp_path / "configured"))
    with pytest.raises(FileNotFoundError):
        storage.get_private_object(str(legacy))

@pytest.mark.parametrize("source_count,signed_count,stamp,allowed", [
    (2, 1, False, False), (2, 1, True, False), (2, 2, False, True),
    (2, 3, False, False), (2, 3, True, True)])
def test_signed_page_count(source_count, signed_count, stamp, allowed):
    from app.modules.los.services.sanction_execution import verify_signed_page_count
    def document(count):
        output = BytesIO()
        pdf = canvas.Canvas(output)
        for i in range(count):
            pdf.drawString(50, 700, f"Page {i + 1}")
            pdf.showPage()
        pdf.save()
        return output.getvalue()
    original, signed = document(source_count), document(signed_count)
    if allowed:
        assert verify_signed_page_count(original, signed, stamp_required=stamp) == signed_count
    else:
        with pytest.raises(ValueError, match="page count"):
            verify_signed_page_count(original, signed, stamp_required=stamp)
