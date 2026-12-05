from datetime import date
from unittest import TestCase

from src.models.claim import Claim
from src.models.document import Document
from src.services.comparison_rules import compare_claims


class CompareNumericStrings(TestCase):
    def test_numeric_strings_with_units_are_compared(self):
        rows = [
            (
                Claim(
                    id=index, entity="фильтр", attribute="период замены", value=value, unit="месяцев",
                    conditions="при штатной эксплуатации",
                    quote=f"При штатной эксплуатации фильтр необходимо заменять каждые {value} месяцев.",
                ),
                Document(id=index),
            )
            for index, value in enumerate(("12", "18"), start=1)
        ]

        [finding] = compare_claims(rows, date(2026, 12, 5))

        self.assertEqual(finding.outcome, "conflict")
        self.assertEqual(finding.code, "different_numeric_values")
        self.assertEqual((finding.left_id, finding.right_id), (1, 2))
        for claim, _ in rows:
            claim.unit = None
        self.assertEqual(list(compare_claims(rows, date(2026, 12, 5))), [])
