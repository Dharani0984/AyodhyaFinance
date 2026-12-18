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


def verify_source(content, expected_hash):
    if not content.startswith(b"%PDF-") or sha256(content).hexdigest() != expected_hash:
        raise ValueError("Reviewed PDF has changed or is unavailable")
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
    writer = PdfWriter()
    for source in PdfReader(BytesIO(content)).pages:
        page = writer.add_page(source)
        output = BytesIO()
        pdf = canvas.Canvas(output, pagesize=(float(page.mediabox.width), float(page.mediabox.height)))
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawString(25, 15, f"MOCK ESIGN - NOT LEGALLY SIGNED | {reference}")
        pdf.save()
        page.merge_page(PdfReader(BytesIO(output.getvalue())).pages[0])
    output = BytesIO()
    writer.write(output)
    return output.getvalue()
