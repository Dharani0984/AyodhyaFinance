"""Read-only preflight for the approved Personal/Employee Loan release.

This verifies installed source integrity and coverage, not legal approval, actual
case readiness, provider availability or rendering. No DB or provider access.
"""
import argparse
import sys
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=("EN", "TE"), default="EN")
    parser.add_argument("--root", type=Path, help="Optional folder containing EN/TE release directories.")
    parser.add_argument("--insurance", action="store_true", help="Also require the applicable Insurance format.")
    parser.add_argument("--guarantor", action="store_true", help="Also require the Deed of Guarantee.")
    args = parser.parse_args(argv)
    backend = Path(__file__).resolve().parents[1] / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from dotenv import load_dotenv

    load_dotenv(backend / ".env", override=False)
    from app.modules.documents.services.consolidated_sanction import (
        AGREEMENT_CODES,
        GUARANTEE_CODE,
        INSURANCE_CODE,
    )
    from app.modules.documents.services.fixed_sanction_formats import (
        load_release_formats,
    )

    required = list(AGREEMENT_CODES)
    if args.guarantor:
        required.append(GUARANTEE_CODE)
    if args.insurance:
        required.append(INSURANCE_CODE)
    print(f"Personal / Employee Loan | {args.language} | Source format preflight")
    try:
        rows = load_release_formats(args.language, args.root)
    except ValueError as exc:
        print(str(exc))
        return 2
    present = {row["doc_code"] for row in rows or []}
    for code in required:
        print(f"{code}: {'Installed and integrity checked' if code in present else 'Missing approved source'}")
    if not all(code in present for code in required):
        print("BLOCKED: Install the reviewed release assets; no master configuration is needed.")
        return 2
    print("Source checks passed. Actual case data, legal approval, stamping, signing and vendor checks remain required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
