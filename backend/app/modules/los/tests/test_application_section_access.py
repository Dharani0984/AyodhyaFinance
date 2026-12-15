"""Returned Application Entry draft access rules."""

import unittest

from app.modules.los.services.application_section_access import can_resume_application_entry


class ReturnedApplicationEntryAccessTests(unittest.TestCase):
    def test_returned_borrower_draft_can_be_resumed_at_application(self):
        self.assertTrue(can_resume_application_entry("borrower", "Application", "In Progress"))

    def test_returned_employment_and_loan_drafts_can_be_resumed(self):
        for section in ("loan_details", "employment_income"):
            with self.subTest(section=section):
                self.assertTrue(can_resume_application_entry(section, "Application", "In Progress"))

    def test_does_not_allow_resume_from_preops_or_other_sections(self):
        self.assertFalse(can_resume_application_entry("borrower", "Pre-Ops", "In Progress"))
        self.assertFalse(can_resume_application_entry("bureau", "Application", "In Progress"))
        self.assertFalse(can_resume_application_entry("borrower", "Application", "Draft"))
