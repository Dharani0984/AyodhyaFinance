"""Fill named AcroForm text and choice fields without signing or altering legal wording."""
import base64
from hashlib import sha256
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

MAX_PDF_BYTES = 3 * 1024 * 1024
# The supplied blank Kotak edition has two visibly misplaced radio groups.
# Consent, health declarations, witness and signature fields are never
# generated for this edition. They belong to the customer/signing process.
KOTAK_BLANK_SHA256 = "1adef68c128339e074d7982b5df8f5f0d5dadf894d1f55b1855e56366212fb1c"
KOTAK_MANUAL_FIELDS = {
    "undefined_4", "Gender_2", "Gender",
    "Do your bit for green world  switch to ecommunication Kindly", "Tick here",
    "information of the member and or Proposer including but not limited to the personal and or sensitive personal data or information",
    "Scribe  Vernacular languages", "Disability", "hereby declare that",
    "questions form the basis of the contract of Insurance between the Company and the Master PolicyHolder and that if any untrue",
    "Signature of the Scribe", "Witness  Policyholder Authorized Signatory",
}



class _FormWriter(PdfWriter):
    """pypdf's flattening resource name is normally based on the field name.

    A radio group or repeated widget may have different appearances even when
    its field name is identical. Allocate a separate XObject for each widget.
    """

    def _merge_content_stream_to_page(self, page, content):
        # Widget appearance streams may inherit the preceding page's white
        # fill colour. Start from a neutral graphics state for inserted ink.
        return super()._merge_content_stream_to_page(page, b"q\n0 g\n0 G\n" + content + b"\nQ")

    def _add_apstream_object(self, page, appearance_stream_obj, object_name, x_offset, y_offset):
        # Some insurer widgets render a bare ZapfDingbats check glyph.
        # A flattened PDF must show the check even on readers without that
        # font. Convert this specific glyph-only appearance to vector ink.
        data = appearance_stream_obj.get_data()
        if b"/ZaDb " in data and b"(4) Tj" in data and data.count(b"Tj") == 1:
            bbox = appearance_stream_obj.get("/BBox")
            if bbox and len(bbox) == 4 and float(bbox[0]) == float(bbox[1]) == 0:
                width, height = float(bbox[2]), float(bbox[3])
                if 0 < width <= 30 and 0 < height <= 30:
                    vector = DecodedStreamObject()
                    for key, value in appearance_stream_obj.items():
                        if key not in {"/Length", "/Filter", "/DecodeParms"}:
                            vector[key] = value
                    vector.set_data(
                        f"q 0 G {min(width, height)*.12:.3f} w 1 J 1 j "
                        f"{width*.20:.3f} {height*.47:.3f} m "
                        f"{width*.42:.3f} {height*.23:.3f} l "
                        f"{width*.80:.3f} {height*.77:.3f} l S Q".encode("ascii"))
                    appearance_stream_obj = vector
        resources = page["/Resources"].get_object().get("/XObject", {})
        index = len(resources)
        while f"/Fm_LOSWidget{index}" in resources:
            index += 1
        return super()._add_apstream_object(
            page, appearance_stream_obj, f"LOSWidget{index}", x_offset, y_offset)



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
        if any(field.get("/FT") not in {"/Tx", "/Btn", "/Sig"} or (field.get("/AA") or field.get("/A"))
               or (field.get("/FT") == "/Sig" and (field.get("/V") or field.get("/DV")))
               or (field.get("/FT") == "/Btn" and int(field.get("/Ff", 0)) & (1 << 16))
               for field in fields.values()):
            raise ValueError()
        for page in reader.pages:
            for ref in page.get("/Annots", []):
                annotation = ref.get_object()
                if annotation.get("/Subtype") != "/Widget" or annotation.get("/A") or annotation.get("/AA"):
                    raise ValueError()
    except Exception as exc:
        raise ValueError("Choose an unencrypted, static PDF with supported text, checkbox, radio and blank signature fields (no scripts, attachments or other interactive controls).") from exc
    if not fields or not isinstance(mapping, dict) or set(mapping) != set(fields):
        raise ValueError("Map every named PDF field to a saved data key; use null only for a field intentionally left blank.")
    if any(value is not None and (not isinstance(value, str) or not value.strip()) for value in mapping.values()):
        raise ValueError("Each PDF field must have a data key or null.")
    if any(mapping[name] is not None for name, field in fields.items() if field.get("/FT") == "/Sig"):
        raise ValueError("Signature fields must remain blank for the actual signer.")
    if sha256(payload).hexdigest() == KOTAK_BLANK_SHA256 and any(mapping.get(name) is not None for name in KOTAK_MANUAL_FIELDS):
        raise ValueError("This Kotak form requires manual completion of gender, consent and declaration fields; leave their mappings blank.")
    return reader, mapping


def render_form(template, values, lookup):
    reader, mapping = read_form(template)
    fields = reader.get_fields()
    # Export states come from the actual widget appearance dictionaries, not
    # guessed labels (some insurer fields have repeated widgets).
    button_states = {name: set() for name, field in fields.items() if field.get("/FT") == "/Btn"}
    for page in reader.pages:
        for ref in page.get("/Annots", []):
            widget = ref.get_object()
            name = reader._get_qualified_field_name(parent=widget.get("/Parent", widget).get_object())
            if name in button_states:
                normal = widget.get("/AP", {}).get("/N")
                if normal is not None:
                    button_states[name].update(str(state) for state in normal.get_object())
    filled = {}
    for name, key in mapping.items():
        kind = fields[name].get("/FT")
        if kind == "/Sig":
            continue
        value = lookup(values, key) if key else ""
        if key and (value is None or isinstance(value, (dict, list)) or not str(value).strip()):
            raise ValueError(f"Missing data for PDF field: {key}")
        if kind == "/Btn":
            # An unmapped choice is explicitly off. Mapped choices require an
            # exact export name from saved data, never an inferred yes/no.
            state = str(value) if key else "/Off"
            if state != "/Off" and state not in button_states[name]:
                raise ValueError(f"Invalid saved choice for PDF field: {key}")
            filled[name] = state
        else:
            filled[name] = str(value)
    writer = _FormWriter()
    writer.clone_document_from_reader(reader)
    writer.update_page_form_field_values(None, filled, auto_regenerate=False, flatten=True)
    writer.remove_annotations(subtypes="/Widget")
    for page in writer.pages:
        if "/Annots" in page and not page["/Annots"]:
            page.pop(NameObject("/Annots"), None)
    writer.root_object.pop(NameObject("/AcroForm"), None)
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()
