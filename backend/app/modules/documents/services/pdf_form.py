"""Fill only named AcroForm text fields in an approved, immutable template."""
import base64
from io import BytesIO
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

MAX_PDF_BYTES = 3 * 1024 * 1024


def is_pdf_form(template):
    return (template.get("condition_json") or {}).get("template_format") == "PDF_FORM"


def read_form(template):
    config = template.get("condition_json") or {}
    mapping = config.get("pdf_field_map")
    encoded = config.get("pdf_base64")
    if not isinstance(encoded, str) or len(encoded) > MAX_PDF_BYTES * 4 // 3 + 4:
        raise ValueError("Choose a fillable PDF no larger than 3 MB.")
    try:
        payload = base64.b64decode(encoded, validate=True)
        if not payload.startswith(b"%PDF-") or len(payload) > MAX_PDF_BYTES:
            raise ValueError()
        reader = PdfReader(BytesIO(payload), strict=True)
        if reader.is_encrypted or reader.root_object.get("/OpenAction") or reader.root_object.get("/AA") or reader.root_object.get("/Names"):
            raise ValueError()
        fields = reader.get_fields() or {}
        form = reader.root_object.get("/AcroForm")
        if not form or form.get_object().get("/XFA"):
            raise ValueError()
        if any(field.get("/FT") != "/Tx" or field.get("/AA") for field in fields.values()):
            raise ValueError()
        for page in reader.pages:
            for ref in page.get("/Annots", []):
                annotation = ref.get_object()
                if annotation.get("/Subtype") != "/Widget" or annotation.get("/A") or annotation.get("/AA"):
                    raise ValueError()
    except Exception as exc:
        raise ValueError("Choose an unencrypted, static PDF with fillable text fields only (no scripts, attachments or other interactive controls).") from exc
    if not fields or not isinstance(mapping, dict) or set(mapping) != set(fields):
        raise ValueError("Map every named PDF text field to a saved data key; use null only for a field intentionally left blank.")
    if any(value is not None and (not isinstance(value, str) or not value.strip()) for value in mapping.values()):
        raise ValueError("Each PDF field must have a data key or null.")
    return reader, mapping


def render_form(template, values, lookup):
    reader, mapping = read_form(template)
    filled = {}
    for name, key in mapping.items():
        value = lookup(values, key) if key else ""
        if key and (value is None or isinstance(value, (dict, list)) or not str(value).strip()):
            raise ValueError(f"Missing data for PDF field: {key}")
        filled[name] = str(value)
    writer = PdfWriter()
    writer.append(reader)
    writer.update_page_form_field_values(None, filled, auto_regenerate=False, flatten=True)
    writer.remove_annotations(subtypes="/Widget")
    writer.root_object.pop(NameObject("/AcroForm"), None)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()
