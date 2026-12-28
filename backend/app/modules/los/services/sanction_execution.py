"""Execute exactly one reviewed language pair; simulated outputs never represent legal signatures."""
from hashlib import sha256
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from app.modules.los.services.post_sanction_rules import issued_sanction_documents, sanction_documents_reviewed


def execution_pair(state, language):
    if not sanction_documents_reviewed(state):
        raise ValueError("Review the issued PDFs before execution")
    if language not in {"English", "Telugu"}:
        raise ValueError("Select the customer document language")
    sanction = state.get("sanction") or {}
    if sanction.get("document_mode") in {"APPROVED_TEMPLATES", "EXTERNAL_APPROVED_PDFS", "CONFIGURED_TEMPLATES", "CONSOLIDATED_PACK"}:
        if language != sanction.get("document_language"):
            raise ValueError("Select the issued document language")
        return issued_sanction_documents(state)
    suffix = "TE" if language == "Telugu" else "EN"
    result = []
    for kind in ("SANCTION_ORDER", "KFS"):
        matches = [doc for doc in issued_sanction_documents(state)
                   if doc["category"] == kind and (
                       str(doc.get("template_code", "")).upper().endswith("_" + suffix)
                       or str(doc.get("file_name", "")).upper().endswith("-" + suffix + ".PDF"))]
        if len(matches) != 1:
            raise ValueError(f"Exactly one reviewed {language} {kind} is required")
        result.append(matches[0])
    return result


def verify_pdf_integrity(content, expected_hash):
    """Manual signing accepts readable form PDFs, but never altered originals."""
    if not content.startswith(b"%PDF-") or sha256(content).hexdigest() != expected_hash:
        raise ValueError("PDF bytes do not match the reviewed SHA-256")
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted or not reader.pages:
            raise ValueError("Encrypted or empty PDF")
        for page in reader.pages:
            # Resolve page streams to detect unreadable contents before review.
            stream = page.get_contents()
            if stream is not None:
                stream.get_data()
    except Exception:
        raise ValueError("PDF is unreadable, encrypted or empty") from None


def verify_signed_page_count(original, signed, *, stamp_required=False):
    """A physical signature may add a stamp certificate, but cannot remove pages.

    Page count and SHA-256 are structural checks; an officer still attests that
    the original terms, signatures and applicable stamp evidence match.
    """
    original_count = len(PdfReader(BytesIO(original)).pages)
    signed_count = len(PdfReader(BytesIO(signed)).pages)
    if signed_count < original_count or (not stamp_required and signed_count != original_count):
        raise ValueError("Signed PDF page count does not match the reviewed original. Upload every page.")
    return signed_count


def verify_source(content, expected_hash):
    verify_pdf_integrity(content, expected_hash)
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted or not reader.pages or any(
                not (field.get("/FT") == "/Sig" and field.get("/V")) and not (int(field.get("/Ff") or 0) & 1)
                for field in (reader.get_fields() or {}).values()):
            raise ValueError("Reviewed PDF is encrypted, empty or fillable")
    except Exception:
        raise ValueError("Reviewed PDF is not suitable for signing") from None


def mock_stamp_pdf(content, reference):
    """Add a conspicuously non-legal test stamp page before KFS."""
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(595, 842))
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawString(45, 780, "MOCK E-STAMP - TEST ONLY")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(45, 740, "No stamp duty purchased. Not a legal stamp certificate.")
    pdf.drawString(45, 710, f"Simulation reference: {reference}")
    pdf.save()
    writer = PdfWriter()
    writer.append(PdfReader(BytesIO(buffer.getvalue())))
    writer.append(PdfReader(BytesIO(content)))
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def mock_sign_pdf(content, reference):
    """Mark every page with an unmistakable simulation watermark."""
    return _mock_watermark(content, f"MOCK ESIGN - NOT LEGALLY SIGNED | {reference}")


def mock_payout_pdf(content):
    """Prevent simulated payout documents from being mistaken for actual disbursal."""
    return _mock_watermark(content, "MOCK PAYOUT - NOT A REAL DISBURSEMENT")


def _mock_watermark(content, message):
    writer = PdfWriter()
    for source in PdfReader(BytesIO(content)).pages:
        page = writer.add_page(source)
        output = BytesIO()
        pdf = canvas.Canvas(output, pagesize=(float(page.mediabox.width), float(page.mediabox.height)))
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawString(25, 15, message)
        pdf.save()
        page.merge_page(PdfReader(BytesIO(output.getvalue())).pages[0])
    output = BytesIO()
    writer.write(output)
    return output.getvalue()

def validate_manual_copies(pair, copies):
    """Require a different signed artifact for each current reviewed source."""
    expected = {str(doc["id"]): doc for doc in pair}
    if not expected or set(copies) != set(expected):
        raise ValueError("Upload a signed PDF for every reviewed document")
    hashes = set()
    ids = set()
    for key, source in expected.items():
        copy = copies[key]
        if (copy.get("source_document_id", source["id"]) != source["id"]
                or copy.get("source_sha256") != source["sha256"] or not copy.get("id")
                or not copy.get("sha256") or copy["sha256"] == source["sha256"]
                or copy["sha256"] in hashes or copy["id"] in ids):
            raise ValueError("Signed copies do not match the current reviewed documents")
        hashes.add(copy["sha256"])
        ids.add(copy["id"])
    return list(copies.values())
