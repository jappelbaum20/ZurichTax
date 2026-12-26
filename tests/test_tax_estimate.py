"""Tax estimate tests. Fictional taxpayers only.

Federal expectations are rows of the official table Form. 58c-2025 (ESTV); between two rows
the tax rises linearly per full CHF 100 of income. Cantonal expectations are worked by hand
from the slices in RRB 2025-0833 (column in force 2024-2025) and the Staatssteuerfuss of 98%.
"""
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.comparisons import ClaimBook, MissingClaim  # noqa: E402
from tools.tax_estimate import NeedsInput, estimate_income_tax, estimate_wealth_tax  # noqa: E402

BOOK = ClaimBook.load(2025)


class FederalTests(unittest.TestCase):
    def fed(self, income, marital="single", **kw):
        return estimate_income_tax(taxable_income_cantonal=income, marital=marital, book=BOOK, **kw)["federal_tax"]

    def test_official_table_rows_single(self):
        for income, tax in ((82000, "1500.00"), (100000, "2688.00"), (110000, "3374.40"), (200000, "12913.60")):
            self.assertEqual(self.fed(income), D(tax), income)

    def test_tax_is_rounded_down_to_5_rappen(self):
        # first row 18'500 -> 25.41 in the table; claim tariff.dbst.tax_round_down = 0.05 gives 25.40
        self.assertEqual(self.fed(18500), D("25.40"))

    def test_official_table_rows_married(self):
        for income, tax in ((33000, "33.00"), (82000, "1045.00"), (100000, "1816.00"), (110000, "2330.00"), (200000, "11887.00")):
            self.assertEqual(self.fed(income, "married"), D(tax), income)

    def test_between_rows_is_linear_per_100_and_rounded_down(self):
        # single: 100'000 -> 2688.00 and 105'000 -> 3018.00 is 330.00 over 50 steps = 6.60 per CHF 100
        self.assertEqual(self.fed(102500), D("2853.00"))   # 2688.00 + 25 * 6.60
        self.assertEqual(self.fed(102599), D("2853.00"))   # income is rounded down to full CHF 100
        # married: 1816.00 -> 2066.00 over 50 steps = 5.00 per CHF 100
        self.assertEqual(self.fed(102500, "married"), D("1941.00"))

    def test_above_the_table_is_a_flat_rate(self):
        # claim tariff.dbst.rate_above_table = 11.5 percent; the last row 950'000 -> 109'250.00 is 11.5 percent too
        self.assertEqual(self.fed(1000000), D("115000.00"))
        self.assertEqual(self.fed(950000), D("109250.00"))

    def test_needy_person_credit_uses_family_tariff(self):
        self.assertEqual(self.fed(100000, "married", supported_federal=1), D("1553.00"))
        self.assertEqual(self.fed(100000, "single", supported_federal=1), D("2688.00"))
        with self.assertRaises(NeedsInput):
            self.fed(100000, "married", supported_federal=None)

    def test_child_credit_married_only(self):
        # 1816.00 - 2 * 263 (claim tariff.dbst.child_credit)
        self.assertEqual(self.fed(100000, "married", children_federal=2), D("1290.00"))
        self.assertEqual(self.fed(100000, "single", children_federal=2), D("2688.00"))

    def test_below_the_first_row_cannot_be_quantified(self):
        out = estimate_income_tax(taxable_income_cantonal=10000, marital="single", municipality="Zürich", book=BOOK)
        self.assertIsNone(out["federal_tax"])
        self.assertIn("cannot quantify yet", " ".join(out["blocked"]))
        self.assertIsNotNone(out["cantonal_municipal_tax"])


class CantonTests(unittest.TestCase):
    def est(self, income, **kw):
        kw.setdefault("municipality", "Zürich")
        return estimate_income_tax(taxable_income_cantonal=income, book=BOOK, **kw)

    def test_single_100000_zurich(self):
        out = self.est(100000)
        # slices (percent): 6900@0, 4900@2 = 98, 4800@3 = 144, 7900@4 = 316, 9600@5 = 480, 11000@6 = 660,
        # 12900@7 = 903, 17400@8 = 1392, remaining 24600@9 = 2214  -> 6207
        self.assertEqual(out["basic_tax_cantonal"], D("6207"))
        self.assertEqual(out["state_tax"], D("6082.86"))            # 6207 * 98 percent (tax.zh.state_multiplier)
        self.assertEqual(out["municipal_tax"], D("7386.33"))        # 6207 * 119 percent (Zürich 2025)
        self.assertEqual(out["cantonal_municipal_tax"], D("13469.19"))
        self.assertEqual(out["total_tax"], D("16157.19"))           # 13469.19 + 2688.00
        self.assertEqual(out["marginal_rate_cantonal_municipal"], D("0.1953"))   # 9 percent * (98 + 119) percent
        self.assertEqual(out["marginal_rate_federal"], D("0.066"))
        self.assertEqual(out["status"], "ok")

    def test_married_100000_uses_the_married_tariff(self):
        out = self.est(100000, marital="married")
        # 6300@2 = 126, 8000@3 = 240, 9700@4 = 388, 11100@5 = 555, 14300@6 = 858, 31800@7 = 2226,
        # remaining 4900@8 = 392 after the first 13900@0  -> 4785
        self.assertEqual(out["basic_tax_cantonal"], D("4785"))
        self.assertEqual(out["federal_tax"], D("1816.00"))

    def test_single_parent_uses_the_married_tariff(self):
        self.assertEqual(self.est(100000, marital="single_parent")["basic_tax_cantonal"], D("4785"))

    def test_church_tax_is_the_difference_to_the_rate_with_church(self):
        out = self.est(100000, church="reformed")
        self.assertEqual(out["church_tax"], D("620.70"))            # 6207 * (129 - 119) percent
        self.assertEqual(out["cantonal_municipal_tax"], D("14089.89"))
        self.assertEqual(self.est(100000)["church_tax"], D("0"))

    def test_municipality_with_several_areas_needs_the_area(self):
        out = self.est(100000, municipality="Uster")
        self.assertIsNone(out["cantonal_municipal_tax"])
        self.assertIn("area", " ".join(out["blocked"]))
        self.assertEqual(self.est(100000, municipality="Uster", area=2)["municipal_tax"], D("6827.70"))   # 6207 * 110 percent

    def test_unknown_or_missing_municipality_is_not_guessed(self):
        for name in ("Atlantis", None):
            out = self.est(100000, municipality=name)
            self.assertIsNone(out["cantonal_municipal_tax"])
            self.assertEqual(out["status"], "partial")
            self.assertIsNotNone(out["federal_tax"])

    def test_missing_year_pack_cannot_quantify(self):
        with self.assertRaises(MissingClaim):
            estimate_income_tax(taxable_income_cantonal=100000, municipality="Zürich", book=ClaimBook.load(2030))


class WealthTests(unittest.TestCase):
    def test_single_one_million(self):
        out = estimate_wealth_tax(taxable_wealth=1000000, marital="single", book=BOOK)
        # 80000@0, 238000@0.5 permille = 119, 399000@1 = 399, remaining 283000@1.5 = 424.50 -> 942.50
        self.assertEqual(out["basic_tax_cantonal"], D("942.50"))
        self.assertEqual(out["state_tax"], D("923.65"))             # * 98 percent
        self.assertIsNone(out["municipal_and_church_wealth_tax"])
        self.assertIn("cannot quantify yet", out["blocked"][0])

    def test_married_one_million(self):
        out = estimate_wealth_tax(taxable_wealth=1000000, marital="married", book=BOOK)
        # 159000@0, 239000@0.5 = 119.50, 397000@1 = 397, remaining 205000@1.5 = 307.50 -> 824.00
        self.assertEqual(out["basic_tax_cantonal"], D("824.00"))
        self.assertEqual(out["state_tax"], D("807.52"))


if __name__ == "__main__":
    unittest.main()
