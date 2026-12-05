import json
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from src.llm.claims import ClaimExtractor, source_quote
from src.llm.comparison import ModelComparator
from src.models.claim import Claim
from src.models.document import Document


class ModelExtraction(TestCase):
    def test_saves_verbatim_quote_and_omits_invented_quote(self):
        claim = {"entity": "approved AMP", "attribute": "revision deadline", "value": 12, "unit": "months",
                 "modality": None, "conditions": None}
        with patch("src.llm.claims.ChatCompletions") as client:
            client.return_value.model_ref = "test-model"
            client.return_value.complete_json.return_value = json.dumps({
                "claims": [dict(claim, quote="within 12 months"), dict(claim, quote="within 18 months")],
            })
            extractor = ClaimExtractor()
            [result] = extractor.extract("Revise within 12\nmonths after the effective date.")
        self.assertEqual(result.quote, "within 12\nmonths")
        self.assertEqual(extractor.model_ref, "test-model")

    def test_ambiguous_whitespace_match(self):
        self.assertIsNone(source_quote("12 months", "12\nmonths and 12\tmonths"))


class ModelComparison(TestCase):
    def setUp(self):
        self.rows = [
            (Claim(id=11, entity="AMP", attribute="revision deadline", value=12, unit="months",
                   quote="Revise the AMP within 12 months."), Document(id=1)),
            (Claim(id=22, entity="approved AMP", attribute="update period", value=12, unit="months",
                   quote="Revise the approved AMP within 12 months."), Document(id=2)),
        ]

    def test_sends_quotes_and_accepts_model_pair(self):
        with patch("src.llm.comparison.ChatCompletions") as client:
            chat = client.return_value
            chat.model_ref = "test-model"
            chat.complete_json.return_value = (
                '{"findings":[{"left_id":11,"right_id":22,"kind":"date_or_duration",'
                '"outcome":"compatible","explanation":"Оба срока составляют 12 месяцев."}]}'
            )
            [result] = list(ModelComparator().compare(self.rows, date(2026, 12, 5)))
            request = json.loads(chat.complete_json.call_args.args[1])
        self.assertEqual(request["left"][0]["quote"], self.rows[0][0].quote)
        self.assertEqual(request["right"][0]["entity"], "approved AMP")
        self.assertEqual((result.left_id, result.right_id, result.outcome), (11, 22, "compatible"))

    def test_rejects_references_outside_requested_pair(self):
        with patch("src.llm.comparison.ChatCompletions") as client:
            client.return_value.model_ref = "test-model"
            client.return_value.complete_json.return_value = (
                '{"findings":[{"left_id":22,"right_id":999,"kind":"date_or_duration",'
                '"outcome":"conflict","explanation":"Разные сроки."}]}'
            )
            with self.assertRaisesRegex(ValueError, "invalid source references"):
                list(ModelComparator().compare(self.rows, date(2026, 12, 5)))
