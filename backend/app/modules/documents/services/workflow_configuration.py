"""Authoritative generated-document policy for supported execution stages."""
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
        expected_stage = "POST_DISBURSAL" if rule["generation_stage"] == "POST_DISBURSAL" else "PRE_DISBURSAL"
        if row.get("stage") and row["stage"] != expected_stage:
            raise ValueError(f"Choose a template with the matching pre/post-disbursement document phase for {rule['name']}.")
        if not (row.get("condition_json") or {}).get("active", True):
            raise ValueError(f"Select an active template for {rule['name']}.")
        if is_pdf_form(row):
            read_form(row)
        elif not (row.get("html_body") or "").strip():
            raise ValueError(f"Import approved legal wording for {rule['name']}.")
        if row["doc_code"] in seen:
            raise ValueError("A document code can only be configured once per product, sub-product and language.")
        seen.add(row["doc_code"])


def validate_execution_shape(config, templates):
    """Reject drafts that would be approved but could not execute.

    Customer uploads are governed by the separate customer checklist, not
    generated template rules. Do not invent executable stages or legal content.
    """
    for rule in config["rules"]:
        if rule["generation_stage"] not in {"SANCTION", "POST_OPS", "POST_DISBURSAL"}:
            raise ValueError("Generated PDFs are supported in Sanction, Post-Ops and Post-Disbursement only. Use the customer document checklist and queries for other stages.")
        if rule["generation_stage"] != rule["verification_stage"]:
            raise ValueError(f"Verification must be in the generation stage for {rule['name']}.")
    if config["product_code"] != "PERSONAL_EMPLOYEE":
        return
    # Exercise each stage resolver with all conditional parties present, so a
    # checker cannot approve a configuration that fails once insurance or a
    # guarantor is present. No real case, rendering, mutation or vendor traffic.
    from app.modules.documents.services.sanction_policy import resolve_sanction_policy
    from app.modules.documents.services.postops_policy import resolve_postops_policy, resolve_post_disbursal_policy
    context = {"product_code": config["product_code"], "insurance_offered": True,
        "insurance_election": "OPT_IN", "insurance_joint_life": True,
        "co_borrower": {"full_name": "Validation only"}, "guarantor": {"full_name": "Validation only"}}
    resolve_sanction_policy(config, templates, context, config["language"])
    resolve_postops_policy(config, templates, context, config["language"])
    resolve_post_disbursal_policy(config, templates, context, config["language"])
