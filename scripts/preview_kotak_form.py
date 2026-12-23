"""Generate a local, unsigned TEST preview of the supplied blank insurer form.

Never imports or approves a template, creates a case, or contacts an insurer.
"""
import argparse
import base64
import json
from hashlib import sha256
from pathlib import Path

from app.modules.documents.services.document_service import merge_html_templates
from app.modules.documents.services.pdf_form import KOTAK_BLANK_SHA256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload = args.source.read_bytes()
    if sha256(payload).hexdigest() != KOTAK_BLANK_SHA256:
        parser.error("Choose the exact blank Kotak PDF reviewed for this mapping.")
    if args.output.resolve() == args.source.resolve() or args.output.exists():
        parser.error("Choose a new output file; existing files are never overwritten.")
    mapping_file = Path(__file__).resolve().parents[1] / "docs/document-mappings/kotak-membership-review.json"
    mapping = json.loads(mapping_file.read_text(encoding="utf-8"))
    # Artificial values for render verification only, not real policy data.
    mapping["Kotak Group Assure UIN107N051V05"] = "test.plan_choice"
    template = {"doc_code": "KOTAK/MEMBERSHIP", "title": "Insurance", "condition_json": {
        "template_format": "PDF_FORM", "pdf_base64": base64.b64encode(payload).decode("ascii"),
        "pdf_field_map": mapping}}
    values = {"application": {"loan_account_number": "AF2600001", "customer_number": "TEST0001"},
              "borrower": {"full_name": "SAMPLE PERSON", "mobile": "9000000000"},
              "insurance": {"sum_assured": "200000", "premium_total": "1234"},
              "nominee": {"name": "SAMPLE NOMINEE", "mobile": "9000000001",
                          "address": "Sample Address", "relationship": "Spouse"},
              "test": {"plan_choice": "/On"}}
    result = merge_html_templates([template], values)
    with args.output.open("xb") as destination:
        destination.write(result["pdf"])
    print(f"TEST preview only: {result['page_count']} pages, SHA256 {result['sha256']}")


if __name__ == "__main__":
    main()
