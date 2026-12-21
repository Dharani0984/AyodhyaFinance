"""Independent document policy. Part B/C execution must consume approved revisions."""
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from app.modules.documents.services.pdf_form import is_pdf_form, read_form

STAGES = ("APPLICATION", "PRE_OPS", "CREDIT", "PRE_SANCTION", "SANCTION", "POST_OPS", "QC", "DISBURSAL", "POST_DISBURSAL")
Stage = Literal["APPLICATION", "PRE_OPS", "CREDIT", "PRE_SANCTION", "SANCTION", "POST_OPS", "QC", "DISBURSAL", "POST_DISBURSAL"]


class DocumentRule(BaseModel):
    template_id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=2, max_length=180)
    requirement: Literal["MANDATORY", "OPTIONAL", "CONDITIONAL"] = "MANDATORY"
    condition: Literal["ALWAYS", "INSURANCE_OPTED", "GUARANTOR_EXISTS"] = "ALWAYS"
    generation_stage: Stage
    verification_stage: Stage
    signing_method: Literal["NONE", "MANUAL", "DIGITAL", "BOTH"] = "NONE"
    estamp: bool = False
    signers: list[Literal["borrower", "co_borrower", "joint_life_co_borrower", "guarantor", "company"]] = Field(default_factory=list)
    per_guarantor: bool = False
    order: int = Field(ge=1, le=1000)

    @model_validator(mode="after")
    def coherent(self):
        if (self.requirement == "CONDITIONAL") != (self.condition != "ALWAYS"):
            raise ValueError("Conditional documents require a condition.")
        if (self.signing_method == "NONE") != (not self.signers):
            raise ValueError("Select signers for signing documents only.")
        if len(set(self.signers)) != len(self.signers):
            raise ValueError("Select each signer role once.")
        if self.estamp and self.signing_method == "NONE":
            raise ValueError("Stamping requires a signing document.")
        if self.per_guarantor and (self.condition != "GUARANTOR_EXISTS" or "guarantor" not in self.signers):
            raise ValueError("Per-guarantor documents require a guarantor condition and signer.")
        if STAGES.index(self.verification_stage) < STAGES.index(self.generation_stage):
            raise ValueError("Verification cannot precede generation.")
        if self.generation_stage == "POST_DISBURSAL" and self.signing_method != "NONE":
            raise ValueError("Post-disbursement documents are unsigned.")
        return self


class WorkflowConfigurationInput(BaseModel):
    product_code: str = Field(min_length=1, max_length=64)
    sub_product_code: str = Field(min_length=1, max_length=64)
    language: Literal["EN", "TE"]
    rules: list[DocumentRule] = Field(max_length=100)
    change_reason: str = Field(min_length=5, max_length=500)
    expected_version: int = Field(ge=0)


def personal_defaults():
    def rule(name, stage, order, **kw):
        return DocumentRule(name=name, generation_stage=stage, verification_stage=stage, order=order, **kw).model_dump()
    return [
        rule("Key Facts Statement (KFS)", "SANCTION", 10, signing_method="DIGITAL", signers=["borrower", "co_borrower"]),
        rule("Insurance form", "SANCTION", 20, requirement="CONDITIONAL", condition="INSURANCE_OPTED",
             signing_method="DIGITAL", signers=["borrower", "joint_life_co_borrower"]),
        rule("Consolidated loan document", "POST_OPS", 30, signing_method="BOTH", estamp=True,
             signers=["borrower", "co_borrower", "guarantor", "company"]),
        rule("Deed of Guarantee", "POST_OPS", 40, requirement="CONDITIONAL", condition="GUARANTOR_EXISTS",
             signing_method="BOTH", signers=["guarantor"], per_guarantor=True),
        rule("Welcome letter", "POST_DISBURSAL", 50),
        rule("Repayment schedule", "POST_DISBURSAL", 60),
    ]


def validate_rules(rules, templates, product, language):
    seen = set()
    for rule in rules:
        row = templates.get(rule["template_id"])
        if not row or row["approval_status"] != "APPROVED" or row["product_code"] not in ("*", product) or row["language"] != language:
            raise ValueError(f"Select an approved template in the chosen language for {rule['name']}.")
        if not (row.get("condition_json") or {}).get("active", True):
            raise ValueError(f"Select an active template for {rule['name']}.")
        if is_pdf_form(row):
            read_form(row)
        elif not (row.get("html_body") or "").strip():
            raise ValueError(f"Import approved legal wording for {rule['name']}.")
        if row["doc_code"] in seen:
            raise ValueError("A document code can only be configured once per product, sub-product and language.")
        seen.add(row["doc_code"])
