"""Workflow state rules for resuming returned Application Entry drafts."""

APPLICATION_ENTRY_SECTIONS = frozenset({"borrower", "loan_details", "employment_income"})


def can_resume_application_entry(section_code: str, stage: str, status: str) -> bool:
    """Returned Application Entry forms can be saved while the case is In Progress."""
    return section_code in APPLICATION_ENTRY_SECTIONS and stage == "Application" and status == "In Progress"
