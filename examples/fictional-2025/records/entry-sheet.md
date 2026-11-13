# Paper-field entry sheet — synthetic fixture

Paper IDs are verified against the 2025 source bundle. Digital ZHprivateTax screen IDs and an actual entry remain unverified. No real taxpayer has confirmed this fixture.
Values marked ZH and DBST are identical for this synthetic case only; wealth-only lines are marked ZH. The two insurance caps were checked separately.


| Form | Paper ID | Sourced field | Jurisdiction | CHF | Schedule figure / ledger inputs |
| --- | --- | --- | --- | ---: | --- |
| 300 | 100 | income.employment.person1 (F300 p. 2) | ZH, DBST | 60000.00 | salary: SAL-NET |
| 300 | 150 | income.securities (F300 p. 2) | ZH, DBST | 200.00 | interest: CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 199 | income.total (F300 p. 2) | ZH, DBST | 60200.00 | income_total: SAL-NET, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 360 | 212 | professional.other_flat.person1 (F360 p. 1) | ZH, DBST | 2000.00 | professional_flat: SAL-NET |
| 360 | 220 | professional.total.person1 (F360 p. 1) | ZH, DBST | 2000.00 | professional_flat: SAL-NET |
| 300 | 220 | deduction.professional.person1 (F300 p. 3) | ZH, DBST | 2000.00 | professional_flat: SAL-NET |
| 365 | 601 | insurance.health (F365 p. 1) | ZH, DBST | 1200.00 | premium: HEALTH-PREMIUM |
| 365 | 604 | insurance.savings_interest (F365 p. 1) | ZH, DBST | 200.00 | interest: CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 365 | 605 | insurance.subsidy (F365 p. 1) | ZH, DBST | 0.00 | premium_reduction: PREMIUM-REDUCTION |
| 365 | 606 | insurance.eligible_total (F365 p. 1) | ZH, DBST | 1400.00 | eligible_insurance: HEALTH-PREMIUM, CHF-INTEREST, FOREIGN-CHF-INTEREST, PREMIUM-REDUCTION |
| 365 | 607 | insurance.subtotal (F365 p. 1) | ZH, DBST | 1400.00 | insurance_subtotal: HEALTH-PREMIUM, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 365 | 270 | insurance.deduction (F365 p. 1) | ZH, DBST | 1400.00 | insurance: HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 270 | deduction.insurance (F300 p. 3) | ZH, DBST | 1400.00 | insurance: HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 299 | deduction.total (F300 p. 3) | ZH, DBST | 3400.00 | deductions: SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 310 | income.net (F300 p. 3) | ZH, DBST | 56800.00 | net_income: SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 350 | income.after_special (F300 p. 3) | ZH, DBST | 56800.00 | net_income: SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 390 | income.taxable.total (F300 p. 3) | ZH, DBST | 56800.00 | taxable_income: SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 300 | 398 | income.taxable.zh_or_ch (F300 p. 3) | ZH, DBST | 56800.00 | taxable_income: SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 340 | 400 | securities.tax_value (F340 p. 3) | ZH | 10338.00 | wealth_total: CHF-JOINT, USD-BANK |
| 340 | 150 | securities.gross_income (F340 p. 3) | ZH, DBST | 200.00 | interest: CHF-INTEREST, FOREIGN-CHF-INTEREST |
| 340 | 540 | securities.withholding_claim (F340 p. 3) | ZH, DBST | 0.00 | investment_withholding: CHF-VST |
| 300 | 400 | wealth.securities (F300 p. 4) | ZH | 10338.00 | wealth_total: CHF-JOINT, USD-BANK |
| 300 | 460 | wealth.assets.total (F300 p. 4) | ZH | 10338.00 | wealth_total: CHF-JOINT, USD-BANK |
| 300 | 490 | wealth.taxable.total (F300 p. 4) | ZH | 10338.00 | wealth_total: CHF-JOINT, USD-BANK |
| 300 | 498 | wealth.taxable.zh (F300 p. 4) | ZH | 10338.00 | wealth_total: CHF-JOINT, USD-BANK |

The unselected effective-other-professional-expense field 213 is left blank;
the documented 600 expense is an alternative, not an additional deduction.
Insurance form 365 fields 612 and 616 use the sourced jurisdiction-specific
cap claims `insurance.other.covered.zh` and `insurance.other.covered.dbst`;
the fixture does not treat those source-rule values as taxpayer inputs. Other
inapplicable fields are not populated merely to manufacture coverage. This is
not proof of digital field mapping, entry, submission or taxpayer confirmation.
