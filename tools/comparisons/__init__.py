"""Deterministic deduction comparisons for the Zürich tax year of the pack (see docs/ACCEPTANCE.md, G9)."""
from ._core import CANNOT, ClaimBook, MissingClaim, NeedsInput, Option, Result, default_book
from .deductions import (check_childcare, check_donation_bounds, check_further_education, check_medical_threshold,
                         check_two_earner_deduction, compare_asset_management, compare_pillar_3a,
                         compare_property_maintenance)
from .professional import compare_commute, compare_home_office_days, compare_professional_expenses
from .triggers import REGISTRY, intake_question_ids, run_comparison, triggered_comparisons

__all__ = ["CANNOT", "ClaimBook", "MissingClaim", "NeedsInput", "Option", "Result", "default_book", "REGISTRY",
           "run_comparison", "triggered_comparisons", "intake_question_ids", "check_childcare", "check_donation_bounds",
           "check_further_education", "check_medical_threshold", "check_two_earner_deduction",
           "compare_asset_management", "compare_pillar_3a", "compare_property_maintenance", "compare_commute",
           "compare_home_office_days", "compare_professional_expenses"]
