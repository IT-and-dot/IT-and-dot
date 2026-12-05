from datetime import date
from unittest import TestCase
from unittest.mock import patch

from src.api.comparisons import value_label
from src.llm.claims import ClaimExtractor, extract_rule_claims
from src.models.claim import Claim
from src.models.document import Document
from src.services.comparison_rules import compare_claims


class RuleExtraction(TestCase):
    def test_rules_do_not_use_the_llm_client(self):
        with patch.dict("os.environ", {"CLAIM_EXTRACTION_MODE": "rules", "LLM_MODEL": "configured"}):
            with patch("src.llm.claims.ChatCompletions") as client:
                extractor = ClaimExtractor()
                [claim] = extractor.extract("Давление на входе не более 5 бар.")
                client.assert_not_called()
        self.assertIsNone(extractor.model_ref)
        self.assertEqual(value_label(claim.value, claim.unit), "≤ 5 бар")
        self.assertEqual(claim.quote, "Давление на входе не более 5 бар.")

    def test_llm_mode_still_checks_exact_quotes(self):
        with patch.dict("os.environ", {"CLAIM_EXTRACTION_MODE": "llm"}):
            with patch("src.llm.claims.ChatCompletions") as client:
                client.return_value.model_ref = "test-model"
                client.return_value.complete_json.return_value = (
                    '{"claims":[{"entity":"фильтр","attribute":"интервал",'
                    '"value":12,"unit":"месяц","quote":"нет в источнике"}]}'
                )
                extractor = ClaimExtractor()
                self.assertEqual(extractor.extract("Замена каждые 12 месяцев."), [])
                self.assertEqual(extractor.model_ref, "test-model")
                client.return_value.complete_json.assert_called_once()

    def test_annotated_requirements(self):
        examples = (
            ("Давление на входе не более 5 бар.", "Давление на входе не менее 600 кПа.", "conflict"),
            ("Давление не более 5 бар.", "Давление не более 500 кПа.", "compatible"),
            ("Зазор от 10 до 15 мм.", "Зазор от 14 до 20 мм.", "insufficient_data"),
            ("Зазор от 10 до 15 мм.", "Зазор от 15 до 20 мм.", "insufficient_data"),
            ("Зазор: 12 ± 0,5 мм.", "Зазор от 1,15 до 1,25 см.", "compatible"),
            ("Диаметр: 1 см.", "Диаметр: 10 мм.", "compatible"),
            ("Температура: -20 °C.", "Температура: -30 °C.", "conflict"),
            ("Если насос остановлен, давление не более 5 бар.", "Давление не менее 6 бар.", "insufficient_data"),
            ("Давление не более 5 бар. Это требование применяется только при запуске.",
             "Давление не менее 6 бар при остановке.", "insufficient_data"),
            ("Плановая проверка фильтра проводится каждые 12 месяцев.",
             "Плановая проверка фильтра проводится каждые 18 месяцев.", "conflict"),
            ("Давление на входе: 5 бар.", "Давление на выходе: 6 бар.", None),
            ("Давление по итогам испытаний было 5 бар.", "Давление: 6 бар.", None),
            ("Зазор от 15 до 10 мм.", "Зазор: 12 мм.", None),
            ("Давление до 5 бар.", "Давление: 5 бар.", None),
        )
        for first, second, outcome in examples:
            with self.subTest(first=first, second=second):
                rows = [(Claim(id=index, **claim.model_dump()), Document(id=index))
                        for index, text in enumerate((first, second), 1)
                        for claim in extract_rule_claims(text)]
                results = list(compare_claims(rows, date(2026, 12, 5), extended=True))
                self.assertEqual([item.outcome for item in results], [outcome] if outcome else [])
